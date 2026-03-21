# gitlab-mcp

Focused MCP server for GitLab merge request review workflows across multiple GitLab profiles.

Current tools:
- `parse_merge_request_url`
- `get_merge_request`
- `get_merge_request_changes`
- `list_merge_request_discussions`
- `add_merge_request_note`
- `get_merge_request_pipelines`

## Why this server exists

This project is intentionally narrow. It targets three workflows:
- ask Codex to review a merge request by URL;
- publish review results as a separate top-level merge request comment;
- read colleagues' review comments and propose code changes locally.

It talks directly to the GitLab REST API. It does not require `glab`, and it resolves the target GitLab profile from the merge request URL.

## Requirements

- Python 3.13+
- `uv`
- A GitLab token with `api` scope
- Network access to your self-managed GitLab instance

## Configuration

The server reads profiles from:

```bash
~/.config/aka.NameRec@gmail.com/mcp/config.toml
```

You can override the location for testing with:

```bash
export AKA_MCP_CONFIG_PATH="/path/to/config.toml"
```

Example:

```toml
[gitlab]
profiles = [
  { base_url = "https://git.devcats.kg", token = "your-token" },
  { name = "gitlab-com", base_url = "https://gitlab.com", token = "other-token", auth_type = "bearer" }
]
```

Profile fields:
- `base_url` required and unique
- `token` required
- `name` optional; defaults to `base_url`
- `auth_type` optional: `private_token` or `bearer`
- `verify_tls` optional: defaults to `true`
- `ca_bundle_path` optional
- `timeout_seconds` optional

## Local run

```bash
uv run gitlab-mcp
```

The server uses stdio transport by default, which is what Codex expects for a local MCP server.

## Add To Codex

From this project directory:

```bash
codex mcp add gitlab-review -- uv --directory /home/shtirliz/workspace/myself/experiments/gitlab-mcp run gitlab-mcp
```

Then restart Codex and confirm the server is visible:

```bash
codex mcp get gitlab-review --json
```

## Notes

- The server resolves the target profile from the merge request URL host.
- Short merge request references like `!123` are intentionally unsupported.
- Configuration errors are raised as user-facing tool errors with actionable messages.
- `add_merge_request_note` posts a top-level comment, not an inline diff discussion.
- The diff tool trims oversized patches so Codex gets bounded payloads for review.
