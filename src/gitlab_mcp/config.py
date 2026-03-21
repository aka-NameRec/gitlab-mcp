from __future__ import annotations

import os
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, BaseModel, Field, ValidationError, field_validator


DEFAULT_CONFIG_PATH = Path.home() / ".config" / "aka.NameRec@gmail.com" / "mcp" / "config.toml"


class ConfigError(RuntimeError):
    pass


class GitLabProfile(BaseModel):
    base_url: AnyHttpUrl
    token: str
    name: str | None = None
    auth_type: str = "private_token"
    verify_tls: bool = True
    ca_bundle_path: str | None = None
    timeout_seconds: float = 30.0

    @field_validator("auth_type")
    @classmethod
    def validate_auth_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"private_token", "bearer"}:
            raise ValueError("auth_type must be either 'private_token' or 'bearer'.")
        return normalized

    @property
    def normalized_base_url(self) -> str:
        return str(self.base_url).rstrip("/")

    @property
    def host(self) -> str:
        return urlsplit(self.normalized_base_url).netloc

    @property
    def resolved_name(self) -> str:
        return self.name or self.normalized_base_url


class GitLabConfig(BaseModel):
    profiles: list[GitLabProfile] = Field(default_factory=list)


class AppConfig(BaseModel):
    gitlab: GitLabConfig = Field(default_factory=GitLabConfig)


def get_config_path() -> Path:
    override = os.environ.get("AKA_MCP_CONFIG_PATH")
    if override:
        return Path(override).expanduser()
    return DEFAULT_CONFIG_PATH


def _load_raw_config() -> dict:
    config_path = get_config_path()
    if not config_path.exists():
        raise ConfigError(
            f"Config file not found: {config_path}. Create it and add a [gitlab] profiles list."
        )
    try:
        with config_path.open("rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Failed to parse config file {config_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Config file {config_path} must contain a TOML table at the root.")
    return data


def load_gitlab_profiles() -> list[GitLabProfile]:
    try:
        config = AppConfig.model_validate(_load_raw_config())
    except ValidationError as exc:
        raise ConfigError(f"Invalid GitLab config: {exc}") from exc

    profiles = config.gitlab.profiles
    if not profiles:
        raise ConfigError(
            f"No GitLab profiles configured in {get_config_path()}. Add entries under [gitlab]."
        )

    seen_names: dict[str, str] = {}
    seen_urls: dict[str, str] = {}
    for profile in profiles:
        resolved_name = profile.resolved_name
        if resolved_name in seen_names:
            raise ConfigError(
                f"Duplicate GitLab profile name '{resolved_name}'. "
                f"Profiles must have unique names after URL-based fallback."
            )
        seen_names[resolved_name] = profile.normalized_base_url

        if profile.normalized_base_url in seen_urls:
            raise ConfigError(
                f"Duplicate GitLab base_url '{profile.normalized_base_url}'. "
                "Profile selection by URL would become ambiguous."
            )
        seen_urls[profile.normalized_base_url] = resolved_name
    return profiles


def resolve_profile_for_url(url: str) -> GitLabProfile:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"}:
        raise ConfigError("Merge request URL must be http or https.")
    host = parsed.netloc
    matches = [profile for profile in load_gitlab_profiles() if profile.host == host]
    if not matches:
        raise ConfigError(f"No GitLab profile matched host '{host}'.")
    if len(matches) > 1:
        names = ", ".join(profile.resolved_name for profile in matches)
        raise ConfigError(
            f"Multiple GitLab profiles match host '{host}': {names}. "
            "Check the config file for duplicate or overlapping entries."
        )
    return matches[0]
