"""
Authentication for the RiskRubric API.

Two principals:
  1. Scanner (submission ingestion): X-Scanner-Key header matched against
     bcrypt hash stored on the Scanner row.
  2. Admin (status transitions, governance): X-Admin-Key header matched
     against RR_ADMIN_API_KEY env var.

Auth0 JWT validation for admin is stubbed with a TODO — the CMC service
already has Auth0 wired via the same Auth0 tenant; connect when ready.
"""

import bcrypt
from fastapi import Header, HTTPException, Depends
from sqlalchemy.orm import Session
from .database import get_db
from .models import Scanner
from .config import settings


def verify_admin(x_admin_key: str = Header(...)) -> None:
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(status_code=403, detail="Invalid admin key")


def get_scanner_from_key(
    x_scanner_key: str = Header(...),
    db: Session = Depends(get_db),
) -> Scanner:
    """Resolve a scanner from its API key. Returns the Scanner ORM object."""
    scanners = db.query(Scanner).filter(
        Scanner.api_key_hash.isnot(None),
        Scanner.conformance_status == "conformant",
    ).all()

    for scanner in scanners:
        try:
            if bcrypt.checkpw(
                x_scanner_key.encode(),
                scanner.api_key_hash.encode(),
            ):
                return scanner
        except Exception:
            continue

    raise HTTPException(status_code=403, detail="Invalid or unrecognized scanner key")


def hash_api_key(raw_key: str) -> str:
    return bcrypt.hashpw(raw_key.encode(), bcrypt.gensalt()).decode()
