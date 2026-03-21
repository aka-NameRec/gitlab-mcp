from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ParsedMergeRequestRef(BaseModel):
    url: str
    host: str
    profile_name: str
    base_url: str
    project_path: str
    project_id: int
    mr_iid: int


class MergeRequestSummary(BaseModel):
    project_id: int
    mr_iid: int
    title: str
    description: str | None
    state: str
    draft: bool
    web_url: str
    source_branch: str
    target_branch: str
    sha: str | None
    author: dict[str, Any] | None
    assignees: list[dict[str, Any]]
    reviewers: list[dict[str, Any]]
    labels: list[str]
    pipeline_status: str | None = None


class MergeRequestChanges(BaseModel):
    project_id: int
    mr_iid: int
    overflow: bool = False
    files_returned: int
    total_files: int
    truncated: bool
    files: list[dict[str, Any]]


class MergeRequestDiscussions(BaseModel):
    project_id: int
    mr_iid: int
    total_discussions: int
    unresolved_count: int
    discussions: list[dict[str, Any]]


class MergeRequestNoteResult(BaseModel):
    project_id: int
    mr_iid: int
    note_id: int
    web_url: str | None = None
    body: str


class MergeRequestPipelines(BaseModel):
    project_id: int
    mr_iid: int
    total_pipelines: int
    pipelines: list[dict[str, Any]]
