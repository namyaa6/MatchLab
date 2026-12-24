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
    env = {**os.environ, "MATCHLAB_DB": str(tmp_path_factory.mktemp("e2e") / "e2e.db"), "MATCHLAB_EMBEDDER": "fallback",
           "MATCHLAB_EXPORTS_DIR": str(tmp_path_factory.mktemp("exports"))}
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
    for m in re.finditer(r'post\(\s*[`"](/[^`"?]*)[^`"]*[`"]\s*,\s*"(\w+)"', src):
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

    # --- intent chips (Discover: "Read my search" -> edit -> confirm -> Find roles)
    parsed = ok(api.post("/intent", json={"query": QUERY}))
    assert parsed["hard_constraints"] and not any(c["confirmed_by_user"] for c in parsed["hard_constraints"])
    base = {"candidate_id": "redacted_real", "query": QUERY, "page_size": 100}
    sug = ok(api.post("/search", json={**base, "intent": {"hard_constraints": parsed["hard_constraints"], "soft_preferences": parsed["soft_preferences"]}}))
    assert sug["intent"]["hard_constraints"] == [] and len(sug["suggested_not_applied"]) == len(parsed["hard_constraints"])
    conf = [{**c, "confirmed_by_user": True} for c in parsed["hard_constraints"]]
    done = ok(api.post("/search", json={**base, "intent": {"hard_constraints": conf, "soft_preferences": parsed["soft_preferences"]}}))
    assert done["suggested_not_applied"] == [] and len(done["intent"]["hard_constraints"]) == len(conf)
    assert done["excluded_count"] == len(done["excluded"]) > 0 and all(x["reasons"] for x in done["excluded"])
    assert done["excluded_count"] > sug["excluded_count"]                         # confirming made the chips real gates
    assert done["eligible_count"] + done["needs_verification_count"] < sug["eligible_count"] + sug["needs_verification_count"]
    bad = api.post("/search", json={**base, "intent": {"hard_constraints": [{"key": "type", "value": "nonsense", "hard": True, "confirmed_by_user": True}], "soft_preferences": []}})
    assert bad.status_code == 422 and isinstance(bad.json()["detail"], str)       # plain-language message
    # job detail (click a result)
    hit = done["results"][0]
    md = ok(api.get(f"/matches/{hit['record']['id']}"))
    assert md["weights"] == {"fit": 0.7, "retrieval": 0.3} and md["gate"]["constraints"] and md["job"]["id"] == hit["job"]["id"]
    assert all(c["status"] in ("met", "needs_check", "not_met") for c in md["gate"]["constraints"])
    lines = md["explanation"] if "explanation" in md else hit["record"]["explanation"]
    assert any(l.startswith("Fit score") for l in lines) and any(l.startswith("Ranking score") for l in lines)

    # --- saved search preferences (Profile "Your search" + Discover chips)
    opts = ok(api.get("/preferences/options"))
    assert {t["id"] for t in opts["job_types"]} == {"internship", "full_time", "contract"} and opts["categories"]
    assert ok(api.get("/profiles/redacted_real/preferences"))["paid_only"] is False          # default = no preference
    assert ok(api.post("/intent", json={"query": QUERY, "candidate_id": "redacted_real"})) == parsed       # none saved: unchanged
    rev_before = ok(api.get("/profiles/redacted_real"))["revision"]
    saved = ok(api.put("/profiles/redacted_real/preferences", json={"min_stipend_inr_month": 15000, "job_types": ["internship"], "roles": ["ML engineer"]}))
    assert saved["min_stipend_inr_month"] == 15000
    assert ok(api.get("/profiles/redacted_real"))["revision"] == rev_before                     # no profile revision
    withp = ok(api.post("/intent", json={"query": "roles", "candidate_id": "redacted_real"}))
    pc = [c for c in withp["hard_constraints"] if c.get("source") == "profile"]
    assert {c["key"] for c in pc} == {"min_pay", "types"} and all(c["confirmed_by_user"] for c in pc)
    assert api.put("/profiles/redacted_real/preferences", json={"job_types": ["part_time"]}).status_code == 422
    ok(api.put("/profiles/redacted_real/preferences", json={}))                                   # clear again: later steps see no preferences

    # --- skill casing and the full-resume draft (Build tailored resume): build, edit, save, export both formats
    disp = ok(api.get("/skills/display"))
    assert disp["pytorch"] == "PyTorch" and disp["fastapi"] == "FastAPI" and disp["node.js"] == "Node.js"
    rev0 = ok(api.get("/profiles/redacted_real"))["revision"]
    built = ok(api.post("/profiles/redacted_real/resume-draft/build", json={"job_id": "j44"}))
    assert [s["kind"] for s in built["draft"]["sections"]] == ["summary", "skills", "education", "experience", "projects", "certifications"]
    assert api.get("/profiles/redacted_real/resume-draft", params={"job_id": "j44"}).status_code == 404
    dr = built["draft"]
    dr["header"] = {"name": "Sample Person", "email": "sample@example.invalid", "phone": "", "links": [], "tagline": "", "location": ""}
    proj = next(s for s in dr["sections"] if s["kind"] == "projects")
    proj["items"][0]["bullets"].append({"id": "mine", "text": "Wrote the project documentation.", "source_id": None, "bold": []})
    bad = api.put("/profiles/redacted_real/resume-draft", json={"job_id": "j44", "draft": {**dr, "sections": [
        {**sec, "items": [{**it, "bullets": [*it["bullets"], {"id": "x", "text": "Built the UI with React.", "source_id": None}]} for it in sec["items"][:1]] + sec["items"][1:]}
        if sec["kind"] == "projects" else sec for sec in dr["sections"]]}, "base": built["base"]})
    assert bad.status_code == 422 and bad.json()["detail"]["refusals"][0]["message"]
    sv = ok(api.put("/profiles/redacted_real/resume-draft", json={"job_id": "j44", "draft": dr, "base": built["base"]}))
    assert sv["saved_at"] and ok(api.get("/profiles/redacted_real/resume-draft", params={"job_id": "j44"}))["draft"] == dr
    assert ok(api.get("/profiles/redacted_real"))["revision"] == rev0
    pdf = api.post("/profiles/redacted_real/resume-draft/export", params={"job_id": "j44", "format": "pdf"})
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-" and "X-Export-Name" in pdf.headers
    dx = api.post("/profiles/redacted_real/resume-draft/export", params={"job_id": "j44", "format": "docx"})
    assert dx.status_code == 200 and dx.content[:2] == b"PK"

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

    # --- resume upload: original kept byte-for-byte; building and exporting a tailored resume never changes the file
    up = ok(api.post("/profiles/upload", content=PDF, headers={"content-type": "application/pdf"}))
    cid, rid = up["candidate_id"], up["resume_id"]
    assert ok(api.get(f"/profiles/{cid}"))["skills"]
    assert api.get(f"/resumes/{rid}/original").content == PDF
    assert ok(api.get(f"/resumes/{rid}/verify"))["unchanged"] is True
