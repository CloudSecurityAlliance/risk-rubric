"""
Scanner API key management CLI.

Usage:
    python tool/manage_keys.py issue <scanner-slug> [--env live|dev]
    python tool/manage_keys.py revoke <scanner-slug>
    python tool/manage_keys.py list

Keys have the form rrk_<env>_<key_id>_<secret>. The raw key is printed
exactly once at issuance; only the bcrypt hash (plus the cleartext key_id
for lookup) is stored. Issuing a new key rotates: the previous key stops
working immediately.

Env: RR_DATABASE_URL (same default as the app).
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import psycopg2

from app.auth import generate_api_key

DB_URL = os.environ.get(
    "RR_DATABASE_URL",
    "postgresql://riskrubric_user:riskrubric_secret@localhost:5432/riskrubric",
)


def _connect():
    return psycopg2.connect(DB_URL)


def issue(slug: str, env: str) -> int:
    raw_key, key_id, key_hash = generate_api_key(env)
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE scanners SET api_key_id=%s, api_key_hash=%s WHERE slug=%s "
            "RETURNING org_name",
            (key_id, key_hash, slug),
        )
        row = cur.fetchone()
        if not row:
            print(f"ERROR: no scanner with slug {slug!r}", file=sys.stderr)
            return 1
        cur.execute(
            "INSERT INTO audit_log (id, entity_type, entity_id, action, actor, new_state) "
            "VALUES (gen_random_uuid()::text, 'scanner', %s, 'key_issued', 'cli', %s::jsonb)",
            (slug, f'{{"api_key_id": "{key_id}"}}'),
        )
    print(f"Issued key for {row[0]} ({slug}).")
    print("Deliver this to the partner over a secure channel — it is shown ONCE:\n")
    print(f"    {raw_key}\n")
    return 0


def revoke(slug: str) -> int:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE scanners SET api_key_id=NULL, api_key_hash=NULL WHERE slug=%s "
            "RETURNING org_name",
            (slug,),
        )
        row = cur.fetchone()
        if not row:
            print(f"ERROR: no scanner with slug {slug!r}", file=sys.stderr)
            return 1
        cur.execute(
            "INSERT INTO audit_log (id, entity_type, entity_id, action, actor) "
            "VALUES (gen_random_uuid()::text, 'scanner', %s, 'key_revoked', 'cli')",
            (slug,),
        )
    print(f"Revoked key for {row[0]} ({slug}).")
    return 0


def list_keys() -> int:
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT slug, org_name, conformance_status, api_key_id IS NOT NULL "
            "FROM scanners ORDER BY slug"
        )
        rows = cur.fetchall()
    print(f"{'slug':<20} {'org':<20} {'conformance':<12} key?")
    for slug, org, status, has_key in rows:
        print(f"{slug:<20} {org:<20} {status:<12} {'yes' if has_key else 'no'}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    p_issue = sub.add_parser("issue")
    p_issue.add_argument("slug")
    p_issue.add_argument("--env", default="live", choices=["live", "dev"])
    p_revoke = sub.add_parser("revoke")
    p_revoke.add_argument("slug")
    sub.add_parser("list")

    args = p.parse_args()
    if args.cmd == "issue":
        return issue(args.slug, args.env)
    if args.cmd == "revoke":
        return revoke(args.slug)
    return list_keys()


if __name__ == "__main__":
    raise SystemExit(main())
