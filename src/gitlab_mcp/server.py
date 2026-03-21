from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from .config import ConfigError, GitLabProfile, resolve_profile_for_url
from .gitlab_api import GitLabApiClient, GitLabApiError
from .models import (
    MergeRequestChanges,
    MergeRequestDiscussions,
    MergeRequestNoteResult,
    MergeRequestPipelines,
    MergeRequestSummary,
    ParsedMergeRequestRef,
)
from .url_parser import parse_merge_request_url as parse_merge_request_url_parts


def _summarize_person(person: dict[str, Any] | None) -> dict[str, Any] | None:
    if not person:
        return None
    return {
        "id": person.get("id"),
        "username": person.get("username"),
        "name": person.get("name"),
        "web_url": person.get("web_url"),
    }


def _truncate_patch(diff: str | None, limit: int) -> tuple[str | None, bool]:
    if not diff or len(diff) <= limit:
        return diff, False
    return f"{diff[:limit]}... [truncated]", True


def _normalize_discussion(discussion: dict[str, Any]) -> dict[str, Any]:
    notes = []
    unresolved = False
    for note in discussion.get("notes", []):
        unresolved = unresolved or bool(note.get("resolvable") and not note.get("resolved"))
        notes.append(
            {
                "id": note.get("id"),
                "body": note.get("body"),
                "system": note.get("system", False),
                "created_at": note.get("created_at"),
                "updated_at": note.get("updated_at"),
                "resolved": note.get("resolved"),
                "resolvable": note.get("resolvable"),
                "author": _summarize_person(note.get("author")),
                "position": note.get("position"),
            }
        )
    return {
        "id": discussion.get("id"),
        "individual_note": discussion.get("individual_note", False),
        "notes": notes,
        "unresolved": unresolved,
    }


mcp = FastMCP(
    "GitLab MR Review",
    instructions=(
        "Focused GitLab MCP server for merge request review workflows. "
        "Resolve the target GitLab profile from the merge request URL. "
        "Short merge request references like !123 are not supported."
    ),
    json_response=True,
)


def _translate_error(exc: Exception) -> ValueError:
    return ValueError(str(exc))


async def _resolve_merge_request_context(
    merge_request_url: str,
) -> tuple[GitLabProfile, GitLabApiClient, dict[str, Any]]:
    profile = resolve_profile_for_url(merge_request_url)
    _, project_path, mr_iid = parse_merge_request_url_parts(merge_request_url)
    client = GitLabApiClient(profile)
    try:
        project = await client.get_project_by_path(project_path)
    except Exception:
        await client.aclose()
        raise
    return profile, client, {
        "url": merge_request_url,
        "host": profile.host,
        "profile_name": profile.resolved_name,
        "base_url": profile.normalized_base_url,
        "project_path": project_path,
        "project_id": project["id"],
        "mr_iid": mr_iid,
    }


@mcp.tool()
async def parse_merge_request_url(url: str, ctx: Context) -> dict[str, Any]:
    """Parse a GitLab merge request URL and resolve project metadata."""
    del ctx
    try:
        _, client, parsed = await _resolve_merge_request_context(url)
        try:
            return ParsedMergeRequestRef.model_validate(parsed).model_dump(mode="json")
        finally:
            await client.aclose()
    except (ConfigError, GitLabApiError) as exc:
        raise _translate_error(exc) from exc


@mcp.tool()
async def get_merge_request(merge_request_url: str, ctx: Context) -> dict[str, Any]:
    """Fetch merge request metadata for review tasks."""
    del ctx
    try:
        _, client, parsed = await _resolve_merge_request_context(merge_request_url)
        try:
            mr = await client.get_merge_request(parsed["project_id"], parsed["mr_iid"])
            summary = MergeRequestSummary(
                project_id=parsed["project_id"],
                mr_iid=parsed["mr_iid"],
                title=mr["title"],
                description=mr.get("description"),
                state=mr["state"],
                draft=bool(mr.get("draft") or mr.get("work_in_progress")),
                web_url=mr["web_url"],
                source_branch=mr["source_branch"],
                target_branch=mr["target_branch"],
                sha=mr.get("sha"),
                author=_summarize_person(mr.get("author")),
                assignees=[_summarize_person(item) for item in mr.get("assignees", []) if item],
                reviewers=[_summarize_person(item) for item in mr.get("reviewers", []) if item],
                labels=mr.get("labels", []),
                pipeline_status=(mr.get("head_pipeline") or {}).get("status"),
            )
            return summary.model_dump(mode="json")
        finally:
            await client.aclose()
    except (ConfigError, GitLabApiError) as exc:
        raise _translate_error(exc) from exc


@mcp.tool()
async def get_merge_request_changes(
    merge_request_url: str,
    ctx: Context,
    path_filter: str | None = None,
    max_files: int | None = None,
    max_patch_chars: int | None = None,
) -> dict[str, Any]:
    """Fetch a filtered and size-bounded view of merge request changes."""
    del ctx
    try:
        _, client, parsed = await _resolve_merge_request_context(merge_request_url)
        try:
            raw = await client.get_merge_request_changes(parsed["project_id"], parsed["mr_iid"])
            raw_changes = raw.get("changes", [])
            if path_filter:
                raw_changes = [
                    item
                    for item in raw_changes
                    if path_filter in item.get("new_path", "") or path_filter in item.get("old_path", "")
                ]
            file_limit = max_files or 50
            patch_limit = max_patch_chars or 12000
            selected_changes = raw_changes[:file_limit]
            files = []
            any_truncated = False
            for change in selected_changes:
                patch, truncated = _truncate_patch(change.get("diff"), patch_limit)
                any_truncated = any_truncated or truncated
                files.append(
                    {
                        "old_path": change.get("old_path"),
                        "new_path": change.get("new_path"),
                        "a_mode": change.get("a_mode"),
                        "b_mode": change.get("b_mode"),
                        "new_file": change.get("new_file", False),
                        "renamed_file": change.get("renamed_file", False),
                        "deleted_file": change.get("deleted_file", False),
                        "generated_file": change.get("generated_file", False),
                        "diff": patch,
                    }
                )
            result = MergeRequestChanges(
                project_id=parsed["project_id"],
                mr_iid=parsed["mr_iid"],
                overflow=len(raw_changes) > file_limit,
                files_returned=len(files),
                total_files=len(raw_changes),
                truncated=any_truncated,
                files=files,
            )
            return result.model_dump(mode="json")
        finally:
            await client.aclose()
    except (ConfigError, GitLabApiError) as exc:
        raise _translate_error(exc) from exc


@mcp.tool()
async def list_merge_request_discussions(
    merge_request_url: str,
    ctx: Context,
    include_resolved: bool = True,
) -> dict[str, Any]:
    """List discussions on a merge request with normalized note payloads."""
    del ctx
    try:
        _, client, parsed = await _resolve_merge_request_context(merge_request_url)
        try:
            raw_discussions = await client.list_merge_request_discussions(
                parsed["project_id"], parsed["mr_iid"]
            )
            discussions = [_normalize_discussion(item) for item in raw_discussions]
            if not include_resolved:
                discussions = [item for item in discussions if item["unresolved"]]
            unresolved_count = sum(1 for item in discussions if item["unresolved"])
            result = MergeRequestDiscussions(
                project_id=parsed["project_id"],
                mr_iid=parsed["mr_iid"],
                total_discussions=len(discussions),
                unresolved_count=unresolved_count,
                discussions=discussions,
            )
            return result.model_dump(mode="json")
        finally:
            await client.aclose()
    except (ConfigError, GitLabApiError) as exc:
        raise _translate_error(exc) from exc


@mcp.tool()
async def add_merge_request_note(merge_request_url: str, body: str, ctx: Context) -> dict[str, Any]:
    """Post a top-level note to a merge request."""
    del ctx
    try:
        _, client, parsed = await _resolve_merge_request_context(merge_request_url)
        try:
            note = await client.add_merge_request_note(parsed["project_id"], parsed["mr_iid"], body)
            result = MergeRequestNoteResult(
                project_id=parsed["project_id"],
                mr_iid=parsed["mr_iid"],
                note_id=note["id"],
                web_url=note.get("url"),
                body=note["body"],
            )
            return result.model_dump(mode="json")
        finally:
            await client.aclose()
    except (ConfigError, GitLabApiError) as exc:
        raise _translate_error(exc) from exc


@mcp.tool()
async def get_merge_request_pipelines(merge_request_url: str, ctx: Context) -> dict[str, Any]:
    """Fetch recent pipelines associated with a merge request."""
    del ctx
    try:
        _, client, parsed = await _resolve_merge_request_context(merge_request_url)
        try:
            pipelines = await client.get_merge_request_pipelines(parsed["project_id"], parsed["mr_iid"])
            result = MergeRequestPipelines(
                project_id=parsed["project_id"],
                mr_iid=parsed["mr_iid"],
                total_pipelines=len(pipelines),
                pipelines=[
                    {
                        "id": pipeline.get("id"),
                        "sha": pipeline.get("sha"),
                        "ref": pipeline.get("ref"),
                        "status": pipeline.get("status"),
                        "web_url": pipeline.get("web_url"),
                        "created_at": pipeline.get("created_at"),
                        "updated_at": pipeline.get("updated_at"),
                    }
                    for pipeline in pipelines
                ],
            )
            return result.model_dump(mode="json")
        finally:
            await client.aclose()
    except (ConfigError, GitLabApiError) as exc:
        raise _translate_error(exc) from exc


def main() -> None:
    mcp.run()
