"""
Best-effort webhook delivery for submission status changes.

If a Scanner row has webhook_url set, every status transition on its
submissions fires a POST:

    {
      "event": "submission.status_changed",
      "submission_id": "...",
      "service_id": "...",
      "old_status": "received",
      "new_status": "published",
      "validation_errors": [...],          # present when new_status=rejected
      "timestamp": "2026-06-12T20:00:00Z"
    }

Headers:
    X-RiskRubric-Signature: sha256=<hex HMAC-SHA256 of the raw body,
                                    keyed with the scanner's webhook_secret>
    X-RiskRubric-Event: submission.status_changed

Delivery is fire-and-forget (daemon thread, 5s timeout, no retries) —
partners poll GET /api/submissions/{id} as the source of truth; webhooks
are a convenience signal, not a delivery guarantee. Failures are logged
to the audit log as advisory entries by the caller when desired.
"""

import hashlib
import hmac
import json
import logging
import threading
import urllib.request
from datetime import datetime, timezone

logger = logging.getLogger("riskrubric.webhooks")

TIMEOUT_SECONDS = 5


def sign_payload(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _deliver(url: str, body: bytes, signature: str) -> None:
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-RiskRubric-Signature": signature,
            "X-RiskRubric-Event": "submission.status_changed",
            "User-Agent": "RiskRubric-Webhook/2.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            logger.info("Webhook delivered to %s (%s)", url, resp.status)
    except Exception as exc:  # best-effort: never propagate
        logger.warning("Webhook delivery to %s failed: %s", url, exc)


def notify_status_change(
    webhook_url: str | None,
    webhook_secret: str | None,
    submission_id: str,
    service_id: str,
    old_status: str | None,
    new_status: str,
    validation_errors: list | None = None,
) -> None:
    """Fire a status-change webhook in a daemon thread. No-op without a URL."""
    if not webhook_url:
        return
    payload = {
        "event": "submission.status_changed",
        "submission_id": submission_id,
        "service_id": service_id,
        "old_status": old_status,
        "new_status": new_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if validation_errors:
        payload["validation_errors"] = validation_errors
    body = json.dumps(payload).encode()
    signature = sign_payload(body, webhook_secret or "")
    threading.Thread(
        target=_deliver, args=(webhook_url, body, signature), daemon=True
    ).start()
