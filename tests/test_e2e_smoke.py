"""End-to-end smoke: start the REAL FastAPI app (uvicorn subprocess, temp database, fallback embedder, no network
beyond localhost) and call every endpoint the frontend uses, in the order a user would."""
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from test_resume import PDF

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
ORIGIN = "http://localhost:5173"
QUERY = "python machine learning internship"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    port = _free_port()
    env = {**os.environ, "MATCHLAB_DB": str(tmp_path_factory.mktemp("e2e") / "e2e.db"), "MATCHLAB_EMBEDDER": "fallback"}
    env.pop("GEMINI_API_KEY", None)
    proc = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                            cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=60)
    try:
        for _ in range(240):
            if proc.poll() is not None:
                raise RuntimeError("server exited: " + proc.stderr.read().decode()[-800:])
            try:
                if client.get("/health").status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.25)
        else:
            raise RuntimeError("server did not start")
        yield client
    finally:
        client.close()
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def ok(r, code=200):
    assert r.status_code == code, f"{r.request.method} {r.request.url.path} -> {r.status_code} {r.text[:300]}"
    return r.json()


def test_frontend_api_paths_all_exist_on_the_server(api):
    """Drift guard: every path src/api/client.ts calls is a real route (with a matching method)."""
    from app.main import app
    src = (ROOT / "frontend" / "src" / "api" / "client.ts").read_text(encoding="utf-8")
    calls = set()
    for m in re.finditer(r"fetch\(`\$\{BASE\}(/[^`?]*)", src):
        calls.add(("GET", m.group(1)))
    for m in re.finditer(r'post\(\s*[`"](/[^`"]*)[`"]\s*,\s*"(\w+)"', src):
        calls.add((m.group(2), m.group(1)))
    assert len(calls) >= 10
    routes = [(re.compile("^" + re.sub(r"\{[^}]+\}", "[^/]+", r.path) + "$"), r.methods) for r in app.routes if hasattr(r, "methods")]
    for method, path in calls:
        concrete = re.sub(r"\$\{[^}]+\}", "x", path)
        assert any(rx.match(concrete) and method in meths for rx, meths in routes), f"{method} {path} has no route"


def test_full_user_journey_against_the_real_app(api):
    # --- startup, CORS for the Vite dev server
    h = ok(api.get("/health"))
    assert h["status"] == "ok" and h["llm_configured"] is False
    pre = api.options("/search", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == ORIGIN

    # --- candidates and profile
    cands = ok(api.get("/candidates"))
    assert {"redacted_real", "synth_a", "synth_b"} <= {c["id"] for c in cands}
    prof = ok(api.get("/profiles/redacted_real"))
    assert prof["revision"] == 1 and prof["confirmed_missing_skills"] == [] and prof["projects"] and prof["skills"]

    # --- gaps need a search first
    assert api.get("/profiles/redacted_real/gaps").status_code == 404

    # --- search (what Discover calls)
    s1 = ok(api.post("/search", json={"candidate_id": "redacted_real", "query": QUERY, "page": 1, "ordering": "final",
                                      "request_id": "r1", "candidate_revision": 1, "page_size": 100}))
    assert s1["request_id"] == "r1" and s1["candidate_revision"] == 1 and s1["embedder"]["is_real"] is False
    assert s1["eligible_count"] == len(s1["results"]) > 0 and s1["intent"]["hard_constraints"]
    rec = s1["results"][0]["record"]
    m = ok(api.get(f"/matches/{rec['id']}"))
    assert m["record"] == rec and m["stale"] is False
    for o in ("bm25", "rrf"):
        assert ok(api.post("/search", json={"candidate_id": "redacted_real", "query": QUERY, "ordering": o, "request_id": "o"}))["ordering"] == o

    # --- jobs and freshness
    jobs = ok(api.get("/jobs"))
    assert len(jobs) >= 50 and {"apply_url", "official_link_status", "check_stale"} <= set(jobs[0])
    assert ok(api.post("/jobs/j01/verify"))["changed"] is False

    # --- gaps (Skill gaps tab)
    g1 = ok(api.get("/profiles/redacted_real/gaps"))
    assert g1["denominator"] == s1["eligible_count"] and g1["candidate_revision"] == 1 and "not a market-wide" in g1["scope"]
    assert ok(api.get("/profiles/redacted_real/gaps", params={"intent_id": s1["intent"]["id"]})) == g1

    # --- batched profile edit: ONE save = ONE new revision
    patch = {"expected_revision": 1, "request_id": "r2", "unaccept_skills": ["pytorch"], "confirm_missing": ["sql"],
             "add_skills": ["rust"], "fields": {"availability_from": "2027-01"}}
    p2 = ok(api.patch("/profiles/redacted_real", json=patch))
    assert p2["changed"] and p2["profile"]["revision"] == 2 and p2["search"]["request_id"] == "r2" and p2["search"]["candidate_revision"] == 2
    assert p2["gaps"]["candidate_revision"] == 2
    assert "sql" in {e["id"] for e in p2["gaps"]["missing_confirmed"]} | set(p2["profile"]["confirmed_missing_skills"])
    assert api.patch("/profiles/redacted_real", json={**patch, "request_id": "r3"}).status_code == 409        # outdated revision
    assert api.post("/search", json={"candidate_id": "redacted_real", "query": QUERY, "candidate_revision": 1}).status_code == 409
    # Undo "I don't have this": back to unknown/evidence-only
    p3 = ok(api.patch("/profiles/redacted_real", json={"expected_revision": 2, "unconfirm_missing": ["sql"]}))
    assert p3["profile"]["revision"] == 3 and p3["profile"]["confirmed_missing_skills"] == []
    assert api.get(f"/matches/{rec['id']}").status_code == 404                  # two revisions back: pruned
    # unticked pytorch is still supported by the MaskWall project: the note data is on the requirement
    s3 = ok(api.post("/search", json={"candidate_id": "redacted_real", "query": "pytorch machine learning internship", "page_size": 100}))
    notes = [mm["still_supported_by"] for h in s3["results"] + s3["needs_verification"] for mm in h["record"]["requirement_matches"] if mm["requirement_id"] == "pytorch"]
    assert notes and all(n == ["MaskWall - Privacy-First LLM Firewall"] for n in notes)

    # --- tailoring: suggest, refuse a trick, accept one, reject one
    t = ok(api.post("/profiles/redacted_real/tailor", json={"job_id": "j44"}))
    patches = t["patches"]
    assert len(patches) >= 2 and all(p["evidence"] and p["applies_now"] for p in patches)
    assert ok(api.get("/profiles/redacted_real/patches", params={"job_id": "j44"})) and len(ok(api.get("/profiles/redacted_real/patches"))) >= 2
    bad = api.post("/profiles/redacted_real/patches", json={"bullet_id": "p1b1", "proposed_text": "Built it, using Java.", "job_id": "j44"})
    assert bad.status_code == 422 and bad.json()["detail"]["reason"]
    texts = [p for p in patches if p["kind"] != "reorder"]
    acc, rej = texts[0], next(p for p in patches if p["id"] != texts[0]["id"])
    rev_before = ok(api.get("/profiles/redacted_real"))["revision"]
    d = ok(api.post(f"/patches/{acc['id']}/decision", json={"decision": "accept", "expected_revision": rev_before}))
    assert d["profile"]["revision"] == rev_before + 1 and d["patch"]["decision"] == "accepted"
    assert d["search"]["candidate_revision"] == rev_before + 1 and d["gaps"]["candidate_revision"] == rev_before + 1
    r = ok(api.post(f"/patches/{rej['id']}/decision", json={"decision": "reject"}))
    assert r["patch"]["decision"] == "rejected" and r["profile"] is None
    assert api.post(f"/patches/{acc['id']}/decision", json={"decision": "accept"}).status_code == 422

    # --- resume upload: original kept byte-for-byte; a tailoring edit on it never changes the file
    up = ok(api.post("/profiles/upload", content=PDF, headers={"content-type": "application/pdf"}))
    cid, rid = up["candidate_id"], up["resume_id"]
    assert ok(api.get(f"/profiles/{cid}"))["skills"]
    assert api.get(f"/resumes/{rid}/original").content == PDF
    assert ok(api.get(f"/resumes/{rid}/verify"))["unchanged"] is True
