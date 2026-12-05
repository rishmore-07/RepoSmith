"""Content-addressed disk cache for structured LLM responses."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel

from reposmith.providers.models import TokenUsage
from reposmith.schemas import ensure_within_root


class CachedPayload(BaseModel):
    """Serialized cache entry for an LLM structured completion."""

    provider: str
    model: str
    schema_name: str
    raw_text: str
    usage: TokenUsage


class LLMCache:
    """Deterministic cache keyed by provider, model, schema, and prompt digest."""

    def __init__(self, cache_root: Path) -> None:
        self.cache_root = cache_root.resolve()
        self.cache_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def compute_key(
        *,
        provider: str,
        model: str,
        schema_name: str,
        schema_json: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> str:
        payload = json.dumps(
            {
                "provider": provider,
                "model": model,
                "schema_name": schema_name,
                "schema_json": schema_json,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "temperature": temperature,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _entry_path(self, cache_key: str) -> Path:
        return ensure_within_root(self.cache_root, Path(f"{cache_key}.json"))

    def get(self, cache_key: str) -> CachedPayload | None:
        path = self._entry_path(cache_key)
        if not path.is_file():
            return None
        return CachedPayload.model_validate_json(path.read_text(encoding="utf-8"))

    def put(self, cache_key: str, payload: CachedPayload) -> Path:
        path = self._entry_path(cache_key)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(payload.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)
        return path
