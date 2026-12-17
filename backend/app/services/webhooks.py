"""HMAC-SHA256 signed webhook dispatcher interconnecting Use Case 2 (Skillora) -> Use Case 1 (Smart LMS)."""

import hashlib
import hmac
import json
import logging
import os
from typing import Any, Optional

from fastapi import FastAPI
import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import WebhookEvent

logger = logging.getLogger("skillora.webhooks")

_local_asgi_app: Optional[FastAPI] = None


def register_local_app(app: FastAPI) -> None:
    """Register the FastAPI ASGI app for deterministic in-process delivery during tests."""
    global _local_asgi_app
    _local_asgi_app = app


def compute_hmac_signature(raw_body: bytes, secret: Optional[str] = None) -> str:
    """Compute `sha256=<hmac_sha256_hex>` signature over raw JSON payload bytes."""
    key = (secret or get_settings().WEBHOOK_SECRET).encode("utf-8")
    digest = hmac.new(key, raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_hmac_signature(
    raw_body: bytes,
    signature_header: str,
    secret: Optional[str] = None,
) -> bool:
    """Constant-time verification of X-Skillora-Signature."""
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = compute_hmac_signature(raw_body, secret=secret)
    return hmac.compare_digest(expected, signature_header.strip())


async def dispatch_signed_webhook(
    db: Session,
    event_type: str,
    payload: dict[str, Any],
    target_url: Optional[str] = None,
) -> WebhookEvent:
    """Sign payload with HMAC-SHA256, dispatch via async httpx, and persist in WebhookEvent."""
    settings = get_settings()
    resolved_url = target_url or os.environ.get("LMS_WEBHOOK_URL") or settings.LMS_WEBHOOK_URL

    raw_body = json.dumps(payload, separators=(",", ":"), sort_keys=True, default=str).encode("utf-8")
    signature = compute_hmac_signature(raw_body)
    headers = {
        "Content-Type": "application/json",
        "X-Skillora-Event": event_type,
        "X-Skillora-Signature": signature,
    }

    http_status = 0
    delivered = False

    if "inprocess-asgi.local" not in resolved_url:
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.post(resolved_url, content=raw_body, headers=headers)
                http_status = resp.status_code
                delivered = 200 <= resp.status_code < 300
        except httpx.HTTPError as exc:
            logger.debug("Direct HTTP webhook delivery failed (%s); checking ASGI fallback.", exc)

    if not delivered and _local_asgi_app is not None and target_url is None:
        try:
            transport = httpx.ASGITransport(app=_local_asgi_app)
            async with httpx.AsyncClient(transport=transport, base_url="http://local-asgi") as client:
                resp = await client.post(
                    f"{settings.API_V1_PREFIX}/lms-uc1/webhook-receiver",
                    content=raw_body,
                    headers=headers,
                )
                http_status = resp.status_code
        except Exception as exc:
            logger.error("ASGI webhook dispatch failed: %s", exc)
            http_status = 502

    event_row = WebhookEvent(
        event_type=event_type,
        target_system="UseCase1-SmartLMS",
        signature=signature,
        http_status=http_status,
        payload_json=payload,
    )
    db.add(event_row)
    db.commit()
    db.refresh(event_row)
    logger.info(
        "WEBHOOK_DISPATCH | event_type=%s target=UseCase1-SmartLMS status=%s",
        event_type,
        http_status,
    )
    return event_row
