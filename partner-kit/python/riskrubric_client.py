"""
RiskRubric submission client — reference implementation for scanner partners.

Zero dependencies beyond the standard library. Copy this file into your
pipeline or vendor it; it is Apache-2.0 like the rest of the partner kit.

Usage:

    from riskrubric_client import RiskRubricClient

    client = RiskRubricClient(
        api_key="rrk_live_...",                    # issued by CSA
        base_url="https://riskrubric.ai",          # or staging URL
    )

    # Single submission
    result = client.submit({
        "service_id": "svc-gpt-5o",
        "methodology_version_id": "mv-2-0-0",
        "trs": 0.142,                              # 0-1, higher = MORE risk
        "pillar_scores": {                         # 0-1000, higher = SAFER
            "transparency": 860, "reliability": 845, "security": 830,
            "privacy": 870, "safety": 880, "excessive_agency": 855,
        },
        "idempotency_key": "gpt-5o-2026-06-12-run1",
        "scan_started_at": "2026-06-12T08:00:00Z",
        "scan_completed_at": "2026-06-12T11:30:00Z",
        "evidence_uri": "https://partner.example/evidence/gpt-5o-0612",
        "reproducibility_runs": 3,
    })
    print(result["id"], result["status"])

    # Bulk backfill (auto-chunks into batches of 500)
    report = client.submit_batch(list_of_submissions)
    print(report["received"], report["rejected"], report["replayed"])

    # Poll status until published/rejected
    sub = client.get_submission(result["id"])

Errors raise RiskRubricError with .status_code and .errors (the
machine-readable validation_errors list when status_code == 422).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

USER_AGENT = "riskrubric-partner-client/1.0"
BATCH_LIMIT = 500


class RiskRubricError(Exception):
    """API error. .status_code is the HTTP status; .errors carries the
    validation_errors list for 422 rejections."""

    def __init__(self, message: str, status_code: int = 0, errors: list | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.errors = errors or []


class RiskRubricClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://riskrubric.ai",
        timeout: int = 30,
        max_retries: int = 3,
    ):
        if not api_key.startswith("rrk_"):
            raise ValueError("API key must start with 'rrk_' — request one from CSA")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    # -- public API ---------------------------------------------------------

    def submit(self, submission: dict) -> dict:
        """Submit one scan result. Returns the stored submission record.

        201 → status 'received' (enters CSA review → publish)
        200 → idempotent replay of an earlier identical submission
        422 → raises RiskRubricError with .errors (stored as rejected)
        """
        return self._request("POST", "/api/submissions", submission)

    def submit_batch(self, submissions: list[dict]) -> dict:
        """Submit many results; auto-chunks into batches of 500.

        Returns an aggregate report:
            {"total": N, "received": n1, "rejected": n2, "replayed": n3,
             "results": [{index, submission_id, status, errors, warnings}, ...]}
        Give every item an idempotency_key so re-running a failed backfill
        is always safe.
        """
        aggregate = {"total": 0, "received": 0, "rejected": 0,
                     "replayed": 0, "results": []}
        for start in range(0, len(submissions), BATCH_LIMIT):
            chunk = submissions[start:start + BATCH_LIMIT]
            r = self._request("POST", "/api/submissions/batch",
                              {"submissions": chunk})
            aggregate["total"] += r["total"]
            aggregate["received"] += r["received"]
            aggregate["rejected"] += r["rejected"]
            aggregate["replayed"] += r["replayed"]
            for item in r["results"]:
                item["index"] += start          # re-align to caller's list
                aggregate["results"].append(item)
        return aggregate

    def get_submission(self, submission_id: str) -> dict:
        """Fetch one of your submissions (status: received|validated|
        published|rejected|withdrawn|disputed)."""
        return self._request("GET", f"/api/submissions/{submission_id}")

    def list_submissions(self, status: str | None = None, limit: int = 50) -> list:
        """List your submissions, newest first."""
        qs = f"?limit={limit}" + (f"&status={status}" if status else "")
        return self._request("GET", f"/api/submissions{qs}")

    def current_methodology(self) -> dict:
        """The methodology version submissions must declare (public, no auth)."""
        return self._request("GET", "/api/methodology/current", auth=False)

    # -- internals ----------------------------------------------------------

    def _request(self, method: str, path: str, body: dict | None = None,
                 auth: bool = True) -> dict | list:
        url = self.base_url + path
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
        if auth:
            headers["Authorization"] = f"Bearer {self.api_key}"

        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(url, data=data, method=method,
                                         headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode())
            except urllib.error.HTTPError as e:
                payload = self._read_json(e)
                if e.code == 422:
                    detail = payload.get("detail", {})
                    sub = detail.get("submission", {}) if isinstance(detail, dict) else {}
                    raise RiskRubricError(
                        f"Submission rejected by validation gates "
                        f"(stored as id={sub.get('id')})",
                        status_code=422,
                        errors=sub.get("validation_errors", []),
                    ) from None
                if e.code in (401, 403):
                    raise RiskRubricError(
                        f"Authentication failed ({e.code}): "
                        f"{payload.get('detail', 'check your API key')}",
                        status_code=e.code,
                    ) from None
                if e.code >= 500 and attempt < self.max_retries - 1:
                    last_exc = e
                    time.sleep(2 ** attempt)     # 1s, 2s backoff
                    continue
                raise RiskRubricError(
                    f"HTTP {e.code}: {payload.get('detail', e.reason)}",
                    status_code=e.code,
                ) from None
            except urllib.error.URLError as e:
                if attempt < self.max_retries - 1:
                    last_exc = e
                    time.sleep(2 ** attempt)
                    continue
                raise RiskRubricError(f"Connection failed: {e.reason}") from None
        raise RiskRubricError(f"Retries exhausted: {last_exc}")

    @staticmethod
    def _read_json(e: urllib.error.HTTPError) -> dict:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {}
