"""Gemini Developer API text adapter (Plan A provider; early slice of P5.02).

Plain REST over httpx (no SDK). Structured output via ``responseMimeType=application/json`` plus a response
schema. The key travels only in the ``x-goog-api-key`` header; error bodies pass through ``redact`` before they
reach an exception message. Data policy: on the free tier Google may use submitted content, so callers send only
public material (e.g. arXiv papers), never private project data, without approval.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

import httpx

from ris.common.redact import redact
from ris.sources.http import USER_AGENT

API = "https://generativelanguage.googleapis.com/v1beta"
RETRY_STATUS = {500, 502, 503, 504}


class ProviderError(RuntimeError):
    pass


@dataclass
class Generation:
    text: str
    model_version: str | None
    input_tokens: int
    output_tokens: int  # visible output + thinking tokens (both billed)
    finish_reason: str | None


class GeminiText:
    name = "gemini"

    def __init__(self, model: str, *, api_key: str | None = None, client: httpx.Client | None = None,
                 timeout: float = 300.0, retries: int = 2, backoff_s: float = 10.0):
        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise ProviderError("GEMINI_API_KEY is not set (put it in the gitignored .env)")
        self.model = model
        self._headers = {"x-goog-api-key": key, "User-Agent": USER_AGENT, "Content-Type": "application/json"}
        self.http = client or httpx.Client(timeout=timeout)
        self.retries = retries
        self.backoff_s = backoff_s

    def _post(self, path: str, body: dict) -> dict:
        url = f"{API}/models/{self.model}:{path}"
        for attempt in range(self.retries + 1):
            try:
                r = self.http.post(url, json=body, headers=self._headers)
            except httpx.HTTPError as exc:
                if attempt < self.retries:
                    time.sleep(self.backoff_s * (attempt + 1))
                    continue
                raise ProviderError(f"transport error: {type(exc).__name__}") from None
            if r.status_code == 200:
                return r.json()
            if r.status_code in RETRY_STATUS and attempt < self.retries:
                time.sleep(self.backoff_s * (attempt + 1))
                continue
            raise ProviderError(f"HTTP {r.status_code}: {redact(r.text[:400])}")
        raise ProviderError("unreachable")

    @staticmethod
    def _request(system: str, user: str) -> dict:
        return {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}]}

    def count_tokens(self, system: str, user: str) -> int:
        """Free call. Counts the prompt exactly as ``generate`` would send it."""
        req = {"model": f"models/{self.model}", **self._request(system, user)}
        return int(self._post("countTokens", {"generateContentRequest": req}).get("totalTokens", 0))

    def generate(self, system: str, user: str, *, schema: dict | None = None, max_output_tokens: int,
                 temperature: float = 0.4, thinking_budget: int | None = None) -> Generation:
        """``max_output_tokens`` covers thinking tokens too; set ``thinking_budget`` so they cannot use it all up."""
        cfg: dict = {"maxOutputTokens": max_output_tokens, "temperature": temperature}
        if thinking_budget is not None:
            cfg["thinkingConfig"] = {"thinkingBudget": thinking_budget}
        if schema is not None:
            cfg["responseMimeType"] = "application/json"
            cfg["responseSchema"] = schema
        data = self._post("generateContent", {**self._request(system, user), "generationConfig": cfg})
        cands = data.get("candidates") or []
        if not cands:
            block = (data.get("promptFeedback") or {}).get("blockReason")
            raise ProviderError(f"no candidates (blockReason={block})")
        c = cands[0]
        text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
        u = data.get("usageMetadata") or {}
        return Generation(text=text, model_version=data.get("modelVersion"),
                          input_tokens=int(u.get("promptTokenCount", 0)),
                          output_tokens=int(u.get("candidatesTokenCount", 0)) + int(u.get("thoughtsTokenCount", 0)),
                          finish_reason=c.get("finishReason"))
