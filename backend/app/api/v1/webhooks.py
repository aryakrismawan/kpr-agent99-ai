"""Provider webhooks (no JWT — authenticated by provider signature)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.services.pipeline import process_webhook
from app.voice.base import InvalidWebhookError
from app.voice.factory import PROVIDER_NAMES

router = APIRouter()
log = logging.getLogger(__name__)
MAX_BODY = 2 * 1024 * 1024


@router.post("/webhooks/{provider}")
async def receive(provider: str, request: Request) -> dict:
    if provider not in PROVIDER_NAMES:
        raise HTTPException(404, "Unknown provider")
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(413, "Payload too large")
    try:
        result = await run_in_threadpool(process_webhook, provider, body, dict(request.headers), dict(request.query_params))
    except InvalidWebhookError as exc:
        log.warning("rejected %s webhook: invalid signature", provider)
        raise HTTPException(401, "Invalid webhook signature") from exc
    except ValueError as exc:  # malformed JSON / schema
        raise HTTPException(400, "Malformed webhook payload") from exc
    return result
