"""Application configuration and secret-safe settings management."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

APPROVED_UPSTREAM_REPOS: frozenset[str] = frozenset(
    {
        "https://github.com/pallets/click",
        "https://github.com/colinhacks/zod",
        "https://github.com/open-source-parsers/jsoncpp",
    }
)
DEFAULT_UPSTREAM_URL = "https://github.com/pallets/click"
DEFAULT_BASE_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"  # Click 8.5.1

_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and optional local .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    llm_provider: Literal["gemini", "openai", "anthropic", "litellm"] = Field(
        default="gemini",
        validation_alias="REPOSMITH_LLM_PROVIDER",
    )
    llm_model: str = Field(
        default="gemini/gemini-3.5-flash-lite",
        validation_alias="REPOSMITH_LLM_MODEL",
    )
    llm_fallback_model: str | None = Field(
        default="gemini/gemini-3.1-flash-lite",
        validation_alias="REPOSMITH_LLM_FALLBACK_MODEL",
    )
    gemini_api_key: SecretStr | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    google_api_key: SecretStr | None = Field(default=None, validation_alias="GOOGLE_API_KEY")
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")

    upstream_url: str = Field(
        default=DEFAULT_UPSTREAM_URL,
        validation_alias="REPOSMITH_UPSTREAM_URL",
    )
    allow_custom_repos: bool = Field(
        default=False,
        validation_alias="REPOSMITH_ALLOW_CUSTOM_REPOS",
    )
    base_commit: str = Field(
        default=DEFAULT_BASE_COMMIT,
        validation_alias="REPOSMITH_BASE_COMMIT",
    )
    workspace_dir: Path = Field(
        default=Path("workspaces/click"),
        validation_alias="REPOSMITH_WORKSPACE_DIR",
    )
    output_dir: Path = Field(
        default=Path("outputs"),
        validation_alias="REPOSMITH_OUTPUT_DIR",
    )

    validation_repeats: int = Field(
        default=1,
        ge=1,
        le=10,
        validation_alias="REPOSMITH_VALIDATION_REPEATS",
    )
    max_candidate_retries: int = Field(
        default=3,
        ge=1,
        le=10,
        validation_alias="REPOSMITH_MAX_CANDIDATE_RETRIES",
    )
    harbor_timeout_sec: float = Field(
        default=600.0,
        gt=0.0,
        validation_alias="REPOSMITH_HARBOR_TIMEOUT_SEC",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        validation_alias="REPOSMITH_LOG_LEVEL",
    )

    @field_validator("upstream_url")
    @classmethod
    def _normalize_upstream_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/").removesuffix(".git")
        if not normalized:
            raise ValueError("upstream_url must not be empty")
        return normalized

    @model_validator(mode="after")
    def _validate_approved_upstream(self) -> Settings:
        if not self.allow_custom_repos and self.upstream_url not in APPROVED_UPSTREAM_REPOS:
            allowed = ", ".join(sorted(APPROVED_UPSTREAM_REPOS))
            raise ValueError(
                f"Unsupported upstream repository {self.upstream_url!r}; must be one of: {allowed}"
            )
        return self

    @field_validator("base_commit")
    @classmethod
    def _validate_base_commit(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _SHA40_RE.match(normalized):
            raise ValueError(
                f"base_commit must be a full 40-character lowercase git SHA; got {value!r}"
            )
        return normalized

    def active_api_key(self) -> SecretStr | None:
        """Return the configured SecretStr for the active LLM provider, ignoring placeholders."""
        candidates: dict[str, tuple[SecretStr | None, ...]] = {
            "gemini": (self.gemini_api_key, self.google_api_key),
            "openai": (self.openai_api_key,),
            "anthropic": (self.anthropic_api_key,),
            "litellm": (
                self.gemini_api_key,
                self.google_api_key,
                self.openai_api_key,
                self.anthropic_api_key,
            ),
        }
        for secret in candidates[self.llm_provider]:
            if secret is None:
                continue
            raw = secret.get_secret_value().strip()
            if raw and not raw.startswith("your_"):
                return secret
        return None

    def configured_secret_values(self) -> list[str]:
        """Collect non-empty non-placeholder secret values for log redaction."""
        values: list[str] = []
        for field in (
            self.gemini_api_key,
            self.google_api_key,
            self.openai_api_key,
            self.anthropic_api_key,
        ):
            if field is None:
                continue
            raw = field.get_secret_value().strip()
            if raw and not raw.startswith("your_") and len(raw) >= 8:
                values.append(raw)
        return values


def load_settings() -> Settings:
    """Load and validate RepoSmith settings."""
    return Settings()
