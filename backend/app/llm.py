"""One client for every free model provider we use.

Groq and Google AI Studio both expose OpenAI-compatible chat endpoints, so a
single code path covers them. Each call:

1. tries providers in order (default: Groq, then Gemini),
2. inside a provider, tries the preferred models it actually serves,
3. asks for JSON, repairs or re-asks once if the reply is not valid,
4. validates against a Pydantic model so the pipeline never sees bad shapes,
5. records calls and tokens per model, for the AI disclosure.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from .config import settings

T = TypeVar("T", bound=BaseModel)

BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}


@dataclass
class Keys:
    groq: str = ""
    gemini: str = ""
    tavily: str = ""
    byok: bool = False  # True when the visitor supplied their own key

    @classmethod
    def resolve(cls, groq: str | None = None, gemini: str | None = None,
                tavily: str | None = None) -> "Keys":
        byok = bool(groq or gemini)
        return cls(
            groq=groq or settings.groq_api_key,
            gemini=gemini or settings.gemini_api_key,
            tavily=tavily or settings.tavily_api_key,
            byok=byok,
        )

    def for_provider(self, name: str) -> str:
        return getattr(self, name, "")

    def any_llm(self) -> bool:
        return bool(self.groq or self.gemini)


class LLMError(RuntimeError):
    pass


UsageSink = Callable[[str, int, int], None]
EventSink = Callable[[str, str], None]

_model_cache: dict[tuple[str, str], tuple[float, list[str]]] = {}
_semaphore: asyncio.Semaphore | None = None


def _sem() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(settings.max_concurrency)
    return _semaphore


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def extract_json(text: str) -> Any:
    """Pull the first JSON object out of a model reply (fences, prose, think tags)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in reply")
    return json.loads(text[start : end + 1])


async def available_models(provider: str, key: str, client: httpx.AsyncClient) -> list[str]:
    """Preferred models this key can actually use, in preference order.

    Model names change over time; asking the provider (cached for an hour)
    keeps the app working when a model is retired."""
    preferred = settings.groq_models if provider == "groq" else settings.gemini_models
    cache_key = (provider, _key_hash(key))
    cached = _model_cache.get(cache_key)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    try:
        resp = await client.get(
            f"{BASE_URLS[provider]}/models",
            headers={"Authorization": f"Bearer {key}"},
            timeout=10,
        )
        resp.raise_for_status()
        served = {m["id"].removeprefix("models/") for m in resp.json().get("data", [])}
        chosen = [m for m in preferred if m in served] or preferred
    except Exception:
        chosen = preferred
    _model_cache[cache_key] = (time.time(), chosen)
    return chosen


def _payload(provider: str, model: str, messages: list[dict], temperature: float,
             max_tokens: int, minimal: bool, reasoning: str = "low") -> dict:
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if minimal:
        return body
    body["response_format"] = {"type": "json_object"}
    # Keep reasoning short: these calls are structured extraction, and speed
    # matters for a founder waiting on the screen.
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = reasoning
    elif provider == "gemini" and (model.startswith("gemini-2.5") or model.startswith("gemini-3")):
        body["reasoning_effort"] = reasoning
    return body


@dataclass
class LLM:
    keys: Keys
    on_usage: UsageSink | None = None
    on_event: EventSink | None = None
    on_fallback: Callable[[], None] | None = None
    _client: httpx.AsyncClient | None = field(default=None, repr=False)

    def _emit(self, level: str, message: str) -> None:
        if self.on_event:
            self.on_event(level, message)

    async def __aenter__(self) -> "LLM":
        self._client = httpx.AsyncClient(timeout=settings.llm_timeout_s)
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._client:
            await self._client.aclose()

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=settings.llm_timeout_s)
        return self._client

    async def json(self, purpose: str, system: str, user: str, schema: type[T],
                   temperature: float = 0.4, max_tokens: int = 2500, reasoning: str = "low") -> T:
        if settings.llm_mode == "fake":
            from . import fake_llm

            data = fake_llm.respond(purpose, user)
            if self.on_usage:
                self.on_usage("fake/offline-stub", len(system + user) // 4, 300)
            return schema.model_validate(data)

        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        errors: list[str] = []
        attempt = 0
        for provider in settings.provider_order:
            key = self.keys.for_provider(provider)
            if not key or provider not in BASE_URLS:
                continue
            models = (await available_models(provider, key, self.client))[:2]
            for model in models:
                try:
                    result = await self._call_validated(provider, model, key, messages, schema,
                                                        temperature, max_tokens, reasoning)
                    if attempt and self.on_fallback:
                        self.on_fallback()
                    return result
                except _SkipProvider as exc:
                    errors.append(f"{provider}: {exc}")
                    break
                except Exception as exc:  # noqa: BLE001 - try the next model
                    errors.append(f"{provider}/{model}: {exc}")
                    self._emit("warn", f"{purpose}: {provider}/{model} failed ({_short(exc)}), trying a backup model")
                attempt += 1
        if not errors:
            raise LLMError("No model provider is configured. Add GROQ_API_KEY or GEMINI_API_KEY.")
        raise LLMError(f"All free models failed for '{purpose}': " + " | ".join(errors[-4:]))

    async def _call_validated(self, provider: str, model: str, key: str, messages: list[dict],
                              schema: type[T], temperature: float, max_tokens: int,
                              reasoning: str = "low") -> T:
        text = await self._chat(provider, model, key, messages, temperature, max_tokens, reasoning)
        try:
            return schema.model_validate(extract_json(text))
        except (ValueError, ValidationError) as exc:
            # One repair round: show the model its own reply and the error.
            repair = messages + [
                {"role": "assistant", "content": text[:6000]},
                {"role": "user", "content": (
                    "That reply could not be used: " + _short(exc, 600) +
                    "\nReturn ONLY one valid JSON object that matches the requested format.")},
            ]
            text = await self._chat(provider, model, key, repair, 0.1, max_tokens)
            return schema.model_validate(extract_json(text))

    async def _chat(self, provider: str, model: str, key: str, messages: list[dict],
                    temperature: float, max_tokens: int, reasoning: str = "low") -> str:
        url = f"{BASE_URLS[provider]}/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        minimal = False
        for _ in range(3):
            body = _payload(provider, model, messages, temperature, max_tokens, minimal, reasoning)
            async with _sem():
                resp = await self.client.post(url, headers=headers, json=body)
            if resp.status_code in (401, 403):
                raise _SkipProvider(f"key rejected ({resp.status_code})")
            if resp.status_code == 429:
                wait = _retry_after(resp)
                if wait is not None and wait <= 8:
                    self._emit("warn", f"{provider} rate limit, waiting {wait:.0f}s")
                    await asyncio.sleep(wait + 0.5)
                    continue
                raise LLMError("rate limited")
            if resp.status_code == 400 and not minimal:
                minimal = True  # some models reject json mode / reasoning params
                continue
            if resp.status_code >= 400:
                raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            data = resp.json()
            usage = data.get("usage") or {}
            if self.on_usage:
                self.on_usage(f"{provider}/{model}", int(usage.get("prompt_tokens") or 0),
                              int(usage.get("completion_tokens") or 0))
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            if not content.strip():
                raise LLMError("empty reply")
            return content
        raise LLMError("gave up after retries")


class _SkipProvider(LLMError):
    pass


def _retry_after(resp: httpx.Response) -> float | None:
    for header in ("retry-after", "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens"):
        value = resp.headers.get(header)
        if not value:
            continue
        match = re.match(r"^([\d.]+)(ms|s)?$", value.strip())
        if match:
            seconds = float(match.group(1))
            return seconds / 1000 if match.group(2) == "ms" else seconds
        match = re.match(r"^(?:(\d+)m)?([\d.]+)s$", value.strip())
        if match:
            return int(match.group(1) or 0) * 60 + float(match.group(2))
    return None


def _short(exc: BaseException, limit: int = 140) -> str:
    text = str(exc).replace("\n", " ")
    return text[:limit] + ("…" if len(text) > limit else "")


async def transcribe(audio: bytes, filename: str, mime: str, keys: Keys) -> str:
    """Speech to text with Whisper on Groq's free tier."""
    if settings.llm_mode == "fake":
        return "A marketplace that matches freelance bookkeepers with small online shops."
    if not keys.groq:
        raise LLMError("Voice input needs a Groq key (free at console.groq.com).")
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            f"{BASE_URLS['groq']}/audio/transcriptions",
            headers={"Authorization": f"Bearer {keys.groq}"},
            data={"model": settings.transcribe_model, "response_format": "json", "temperature": "0"},
            files={"file": (filename, audio, mime)},
        )
    if resp.status_code >= 400:
        raise LLMError(f"Transcription failed (HTTP {resp.status_code})")
    return (resp.json().get("text") or "").strip()
