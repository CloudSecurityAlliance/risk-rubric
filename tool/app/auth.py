"""
Authentication for the RiskRubric API.

Two principals:
  1. Scanner (submission ingestion). Keys have the form:

         rrk_<env>_<key_id>_<secret>
         e.g. rrk_live_pgA7xK2m_9f86d081884c7d659a2feaa0c55ad015...

     The key_id segment is stored in clear on the Scanner row (indexed,
     unique) and used for O(1) lookup; the bcrypt hash of the FULL key is
     what's verified. Partners send the key either as
     `Authorization: Bearer rrk_...` (preferred) or the legacy
     `X-Scanner-Key` header — both are accepted.

  2. Admin (status transitions, governance): X-Admin-Key header compared
     in constant time against the RR_ADMIN_API_KEY env var.

Auth0 JWT validation for admin is stubbed with a TODO — the CMC service
already has Auth0 wired via the same Auth0 tenant; connect when ready.

Key provisioning: tool/manage_keys.py (CLI) or
POST /api/admin/scanners/{slug}/keys (admin API). The raw key is shown
exactly once at issuance; only the hash is retained.
"""

import hmac
import secrets

import bcrypt
from fastapi import Header, HTTPException, Depends
from sqlalchemy.orm import Session
from .database import get_db
from .models import Scanner
from .config import settings

KEY_PREFIX = "rrk"


def verify_admin(x_admin_key: str = Header(...)) -> None:
    if not hmac.compare_digest(x_admin_key, settings.admin_api_key):
        raise HTTPException(status_code=403, detail="Invalid admin key")


def parse_key_id(raw_key: str) -> str | None:
    """Extract the key_id segment from rrk_<env>_<key_id>_<secret>."""
    parts = raw_key.split("_")
    if len(parts) != 4 or parts[0] != KEY_PREFIX:
        return None
    return parts[2]


def _extract_key(authorization: str | None, x_scanner_key: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return x_scanner_key


def get_scanner_from_key(
    authorization: str | None = Header(None),
    x_scanner_key: str | None = Header(None),
    db: Session = Depends(get_db),
) -> Scanner:
    """Resolve a scanner from its API key. Returns the Scanner ORM object.

    Lookup is by the key_id segment (single indexed query + single bcrypt
    check), not a scan over all scanners.
    """
    raw_key = _extract_key(authorization, x_scanner_key)
    if not raw_key:
        raise HTTPException(
            status_code=401,
            detail="Missing API key. Send 'Authorization: Bearer rrk_...' "
                   "or the X-Scanner-Key header.",
        )

    key_id = parse_key_id(raw_key)
    if not key_id:
        raise HTTPException(
            status_code=403,
            detail="Malformed API key. Expected format: rrk_<env>_<key_id>_<secret>.",
        )

    scanner = (
        db.query(Scanner)
        .filter(Scanner.api_key_id == key_id, Scanner.api_key_hash.isnot(None))
        .first()
    )
    if not scanner or not bcrypt.checkpw(raw_key.encode(), scanner.api_key_hash.encode()):
        raise HTTPException(status_code=403, detail="Invalid or unrecognized scanner key")

    status = (
        scanner.conformance_status.value
        if hasattr(scanner.conformance_status, "value")
        else scanner.conformance_status
    )
    if status != "conformant":
        raise HTTPException(
            status_code=403,
            detail=f"Scanner {scanner.slug!r} is not conformant (status: {status}). "
                   "Submissions are accepted from conformant scanners only.",
        )
    return scanner


def generate_api_key(env: str = "live") -> tuple[str, str, str]:
    """Generate a new API key. Returns (raw_key, key_id, bcrypt_hash).

    The raw key must be delivered to the partner once and never stored.
    """
    key_id = secrets.token_urlsafe(6).replace("_", "").replace("-", "")[:8]
    secret = secrets.token_hex(24)
    raw_key = f"{KEY_PREFIX}_{env}_{key_id}_{secret}"
    return raw_key, key_id, hash_api_key(raw_key)


def hash_api_key(raw_key: str) -> str:
    return bcrypt.hashpw(raw_key.encode(), bcrypt.gensalt()).decode()
