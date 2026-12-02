"""Shared HTTP plumbing for real provider adapters."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.voice.base import ProviderNotConfiguredError, RealCallsDisabledError, VoiceProvider, VoiceProviderError

log = logging.getLogger(__name__)


class HttpVoiceProvider(VoiceProvider):
    base_url: str = ""

    def __init__(self, settings: Any, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client

    # subclasses provide auth headers
    def _headers(self) -> dict[str, str]:
        raise NotImplementedError

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=float(getattr(self.settings, "PROVIDER_HTTP_TIMEOUT_SECONDS", 20.0)))
        return self._client

    def _guard_outbound(self) -> None:
        if not getattr(self.settings, "ALLOW_REAL_CALLS", False):
            raise RealCallsDisabledError(self.name)
        missing = self.missing_config()
        if missing:
            raise ProviderNotConfiguredError(self.name, missing)

    def _request(self, method: str, path: str, *, json: dict | None = None) -> dict[str, Any]:
        url = f"{self.base_url.rstrip('/')}{path}"
        try:
            resp = self.client.request(method, url, json=json, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise VoiceProviderError(f"{self.name}: timeout calling {path}", recoverable=True) from exc
        except httpx.HTTPError as exc:
            raise VoiceProviderError(f"{self.name}: network error {type(exc).__name__}", recoverable=True) from exc
        if resp.status_code >= 400:
            recoverable = resp.status_code == 429 or resp.status_code >= 500
            detail = resp.text[:300]
            log.warning("%s API %s %s -> %s", self.name, method, path, resp.status_code)
            raise VoiceProviderError(f"{self.name}: HTTP {resp.status_code}: {detail}", recoverable=recoverable)
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError as exc:
            raise VoiceProviderError(f"{self.name}: invalid JSON response", recoverable=True) from exc

    def is_configured(self) -> bool:
        return not self.missing_config()
