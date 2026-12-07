"""LLM adapter — provider-agnostic, OpenAI-compatible.

Defaults to DeepSeek. Works unchanged with OpenAI, OpenRouter, Groq, Together,
Ollama's /v1 endpoint, or any local vLLM server: change LLM_BASE_URL + LLM_MODEL.

Every call is cost/latency logged to the events table so the dashboard can show
what the brain is spending.
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import settings
from .db import log_event


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            base_url=settings.llm_base_url.rstrip("/"),
            timeout=httpx.Timeout(90.0, connect=10.0),
            headers={
                "Authorization": f"Bearer {settings.llm_api_key}",
                "Content-Type": "application/json",
            },
        )
    return _client


def available() -> bool:
    return bool(settings.llm_api_key) and settings.llm_api_key.startswith("sk-")


async def chat(
    system: str,
    user: str,
    *,
    model: str | None = None,
    json_mode: bool = True,
    temperature: float | None = None,
    max_tokens: int = 1400,
    retries: int = 3,
) -> LLMResult:
    if not available():
        raise LLMError("No LLM API key configured. Set DEEPSEEK_API_KEY in .env")

    payload: dict[str, Any] = {
        "model": model or settings.llm_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": settings.llm_temperature if temperature is None else temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    last_exc: Exception | None = None
    started = time.perf_counter()

    for attempt in range(1, retries + 1):
        try:
            r = await _get_client().post("/chat/completions", json=payload)
            if r.status_code == 429 or r.status_code >= 500:
                raise LLMError(f"HTTP {r.status_code}: {r.text[:200]}")
            if r.status_code >= 400:
                raise LLMError(f"HTTP {r.status_code}: {r.text[:300]}")
            body = r.json()
            choice = (body.get("choices") or [{}])[0]
            text = (choice.get("message") or {}).get("content") or ""
            usage = body.get("usage") or {}
            res = LLMResult(
                text=text.strip(),
                model=body.get("model", payload["model"]),
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                latency_ms=int((time.perf_counter() - started) * 1000),
                raw=body,
            )
            log_event(
                "llm",
                f"{res.model} call ok",
                data={
                    "latency_ms": res.latency_ms,
                    "prompt_tokens": res.prompt_tokens,
                    "completion_tokens": res.completion_tokens,
                },
            )
            return res
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(min(2 ** attempt, 8))

    raise LLMError(f"LLM call failed after {retries} attempts: {last_exc}")


def parse_json(text: str) -> dict[str, Any]:
    """Tolerant JSON extraction — strips code fences, finds the outer object."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1] if "```" in cleaned[3:] else cleaned[3:]
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    cleaned = cleaned.strip().strip("`").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except json.JSONDecodeError:
                pass
    raise LLMError(f"Could not parse JSON from model output: {text[:300]}")


async def chat_json(system: str, user: str, **kwargs: Any) -> dict[str, Any]:
    res = await chat(system, user, json_mode=True, **kwargs)
    return parse_json(res.text)
