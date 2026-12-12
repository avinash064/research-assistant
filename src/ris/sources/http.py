"""Polite HTTP client shared by all source adapters.

* Per-host minimum interval (arXiv asks for >= 3 s between requests).
* Bounded retries with exponential backoff on 429/5xx and transport errors; honours Retry-After.
* Hard timeouts and a response size cap.
* Generic User-Agent: no personal data is sent to external services.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

USER_AGENT = "ResearchIntelligenceStudio/0.1 (+research ingestion; polite client)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class FetchError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass
class Response:
    url: str
    status: int
    content: bytes
    content_type: str
    elapsed_s: float


class PoliteClient:
    def __init__(self, *, min_interval_s: dict[str, float] | None = None, max_retries: int = 4,
                 backoff_base_s: float = 2.0, timeout_s: float = 60.0, max_bytes: int = 200 * 2**20,
                 transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        self.min_interval = {"export.arxiv.org": 3.1, "arxiv.org": 3.1, **(min_interval_s or {})}
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self.max_bytes = max_bytes
        self._sleep = sleep
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        self._client = httpx.Client(timeout=timeout_s, follow_redirects=True, transport=transport,
                                    headers={"User-Agent": USER_AGENT})

    def close(self) -> None:
        self._client.close()

    def _throttle(self, host: str) -> None:
        interval = self.min_interval.get(host, 0.0)
        with self._lock:
            wait = self._last.get(host, 0.0) + interval - time.monotonic()
            if wait > 0:
                self._sleep(wait)
            self._last[host] = time.monotonic()

    def get(self, url: str, *, params: dict | None = None, headers: dict | None = None) -> Response:
        host = urlparse(url).hostname or ""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle(host)
            started = time.monotonic()
            try:
                with self._client.stream("GET", url, params=params, headers=headers) as r:
                    chunks, total = [], 0
                    for chunk in r.iter_bytes():
                        total += len(chunk)
                        if total > self.max_bytes:
                            raise FetchError(f"response exceeds {self.max_bytes} bytes: {url}")
                        chunks.append(chunk)
                    body = b"".join(chunks)
                    status = r.status_code
                    ctype = r.headers.get("content-type", "")
                    retry_after = r.headers.get("retry-after")
                    final_url = str(r.url)
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    self._sleep(self.backoff_base_s * 2**attempt)
                    continue
                raise FetchError(f"transport failure after {attempt + 1} attempts: {exc}", retryable=True) from exc
            if status in RETRY_STATUS and attempt < self.max_retries:
                delay = self.backoff_base_s * 2**attempt
                if retry_after and retry_after.isdigit():
                    delay = max(delay, min(float(retry_after), 300.0))
                self._sleep(delay)
                continue
            if status >= 400:
                raise FetchError(f"HTTP {status} for {final_url}", status=status, retryable=status in RETRY_STATUS)
            return Response(final_url, status, body, ctype, time.monotonic() - started)
        raise FetchError(f"exhausted retries: {last_exc}", retryable=True)
