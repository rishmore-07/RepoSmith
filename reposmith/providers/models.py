"""Typed provider contracts, token accounting, and budget enforcement."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T", bound=BaseModel)


class ProviderError(RuntimeError):
    """Base error for LLM provider failures."""


class BudgetExceededError(ProviderError):
    """Raised when a configured token or call budget would be exceeded."""


class StructuredOutputError(ProviderError):
    """Raised when model output fails JSON or Pydantic schema validation after retries."""


class TokenUsage(BaseModel):
    """Token consumption reported by a provider call."""

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class TokenBudget(BaseModel):
    """Mutable per-run token and call budget tracker."""

    max_total_tokens: int = Field(default=180_000, ge=1)
    max_calls: int = Field(default=40, ge=1)
    spent_tokens: int = Field(default=0, ge=0)
    calls_made: int = Field(default=0, ge=0)
    cache_hits: int = Field(default=0, ge=0)

    def ensure_remaining(self) -> None:
        if self.calls_made >= self.max_calls:
            raise BudgetExceededError(
                f"LLM call budget exhausted ({self.calls_made}/{self.max_calls} calls)"
            )
        if self.spent_tokens >= self.max_total_tokens:
            raise BudgetExceededError(
                f"LLM token budget exhausted ({self.spent_tokens}/{self.max_total_tokens} tokens)"
            )

    def record(self, usage: TokenUsage, *, cache_hit: bool) -> None:
        if cache_hit:
            self.cache_hits += 1
            return
        self.calls_made += 1
        delta = usage.total_tokens or (usage.prompt_tokens + usage.completion_tokens)
        self.spent_tokens += delta


class LLMRequest(BaseModel):
    """Structured generation request sent through ProviderClient."""

    role: str
    model: str
    system_prompt: str
    user_prompt: str
    schema_name: str
    max_output_tokens: int = Field(default=4096, ge=64)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    timeout_sec: float = Field(default=60.0, gt=0.0)


class LLMResult(BaseModel, Generic[T]):
    """Validated structured response with usage and provenance metadata."""

    provider: str
    model: str
    raw_text: str
    parsed: T
    usage: TokenUsage
    latency_sec: float = Field(ge=0.0)
    cache_hit: bool = False
    attempts: int = Field(default=1, ge=1)
