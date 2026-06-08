from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import Scanner
from .. import crud
from .services import _sub_dict

router = APIRouter(prefix="/api/scanners", tags=["scanners"])


def _scanner_dict(s, include_submissions=False):
    d = {
        "id": s.id, "slug": s.slug, "org_name": s.org_name,
        "display_name": s.display_name, "homepage_url": s.homepage_url,
        "logo_url": s.logo_url, "covered_service_types": s.covered_service_types,
        "conformance_status": s.conformance_status.value,
        "methodology_version": s.methodology_version,
        "contact": s.contact, "created_at": s.created_at,
    }
    if include_submissions:
        published = [sub for sub in s.submissions if sub.status.value == "published"]
        d["submissions"] = [_sub_dict(sub) for sub in published]
    return d


@router.get("")
def list_scanners(db: Session = Depends(get_db)):
    scanners = db.query(Scanner).all()
    return [_scanner_dict(s) for s in scanners]


@router.get("/{slug}")
def get_scanner(slug: str, db: Session = Depends(get_db)):
    scanner = crud.get_scanner_by_slug(db, slug)
    if not scanner:
        raise HTTPException(status_code=404, detail="Scanner not found")
    return _scanner_dict(scanner, include_submissions=True)
