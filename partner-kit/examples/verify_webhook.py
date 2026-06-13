"""
Verify RiskRubric webhook signatures.

Drop into any web framework: pass the raw request body bytes and the
X-RiskRubric-Signature header value, plus the shared secret you gave CSA
at onboarding.
"""

import hashlib
import hmac


def verify_riskrubric_webhook(raw_body: bytes, signature_header: str, secret: str) -> bool:
    """True iff the webhook genuinely came from RiskRubric."""
    expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header or "")


# --- Flask example -----------------------------------------------------------
#
# @app.post("/riskrubric-webhook")
# def riskrubric_webhook():
#     if not verify_riskrubric_webhook(
#         request.get_data(),
#         request.headers.get("X-RiskRubric-Signature", ""),
#         os.environ["RISKRUBRIC_WEBHOOK_SECRET"],
#     ):
#         abort(401)
#     event = request.get_json()
#     if event["new_status"] == "published":
#         ...  # your score is live on riskrubric.ai
#     elif event["new_status"] == "rejected":
#         ...  # check event["validation_errors"], fix, resubmit
#     return "", 204
