from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from .config import GitLabProfile


class GitLabApiError(RuntimeError):
    pass


class GitLabApiClient:
    def __init__(self, profile: GitLabProfile) -> None:
        headers = {"Accept": "application/json"}
        if profile.auth_type == "private_token":
            headers["PRIVATE-TOKEN"] = profile.token
        else:
            headers["Authorization"] = f"Bearer {profile.token}"

        verify: bool | str = profile.verify_tls
        if profile.ca_bundle_path:
            verify = profile.ca_bundle_path

        self._client = httpx.AsyncClient(
            base_url=f"{profile.normalized_base_url}/api/v4",
            headers=headers,
            timeout=profile.timeout_seconds,
            verify=verify,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = await self._client.request(method, path, **kwargs)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = response.text.strip()
            if len(detail) > 300:
                detail = f"{detail[:300]}..."
            raise GitLabApiError(
                f"GitLab API request failed with {response.status_code}: {detail or exc!s}"
            ) from exc
        return response.json()

    async def get_project_by_path(self, project_path: str) -> dict[str, Any]:
        encoded_path = quote(project_path, safe="")
        return await self._request("GET", f"/projects/{encoded_path}")

    async def get_merge_request(self, project_id: int, mr_iid: int) -> dict[str, Any]:
        return await self._request("GET", f"/projects/{project_id}/merge_requests/{mr_iid}")

    async def get_merge_request_changes(self, project_id: int, mr_iid: int) -> dict[str, Any]:
        return await self._request("GET", f"/projects/{project_id}/merge_requests/{mr_iid}/changes")

    async def list_merge_request_discussions(
        self, project_id: int, mr_iid: int
    ) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            f"/projects/{project_id}/merge_requests/{mr_iid}/discussions",
            params={"per_page": 100},
        )

    async def add_merge_request_note(self, project_id: int, mr_iid: int, body: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/projects/{project_id}/merge_requests/{mr_iid}/notes",
            data={"body": body},
        )

    async def get_merge_request_pipelines(
        self, project_id: int, mr_iid: int
    ) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            f"/projects/{project_id}/merge_requests/{mr_iid}/pipelines",
            params={"per_page": 20},
        )
