"""
Mock API stub server for RiskRubric V2 prototypes.

Serves the Section 7 contract from static JSON files.
Run: python mock/server.py   (port 3001 by default)
Requires: pip install fastapi uvicorn
"""

import json
import math
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import uvicorn

ROOT = Path(__file__).parent
DATA = ROOT

app = FastAPI(title="RiskRubric V2 Mock API", version="0.0.1")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def load(filename):
    return json.loads((DATA / filename).read_text())


def grade_from_score(score):
    if score >= 900: return "A"
    if score >= 800: return "B"
    if score >= 700: return "C"
    if score >= 600: return "D"
    return "F"


def build_service_summary(svc, consensus):
    return {
        **svc,
        "consensus": consensus,
    }


@app.get("/api/services")
def list_services(
    type: str = Query(None),
    grade: str = Query(None),
    min_confidence: int = Query(None),
    q: str = Query(None),
):
    services = load("services.json")
    consensuses = {c["service_id"]: c for c in load("consensus.json")}

    results = []
    for svc in services:
        if type and svc["type"] != type:
            continue
        c = consensuses.get(svc["id"])
        if grade and (not c or c["consensus_grade"] != grade):
            continue
        if min_confidence and (not c or c["confidence_index"] < min_confidence):
            continue
        if q:
            q_lower = q.lower()
            if q_lower not in svc["name"].lower() and q_lower not in svc["vendor"].lower():
                continue
        results.append(build_service_summary(svc, c))

    return results


@app.get("/api/services/{slug}")
def get_service(slug: str):
    services = load("services.json")
    consensuses = {c["service_id"]: c for c in load("consensus.json")}
    submissions = load("submissions.json")
    scanners = {s["id"]: s for s in load("scanners.json")}

    svc = next((s for s in services if s["slug"] == slug), None)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")

    svc_submissions = [
        {**sub, "scanner": scanners.get(sub["scanner_id"])}
        for sub in submissions
        if sub["service_id"] == svc["id"] and sub["status"] == "published"
    ]

    return {
        **svc,
        "consensus": consensuses.get(svc["id"]),
        "submissions": svc_submissions,
    }


@app.get("/api/leaderboard")
def leaderboard(
    type: str = Query(None),
    sort: str = Query("consensus_score_1000"),
    pillar: str = Query(None),
):
    services = {s["id"]: s for s in load("services.json")}
    consensuses = load("consensus.json")
    submissions = {s["id"]: s for s in load("submissions.json")}
    scanners = {s["id"]: s for s in load("scanners.json")}

    def contributors(c):
        # Mirror the live API: partner attribution travels with every row
        seen, out = set(), []
        for sub_id in c.get("contributing_submission_ids", []):
            sub = submissions.get(sub_id)
            sc = scanners.get(sub["scanner_id"]) if sub else None
            if sc and sc["slug"] not in seen:
                seen.add(sc["slug"])
                out.append({"slug": sc["slug"], "org_name": sc["org_name"],
                            "logo_url": sc.get("logo_url")})
        return out

    rows = []
    for c in consensuses:
        svc = services.get(c["service_id"])
        if not svc:
            continue
        if type and svc["type"] != type:
            continue
        rows.append({
            "service": svc,
            "consensus_score_1000": c["consensus_score_1000"],
            "consensus_grade": c["consensus_grade"],
            "consensus_trs": c["consensus_trs"],
            "confidence_index": c["confidence_index"],
            "high_divergence": c.get("high_divergence", False),
            "pillar_means": c["pillar_means"],
            "pillar_divergence": c["pillar_divergence"],
            "contributing_scanners": contributors(c),
        })

    if pillar:
        rows.sort(key=lambda r: r["pillar_means"].get(pillar, 0), reverse=True)
        return rows
    sort_key = sort if sort in ("consensus_score_1000", "consensus_trs", "confidence_index") else "consensus_score_1000"
    reverse = sort_key != "consensus_trs"
    rows.sort(key=lambda r: r[sort_key], reverse=reverse)

    return rows


@app.get("/api/scanners")
def list_scanners():
    return load("scanners.json")


@app.get("/api/scanners/{slug}")
def get_scanner(slug: str):
    scanners = load("scanners.json")
    submissions = load("submissions.json")
    services = {s["id"]: s for s in load("services.json")}

    scanner = next((s for s in scanners if s["slug"] == slug), None)
    if not scanner:
        raise HTTPException(status_code=404, detail="Scanner not found")

    scanner_subs = [
        {**sub, "service": services.get(sub["service_id"])}
        for sub in submissions
        if sub["scanner_id"] == scanner["id"] and sub["status"] == "published"
    ]

    return {**scanner, "submissions": scanner_subs}


@app.get("/api/methodology/current")
def methodology_current():
    return load("methodology_version.json")


@app.get("/api/methodology/schema.json")
def methodology_schema():
    schema_path = ROOT.parent / "methodology.schema.json"
    return json.loads(schema_path.read_text())


@app.get("/api/compare")
def compare(ids: str = Query(...)):
    slugs = [s.strip() for s in ids.split(",")]
    services = {s["slug"]: s for s in load("services.json")}
    consensuses = {c["service_id"]: c for c in load("consensus.json")}
    submissions = load("submissions.json")
    scanners = {s["id"]: s for s in load("scanners.json")}

    result = []
    for slug in slugs:
        svc = services.get(slug)
        if not svc:
            continue
        c = consensuses.get(svc["id"])
        svc_subs = [
            {**sub, "scanner": scanners.get(sub["scanner_id"])}
            for sub in submissions
            if sub["service_id"] == svc["id"] and sub["status"] == "published"
        ]
        result.append({
            "service": svc,
            "consensus": c,
            "submissions": svc_subs,
        })

    return result


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=3001, reload=True)
