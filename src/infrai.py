"""Small Infrai client for the error-capture boundary."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any

import requests


@dataclass
class InfraiError(RuntimeError):
    code: str
    detail: Any
    status_code: int

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


class _Errors:
    def __init__(self, client: "InfraiClient") -> None:
        self._client = client

    def capture(self, *, idempotency_key: str, exception: str, **payload: Any) -> dict[str, Any]:
        return self._client.request(
            "POST",
            "/v1/errors/capture",
            {**payload, "exception": exception},
            idempotency_key=idempotency_key,
        )


class InfraiClient:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str = "https://api.infrai.cc",
        max_rate_retries: int = 3,
    ) -> None:
        self.api_key = api_key or os.environ["INFRAI_API_KEY"]
        self.base_url = base_url.rstrip("/")
        self.max_rate_retries = max_rate_retries
        self.errors = _Errors(self)

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Idempotency-Key": idempotency_key,
        }
        for attempt in range(self.max_rate_retries + 1):
            response = requests.request(
                method=method,
                url=f"{self.base_url}{path}",
                json=payload,
                headers=headers,
                timeout=15,
            )
            try:
                envelope = response.json()
            except ValueError as exc:
                raise requests.HTTPError(
                    f"HTTP {response.status_code} returned a non-envelope response"
                ) from exc

            if response.status_code == 429 and attempt < self.max_rate_retries:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after else float(2**attempt)
                time.sleep(delay)
                continue

            if not envelope.get("ok"):
                detail = envelope.get("error") or {}
                code = detail.get("code", "unknown")
                raise InfraiError(code, detail, response.status_code)
            if response.status_code >= 500:
                raise requests.HTTPError(f"HTTP {response.status_code}")
            data = envelope.get("data")
            return data if isinstance(data, dict) else {"value": data}

        raise RuntimeError("rate-limit retry budget exhausted")
