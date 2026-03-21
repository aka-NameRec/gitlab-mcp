from __future__ import annotations

from urllib.parse import urlsplit

from .config import ConfigError


def parse_merge_request_url(merge_request_url: str) -> tuple[str, str, int]:
    parsed = urlsplit(merge_request_url)
    if parsed.scheme not in {"http", "https"}:
        raise ConfigError("Merge request URL must be http or https.")

    parts = [part for part in parsed.path.split("/") if part]
    marker = ["-", "merge_requests"]
    try:
        marker_index = next(
            idx for idx in range(len(parts) - 1) if parts[idx : idx + 2] == marker
        )
    except StopIteration as exc:
        raise ConfigError("URL does not look like a GitLab merge request URL.") from exc
    project_path = "/".join(parts[:marker_index])
    if not project_path:
        raise ConfigError("Unable to determine project path from merge request URL.")
    try:
        mr_iid = int(parts[marker_index + 2])
    except (IndexError, ValueError) as exc:
        raise ConfigError("Unable to determine merge request IID from URL.") from exc
    return parsed.netloc, project_path, mr_iid
