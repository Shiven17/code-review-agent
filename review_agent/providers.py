"""Pick a model provider from the environment, so the agent runs on Claude, Gemini's free tier, or a local model.

    LLM_PROVIDER=anthropic   needs ANTHROPIC_API_KEY
    LLM_PROVIDER=gemini      needs GEMINI_API_KEY (free tier available in Google AI Studio)
    LLM_PROVIDER=ollama      a local model, no key, e.g. `ollama run llama3.1`

With LLM_PROVIDER unset, the first provider whose key is present is used.
"""
from __future__ import annotations

import os
import re
import threading
import time

import requests

DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "gemini": "auto", "ollama": "llama3.1"}
# On Gemini's free tier the Flash Lite models allow far more requests per day than Flash.
SKIP_WORDS = ("tts", "image", "audio", "live", "transcribe", "embedding", "preview", "exp")
BASE_URLS = {"gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
             "ollama": "http://localhost:11434/v1"}


class OpenAICompatibleLLM:
    """Chat completions over HTTP. Throttles to a request rate and retries rate limits, which free tiers hit often."""

    def __init__(self, base_url: str, api_key: str, model: str, requests_per_minute: float = 0,
                 retries: int = 6, session: requests.Session | None = None, sleep=time.sleep):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key, self.model, self.retries = api_key, model, retries
        self.min_interval = 60.0 / requests_per_minute if requests_per_minute else 0.0
        self.session = session or requests.Session()
        self.sleep = sleep
        self._lock = threading.Lock()
        self._last = 0.0

    def _wait_turn(self):
        if not self.min_interval:
            return
        with self._lock:  # reviewers run in parallel threads; space their calls out
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            self._last = time.monotonic()

    def complete(self, system: str, user: str) -> str:
        body = {"model": self.model, "messages": [{"role": "system", "content": system},
                                                  {"role": "user", "content": user}]}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        for attempt in range(1, self.retries + 1):
            self._wait_turn()
            resp = self.session.post(self.url, json=body, headers=headers, timeout=120)
            if resp.status_code in (429, 500, 502, 503) and attempt < self.retries:
                retry_after = resp.headers.get("Retry-After")
                self.sleep(float(retry_after) if retry_after and retry_after.isdigit() else min(5 * 2 ** attempt, 90))
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"{self.model} request failed with {resp.status_code}: {resp.text[:300]}")
            return resp.json()["choices"][0]["message"]["content"] or ""
        raise RuntimeError("model request kept failing after retries")


def pick_gemini_model(model_ids: list[str], family: str = "flash-lite") -> str:
    """Newest stable model in a family, e.g. gemini-3.5-flash-lite over gemini-3.1-flash-lite."""
    ids = [m.removeprefix("models/") for m in model_ids]
    stable = [m for m in ids if family in m and not any(w in m for w in SKIP_WORDS)]
    candidates = stable or [m for m in ids if family in m]
    if not candidates:
        raise RuntimeError(f"no {family} model available to this key")

    def version(m: str) -> tuple:
        nums = re.findall(r"\d+(?:\.\d+)?", m)
        return (float(nums[0]) if nums else 0.0, -len(m))

    return max(candidates, key=version)


def list_models(base_url: str, api_key: str, session: requests.Session | None = None) -> list[str]:
    resp = (session or requests.Session()).get(base_url.rstrip("/") + "/models",
                                               headers={"Authorization": f"Bearer {api_key}"}, timeout=30)
    resp.raise_for_status()
    return [m["id"] for m in resp.json().get("data", [])]


def detect_provider(env=os.environ) -> str:
    if env.get("LLM_PROVIDER"):
        return env["LLM_PROVIDER"].lower()
    if env.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if env.get("GEMINI_API_KEY"):
        return "gemini"
    raise RuntimeError("Set ANTHROPIC_API_KEY or GEMINI_API_KEY, or LLM_PROVIDER=ollama for a local model")


def make_llm(provider: str | None = None, model: str | None = None, env=os.environ):
    provider = provider or detect_provider(env)
    model = model or env.get("LLM_MODEL") or DEFAULT_MODELS.get(provider)
    if provider == "anthropic":
        from .llm import AnthropicLLM
        return AnthropicLLM(env["ANTHROPIC_API_KEY"], model=model)
    if provider == "gemini":
        if model == "auto":
            model = pick_gemini_model(list_models(BASE_URLS["gemini"], env["GEMINI_API_KEY"]))
        rpm = float(env.get("LLM_RPM", "7"))  # stays under the free tier's per minute cap
        return OpenAICompatibleLLM(BASE_URLS["gemini"], env["GEMINI_API_KEY"], model, requests_per_minute=rpm)
    if provider == "ollama":
        return OpenAICompatibleLLM(env.get("OLLAMA_URL", BASE_URLS["ollama"]), "ollama", model)
    raise ValueError(f"unknown provider {provider!r}")
