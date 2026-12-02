"""Provider selection via configuration. Business logic never imports concrete adapters."""
from __future__ import annotations

from typing import Any

from app.voice.base import VoiceProvider

PROVIDER_NAMES = ("mock", "retell", "vapi", "bland")


def get_voice_provider(name: str | None, settings: Any) -> VoiceProvider:
    name = (name or settings.VOICE_PROVIDER or "mock").lower()
    if name == "mock":
        from app.voice.mock import MockProvider

        return MockProvider(settings)
    if name == "retell":
        from app.voice.retell import RetellProvider

        return RetellProvider(settings)
    if name == "vapi":
        from app.voice.vapi import VapiProvider

        return VapiProvider(settings)
    if name == "bland":
        from app.voice.bland import BlandProvider

        return BlandProvider(settings)
    raise ValueError(f"Unknown voice provider '{name}'")


def list_provider_statuses(settings: Any) -> list[dict[str, Any]]:
    out = []
    for n in PROVIDER_NAMES:
        p = get_voice_provider(n, settings)
        out.append({
            "name": n,
            "configured": p.is_configured(),
            "missing": p.missing_config(),
            "implementation_status": p.implementation_status,
            "is_real": p.is_real,
            "selected": n == settings.VOICE_PROVIDER,
        })
    return out
