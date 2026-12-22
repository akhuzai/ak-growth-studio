"""Unified AI provider interface.

Providers: Anthropic (official SDK), OpenAI, Google Gemini, Ollama (local). Every call returns
structured JSON validated against a schema. API keys are read server-side from the encrypted
secret store and never sent to the browser.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any

import httpx


def _strict_schema(node: Any) -> Any:
    """Anthropic structured output requires additionalProperties:false on every object schema."""
    if isinstance(node, dict):
        out = {k: _strict_schema(v) for k, v in node.items()}
        if out.get("type") == "object" and "additionalProperties" not in out:
            out["additionalProperties"] = False
        return out
    if isinstance(node, list):
        return [_strict_schema(v) for v in node]
    return node

# USD per 1M tokens (input, output). Anthropic first-party rates (cached 2026-11).
# Other providers: owner-editable in Settings > AI Costs; unknown models use a conservative default.
PRICING: dict[str, tuple[float, float]] = {
    "anthropic:claude-opus-5-5": (4.00, 20.00),
    "anthropic:claude-sonnet-5-5": (2.00, 10.00),
    "anthropic:claude-haiku-5-5": (0.10, 0.50),
    "anthropic:claude-fable-5-2": (8.00, 40.00),
}
DEFAULT_UNKNOWN_PRICE = (5.00, 25.00)


@dataclass
class ImageInput:
    data: bytes
    media_type: str = "image/jpeg"


@dataclass
class AIRequest:
    system: str
    user: str
    schema: dict
    images: list[ImageInput] = field(default_factory=list)
    max_tokens: int = 2000
    effort: str = "low"


@dataclass
class AIResult:
    data: dict
    input_tokens: int
    output_tokens: int
    model: str
    provider: str
    raw_text: str = ""


class AIError(RuntimeError):
    pass


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        val = json.loads(text)
    except ValueError as e:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            val = json.loads(text[start:end + 1])
        else:
            raise AIError(f"Model did not return JSON: {e}") from e
    if not isinstance(val, dict):
        raise AIError("Model JSON was not an object")
    return val


class Provider:
    name = "base"

    def __init__(self, api_key: str | None, options: dict | None = None,
                 transport: httpx.BaseTransport | None = None):
        self.api_key = api_key
        self.options = options or {}
        self.transport = transport

    def complete(self, model: str, req: AIRequest) -> AIResult:  # pragma: no cover - interface
        raise NotImplementedError


class AnthropicProvider(Provider):
    name = "anthropic"

    def complete(self, model: str, req: AIRequest) -> AIResult:
        import anthropic

        client = anthropic.Anthropic(api_key=self.api_key, max_retries=2, timeout=120,
                                     http_client=httpx.Client(transport=self.transport) if self.transport else None)
        content: list[dict] = []
        for img in req.images:
            content.append({"type": "image", "source": {"type": "base64", "media_type": img.media_type,
                                                        "data": base64.standard_b64encode(img.data).decode()}})
        content.append({"type": "text", "text": req.user})
        kwargs: dict[str, Any] = dict(
            model=model, max_tokens=req.max_tokens,
            # long, stable system prompts (owner knowledge base) are cached: later calls read them at ~10% price
            system=([{"type": "text", "text": req.system, "cache_control": {"type": "ephemeral"}}]
                    if len(req.system) > 6000 else req.system),
            messages=[{"role": "user", "content": content}],
            output_config={"effort": req.effort, "format": {"type": "json_schema", "schema": _strict_schema(req.schema)}},
        )
        try:
            resp = client.messages.create(**kwargs)
        except anthropic.RateLimitError as e:
            raise AIError(f"anthropic rate limited: {e.message}") from e
        except anthropic.AuthenticationError as e:
            raise AIError("anthropic authentication failed - check the API key") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise AIError("anthropic connection error") from e
        if resp.stop_reason == "refusal":
            raise AIError("model declined the request")
        if resp.stop_reason == "max_tokens" and kwargs["max_tokens"] < 4000:
            # the answer was cut mid-JSON ("Unterminated string"): ask once more with room to finish
            kwargs["max_tokens"] = min(4000, kwargs["max_tokens"] * 2)
            cut_in, cut_out = resp.usage.input_tokens, resp.usage.output_tokens  # the cut call is paid too
            try:
                resp = client.messages.create(**kwargs)
            except anthropic.APIError as e:
                raise AIError(f"anthropic API error: {e}") from e
        text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
        u = resp.usage
        # count cache writes (1.25x) and cache reads (0.1x) as their price-equivalent input tokens so costs stay true
        eff_in = (u.input_tokens + round(1.25 * (getattr(u, "cache_creation_input_tokens", 0) or 0))
                  + round(0.1 * (getattr(u, "cache_read_input_tokens", 0) or 0)))
        extra_in, extra_out = (locals().get("cut_in", 0), locals().get("cut_out", 0))
        return AIResult(_parse_json(text), eff_in + extra_in, u.output_tokens + extra_out,
                        getattr(resp, "model", model), self.name, text)


class OpenAIProvider(Provider):
    name = "openai"

    def complete(self, model: str, req: AIRequest) -> AIResult:
        base = self.options.get("base_url", "https://api.openai.com/v1").rstrip("/")
        parts: list[dict] = [{"type": "text", "text": req.user}]
        for img in req.images:
            b64 = base64.b64encode(img.data).decode()
            parts.append({"type": "image_url", "image_url": {"url": f"data:{img.media_type};base64,{b64}"}})
        body = {"model": model, "max_completion_tokens": req.max_tokens,
                "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": parts}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": "result", "schema": req.schema, "strict": False}}}
        with httpx.Client(transport=self.transport, timeout=120) as http:
            r = http.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {self.api_key}"})
        if r.status_code >= 400:
            raise AIError(f"openai error {r.status_code}: {r.text[:300]}")
        d = r.json()
        text = d["choices"][0]["message"].get("content") or ""
        u = d.get("usage", {})
        return AIResult(_parse_json(text), u.get("prompt_tokens", 0), u.get("completion_tokens", 0), model, self.name, text)


class GeminiProvider(Provider):
    name = "gemini"

    def complete(self, model: str, req: AIRequest) -> AIResult:
        parts: list[dict] = [{"text": req.user}]
        for img in req.images:
            parts.append({"inline_data": {"mime_type": img.media_type, "data": base64.b64encode(img.data).decode()}})
        body = {"system_instruction": {"parts": [{"text": req.system}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": req.max_tokens}}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        with httpx.Client(transport=self.transport, timeout=120) as http:
            r = http.post(url, json=body, headers={"x-goog-api-key": self.api_key or ""})
        if r.status_code >= 400:
            raise AIError(f"gemini error {r.status_code}: {r.text[:300]}")
        d = r.json()
        try:
            text = d["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            raise AIError("gemini returned no content") from e
        u = d.get("usageMetadata", {})
        return AIResult(_parse_json(text), u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0), model, self.name, text)


class OllamaProvider(Provider):
    name = "ollama"

    def complete(self, model: str, req: AIRequest) -> AIResult:
        base = self.options.get("base_url", "http://127.0.0.1:11434").rstrip("/")
        msg: dict[str, Any] = {"role": "user", "content": req.user}
        if req.images:
            msg["images"] = [base64.b64encode(i.data).decode() for i in req.images]
        body = {"model": model, "stream": False, "format": req.schema, "think": False, "keep_alive": "5m",
                "messages": [{"role": "system", "content": req.system}, msg],
                "options": {"num_predict": req.max_tokens, "num_ctx": self.options.get("num_ctx", 8192), "temperature": 0.3}}
        with httpx.Client(transport=self.transport, timeout=300) as http:
            r = http.post(f"{base}/api/chat", json=body)
            if r.status_code == 400 and "think" in r.text:            # a model without a thinking switch
                body.pop("think")
                r = http.post(f"{base}/api/chat", json=body)
        if r.status_code >= 400:
            raise AIError(f"ollama error {r.status_code}: {r.text[:300]}")
        d = r.json()
        text = d.get("message", {}).get("content", "")
        return AIResult(_parse_json(text), d.get("prompt_eval_count", 0), d.get("eval_count", 0), model, self.name, text)


PROVIDERS: dict[str, type[Provider]] = {
    "anthropic": AnthropicProvider, "openai": OpenAIProvider, "gemini": GeminiProvider, "ollama": OllamaProvider,
}
LOCAL_PROVIDERS = {"ollama"}


def price_for(route: str, overrides: dict | None = None) -> tuple[float, float]:
    if overrides and route in overrides:
        p = overrides[route]
        return float(p[0]), float(p[1])
    if route.startswith("ollama:"):
        return (0.0, 0.0)
    return PRICING.get(route, DEFAULT_UNKNOWN_PRICE)
