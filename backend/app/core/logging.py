"""Structured-ish logging configuration with PII-safe defaults."""
from __future__ import annotations

import logging
import sys


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if getattr(root, "_kpr_configured", False):
        root.setLevel(level.upper())
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s", "%Y-%m-%dT%H:%M:%S%z")
    )
    root.handlers = [handler]
    root.setLevel(level.upper())
    root._kpr_configured = True  # type: ignore[attr-defined]
    # Quiet noisy libraries
    for noisy in ("httpx", "httpcore", "httpx2", "httpcore2", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def mask_phone(phone: str | None) -> str:
    """+6281234567890 -> +62812****890. Never log full numbers."""
    if not phone:
        return ""
    if len(phone) <= 8:
        return phone[:2] + "****"
    return f"{phone[:6]}****{phone[-3:]}"
