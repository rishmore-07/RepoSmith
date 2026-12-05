"""Gemini REST provider using httpx with secret-safe headers and JSON mode."""

from __future__ import annotations

import httpx

from reposmith.logging import redact_text
from reposmith.providers.models import LLMRequest, ProviderError, TokenUsage


class GeminiProvider:
    """Google Gemini `generateContent` JSON provider."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise ProviderError("Gemini API key must not be empty.")
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
        model_id = request.model.removeprefix("gemini/")
        url = f"{self._base_url}/models/{model_id}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": request.system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": request.user_prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": request.temperature,
                "maxOutputTokens": request.max_output_tokens,
            },
        }
        try:
            with httpx.Client(timeout=request.timeout_sec, transport=self._transport) as client:
                resp = client.post(
                    url,
                    headers={
                        "x-goog-api-key": self._api_key,
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
        except httpx.HTTPError as exc:
            msg = redact_text(str(exc), [self._api_key])
            raise ProviderError(f"Gemini HTTP request failed: {msg}") from exc

        if resp.status_code >= 400:
            detail = redact_text(resp.text[:500], [self._api_key])
            raise ProviderError(f"Gemini API error ({resp.status_code}): {detail}")

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError("Gemini returned zero candidates.")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            finish = candidates[0].get("finishReason", "UNKNOWN")
            raise ProviderError(f"Gemini returned empty content (finishReason={finish}).")

        usage_raw = data.get("usageMetadata") or {}
        usage = TokenUsage(
            prompt_tokens=int(usage_raw.get("promptTokenCount", 0) or 0),
            completion_tokens=int(usage_raw.get("candidatesTokenCount", 0) or 0),
            total_tokens=int(usage_raw.get("totalTokenCount", 0) or 0),
        )
        return text, usage
