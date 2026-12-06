"""Tests for configuration loading, validation, and secret-redacting logging."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from pydantic import ValidationError
from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL, Settings
from reposmith.logging import REDACTED, SecretRedactingFilter, configure_logging, redact_text


def test_default_settings_pin_approved_click_commit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings()
    assert settings.upstream_url == DEFAULT_UPSTREAM_URL
    assert settings.base_commit == DEFAULT_BASE_COMMIT
    assert len(settings.base_commit) == 40


def test_settings_reject_unapproved_upstream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValidationError):
        Settings(upstream_url="https://github.com/pallets/flask")


def test_settings_allow_explicit_custom_repository(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        upstream_url="https://github.com/pallets/markupsafe",
        allow_custom_repos=True,
    )
    assert settings.upstream_url == "https://github.com/pallets/markupsafe"
    assert settings.allow_custom_repos is True


def test_settings_reject_short_commit_sha(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValidationError):
        Settings(base_commit="cf19179")


def test_placeholder_api_key_treated_as_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    settings = Settings(llm_provider="gemini")
    assert settings.active_api_key() is None


def test_real_api_key_redacted_in_logs(tmp_path: Path) -> None:
    secret = "AIza" + "SyDummySecretValueForUnitTest123456"
    token = "sk-" + "abcdefghijklmnopqrst"
    log_path = tmp_path / "run.log"
    logger = configure_logging("INFO", log_file=log_path, secrets=[secret])
    logger.info("Using key %s and token %s", secret, token)
    for handler in logger.handlers:
        handler.flush()
        handler.close()

    content = log_path.read_text(encoding="utf-8")
    assert secret not in content
    assert token not in content
    assert REDACTED in content


def test_redact_text_and_filter() -> None:
    gh_token = "ghp_" + "1234567890abcdefghij1234567890"
    assert REDACTED in redact_text(gh_token)
    filt = SecretRedactingFilter(["supersecretvalue"])
    record = logging.LogRecord(
        "test", logging.INFO, __file__, 1, "key=%s", ("supersecretvalue",), None
    )
    assert filt.filter(record)
    assert "supersecretvalue" not in record.getMessage()
