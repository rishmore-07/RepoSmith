"""Provider protocol, structured validation client, retries, and factory."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from reposmith.config import Settings
from reposmith.providers.cache import CachedPayload, LLMCache
from reposmith.providers.gemini import GeminiProvider
from reposmith.providers.models import (
    LLMRequest,
    LLMResult,
    ProviderError,
    StructuredOutputError,
    TokenBudget,
    TokenUsage,
)
from reposmith.providers.openai_compat import OpenAICompatibleProvider

T = TypeVar("T", bound=BaseModel)


class LLMProvider(Protocol):
    """Minimal protocol implemented by model providers."""

    provider_name: str

    def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
        """Execute a JSON-formatted completion and return `(raw_text, usage)`."""
        ...


def _strip_markdown_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    # Recover clean JSON object if the model emitted brief prose before/after `{...}`
    if text and text[0] not in "{[":
        first = text.find("{")
        last = text.rfind("}")
        if first != -1 and last > first:
            text = text[first : last + 1].strip()
    return text


class ProviderClient:
    """Orchestrates structured LLM calls with caching, validation, retries, and budgets."""

    def __init__(
        self,
        *,
        provider: LLMProvider,
        model: str,
        budget: TokenBudget | None = None,
        cache: LLMCache | None = None,
        max_retries: int = 2,
        timeout_sec: float = 90.0,
        max_prompt_chars: int = 24_000,
        progress_callback: Callable[[str], None] | None = None,
        fallback_models: list[str] | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.budget = budget or TokenBudget()
        self.cache = cache
        self.max_retries = max_retries
        self.timeout_sec = timeout_sec
        self.max_prompt_chars = max_prompt_chars
        self.progress_callback = progress_callback
        self.fallback_models = [m for m in (fallback_models or []) if m and m != model]
        self.models_used: list[str] = []

    def _record_model_used(self, model_name: str) -> None:
        if model_name and model_name not in self.models_used:
            self.models_used.append(model_name)

    def _switch_to_fallback(self, reason: str) -> bool:
        while self.fallback_models:
            next_model = self.fallback_models.pop(0)
            if next_model != self.model:
                prev = self.model
                self.model = next_model
                if self.progress_callback is not None:
                    self.progress_callback(
                        f"[llm] fallback switch {prev} -> {next_model} ({reason})"
                    )
                return True
        return False

    def generate_structured(
        self,
        *,
        role: str,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
        use_cache: bool = True,
    ) -> LLMResult[T]:
        """Generate and validate a Pydantic response with caching and bounded retries."""
        if len(user_prompt) > self.max_prompt_chars:
            raise ProviderError(
                f"Prompt for role={role} exceeds context limit "
                f"({len(user_prompt)} > {self.max_prompt_chars} chars); minimize context first."
            )

        schema_dict = response_model.model_json_schema()
        schema_json = json.dumps(schema_dict, sort_keys=True)
        augmented_system = (
            f"{system_prompt.strip()}\n\n"
            "Respond ONLY with valid JSON matching this JSON Schema "
            f"(no prose, no markdown fences):\n{schema_json}"
        )

        cache_key = ""
        if self.cache is not None and use_cache:
            cache_key = LLMCache.compute_key(
                provider=self.provider.provider_name,
                model=self.model,
                schema_name=response_model.__name__,
                schema_json=schema_json,
                system_prompt=augmented_system,
                user_prompt=user_prompt,
                temperature=temperature,
            )
            cached = self.cache.get(cache_key)
            if cached is not None:
                parsed = response_model.model_validate_json(_strip_markdown_fences(cached.raw_text))
                self.budget.record(cached.usage, cache_hit=True)
                self._record_model_used(cached.model)
                return LLMResult(
                    provider=cached.provider,
                    model=cached.model,
                    raw_text=cached.raw_text,
                    parsed=parsed,
                    usage=cached.usage,
                    latency_sec=0.0,
                    cache_hit=True,
                    attempts=1,
                )

        current_prompt = user_prompt
        last_error = ""
        total_usage = TokenUsage()
        start_time = time.monotonic()

        for attempt in range(1, self.max_retries + 2):
            self.budget.ensure_remaining()
            req = LLMRequest(
                role=role,
                model=self.model,
                system_prompt=augmented_system,
                user_prompt=current_prompt,
                schema_name=response_model.__name__,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                timeout_sec=self.timeout_sec,
            )
            try:
                if self.progress_callback is not None:
                    self.progress_callback(
                        f"[llm] role={role} schema={response_model.__name__} "
                        f"attempt={attempt}/{self.max_retries + 1}"
                    )
                raw_text, usage = self.provider.complete_json(req)
                self.budget.record(usage, cache_hit=False)
                total_usage = TokenUsage(
                    prompt_tokens=total_usage.prompt_tokens + usage.prompt_tokens,
                    completion_tokens=total_usage.completion_tokens + usage.completion_tokens,
                    total_tokens=total_usage.total_tokens + usage.total_tokens,
                )
            except ProviderError as exc:
                last_error = str(exc)
                lowered = last_error.lower()
                is_daily_or_deprecated = (
                    "per day" in lowered
                    or "limit: 500" in lowered
                    or "limit: 0" in lowered
                    or "(404)" in lowered
                    or "no longer available" in lowered
                )
                if is_daily_or_deprecated and self._switch_to_fallback("quota/deprecated"):
                    continue
                if attempt > self.max_retries:
                    if ("429" in lowered or "resource_exhausted" in lowered) and (
                        self._switch_to_fallback("429 retries exhausted")
                    ):
                        continue
                    raise
                if "429" in lowered or "resource_exhausted" in lowered or "rate limit" in lowered:
                    m = re.search(r"retry\s+in\s+([0-9]+(?:\.[0-9]+)?)s", lowered)
                    delay = float(m.group(1)) + 2.0 if m else 20.0 * attempt
                    wait_sec = min(max(delay, 15.0), 45.0)
                    if self.progress_callback is not None:
                        self.progress_callback(f"[llm] 429 rate-limit backoff {wait_sec:.0f}s")
                    time.sleep(wait_sec)
                else:
                    time.sleep(min(1.5 * attempt, 3.0))
                continue

            cleaned = _strip_markdown_fences(raw_text)
            try:
                parsed = response_model.model_validate_json(cleaned)
                if self.cache is not None and use_cache and cache_key:
                    self.cache.put(
                        cache_key,
                        CachedPayload(
                            provider=self.provider.provider_name,
                            model=self.model,
                            schema_name=response_model.__name__,
                            raw_text=cleaned,
                            usage=usage,
                        ),
                    )
                self._record_model_used(self.model)
                return LLMResult(
                    provider=self.provider.provider_name,
                    model=self.model,
                    raw_text=cleaned,
                    parsed=parsed,
                    usage=total_usage,
                    latency_sec=round(time.monotonic() - start_time, 3),
                    cache_hit=False,
                    attempts=attempt,
                )
            except ValidationError as exc:
                last_error = str(exc)
                if attempt > self.max_retries:
                    break
                current_prompt = (
                    f"{user_prompt}\n\n"
                    f"Previous JSON failed validation ({last_error[:600]}). "
                    "Fix the JSON to strictly match the schema."
                )

        raise StructuredOutputError(
            f"Role {role!r} failed structured output after {self.max_retries + 1} attempts: "
            f"{last_error}"
        )


def build_provider_client(
    settings: Settings,
    *,
    cache_dir: Path | None = None,
    budget: TokenBudget | None = None,
) -> ProviderClient:
    """Construct a ProviderClient from RepoSmith Settings."""
    api_key = settings.active_api_key()
    if api_key is None:
        raise ProviderError(
            f"No API key configured for provider {settings.llm_provider!r}. Set it in .env."
        )
    provider: LLMProvider
    if settings.llm_provider == "gemini":
        provider = GeminiProvider(api_key=api_key.get_secret_value())
    elif settings.llm_provider == "openai":
        provider = OpenAICompatibleProvider(api_key=api_key.get_secret_value())
    else:
        raise ProviderError(
            f"Provider {settings.llm_provider!r} is not implemented yet; use 'gemini' or 'openai'."
        )
    cache = LLMCache(cache_dir or (settings.output_dir / "cache" / "llm"))
    fallbacks = (
        [settings.llm_fallback_model]
        if settings.llm_fallback_model and settings.llm_fallback_model != settings.llm_model
        else []
    )
    return ProviderClient(
        provider=provider,
        model=settings.llm_model,
        budget=budget,
        cache=cache,
        fallback_models=fallbacks,
    )
