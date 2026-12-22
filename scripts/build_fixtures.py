"""Generate fixtures and BLANK label templates.

Inputs: official_jobs_v2.json (repo root; real public postings checked by the project owner).
Outputs (all committed):
  data/fixtures/jobs_public.json         22 public records (from official_jobs_v2.json, verified_by_user=true)
  data/fixtures/jobs_synthetic.json      18 synthetic edge cases (authored here, clearly marked)
  data/labels/expected_fields.json       expected normalized fields (authored from the posting text)
  data/labels/relevance_to_fill.csv      BLANK: relevance + expected_eligibility (filled externally)
  data/labels/expected_evidence_to_fill.csv  BLANK: expected evidence (redacted_real only)
  data/labels/jobs_for_labelling.md      readable dump of postings
This script never fills label cells and never touches an existing label CSV.

Run:  python scripts/build_fixtures.py
Re-running overwrites the *_to_fill.csv files, so do not re-run after you start labelling
(the script refuses if a label file already has filled cells, unless --force).
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-21T00:00:00Z"  # fixed fixture clock

JOBS: list[dict] = []
EXPECTED: dict[str, dict] = {}


def active(title: str, company: str) -> dict:
    return {"source": {"http_status": 200, "error": None,
                       "page_text": f"{title} - {company}. Apply now. Applications are open."},
            "official": None, "checked_at": NOW}


def J(id, title, company, loc_raw, text, covers, *, fresh=None, kind="company",
      official_url=None, **e):
    exp = dict(type="internship", location=None, work_mode=None, remote_region=None,
               pay_status="unknown", pay_min=None, pay_max=None, currency=None, period=None,
               required_skills=[], preferred_skills=[], other_requirements=[],
               eligible_grad_years=[], required_degree_levels=[], required_skill_groups=[],
               start_window=None, duration_months=None, verification_status="unknown", published_at=None, expires_at=None,
               canonical_group=id, official_url_confirmed=None)
    exp.update(e)
    EXPECTED[id] = exp
    JOBS.append({
        "id": id, "fixture_type": "synthetic", "source_kind": kind,
        "source_url": f"https://example.invalid/jobs/{id}", "retrieved_date": None,
        "verified_by_user": False, "official_url": official_url,
        "title_raw": title, "company_raw": company, "location_raw": loc_raw,
        "text": text, "freshness_fixture": fresh, "covers": covers,
    })


M = dict(pay_status="paid", currency="INR", period="month")
R = dict(work_mode="remote", remote_region="India")

J("j01", "Machine Learning Intern", "Northwind Labs", "Remote (India only)",
  "Stipend: INR 25,000-30,000 per month. Duration: 3 months, starting January 2027. Train and "
  "evaluate models on real product data. Requirements: Python, machine learning, PyTorch. Nice to "
  "have: SQL. Open to 2026 and 2027 graduates.", ["baseline", "grad_year_match"],
  fresh=active("Machine Learning Intern", "Northwind Labs"), **R, **M, pay_min=25000, pay_max=30000,
  required_skills=["python", "machine learning", "pytorch"], preferred_skills=["sql"],
  eligible_grad_years=[2026, 2027], start_window="2027-01", duration_months=3,
  verification_status="verified_active")
J("j02", "ML Engineer Intern", "Orchid Analytics", "Bengaluru (on-site)",
  "Perks: free meals, learning budget, monthly stipend of \u20b920,000, flexible hours. "
  "Requirements: Python, ML fundamentals, TensorFlow. Final-year students welcome.",
  ["pay_in_perks", "alias_ml", "grad_unstated"], fresh=active("ML Engineer Intern", "Orchid Analytics"),
  work_mode="onsite", location="Bengaluru", **M, pay_min=20000, pay_max=20000,
  required_skills=["python", "machine learning", "tensorflow"], verification_status="verified_active")
J("j03", "AI Research Intern", "Lumen Robotics", "Remote within India",
  "Compensation: competitive, to be discussed at interview. Requirements: Python, deep learning, "
  "NLP. Graduating 2026 or 2027.", ["undisclosed_pay"], **R,
  required_skills=["python", "deep learning", "nlp"], eligible_grad_years=[2026, 2027])
J("j04", "Data Science Intern", "Quartz Health", "Remote (India)",
  "This is an unpaid internship; academic credit and a reference letter are provided. "
  "Requirements: Python, pandas, statistics.", ["unpaid"], **R, pay_status="unpaid",
  required_skills=["python", "pandas", "statistics"])
J("j05", "Software Engineering Intern", "Banyan Systems", "Pune, on-site",
  "Stipend: 20,000 per month. Requirements: Java, SQL, Git. 2026 graduates.",
  ["unknown_currency"], work_mode="onsite", location="Pune", pay_status="paid", period="month",
  pay_min=20000, pay_max=20000, required_skills=["java", "sql", "git"], eligible_grad_years=[2026])
J("j06", "AI Intern", "Helix AI", "Remote, India",
  "Stipend INR 15,000 to 30,000 per month depending on interview performance. Requirements: "
  "Python, ML, scikit-learn. Preferred: Docker.", ["range_straddles_min", "alias_ml"], **R, **M,
  pay_min=15000, pay_max=30000, required_skills=["python", "machine learning", "scikit-learn"],
  preferred_skills=["docker"])
J("j07", "Backend Intern", "Cobalt Payments", "Gurugram, on-site only",
  "On-site in Gurugram, no remote option. Stipend INR 18,000 per month. Requirements: Python, "
  "FastAPI, SQL. 2026 and 2027 graduates.", ["location_mismatch"], work_mode="onsite",
  location="Gurugram", **M, pay_min=18000, pay_max=18000,
  required_skills=["python", "fastapi", "sql"], eligible_grad_years=[2026, 2027])
J("j08", "Frontend Developer Intern", "Pixelgrain", "Remote",
  "Remote position. Stipend INR 15,000/month. Requirements: React.js, JavaScript, Git.",
  ["remote_geo_unknown", "alias_react"], work_mode="remote", **M, pay_min=15000, pay_max=15000,
  required_skills=["react", "javascript", "git"])
J("j09", "Full Stack Engineer", "Tessera Cloud", "Bengaluru",
  "Full-time role. CTC 12-18 LPA. Requirements: React, Node.js, TypeScript, SQL. 0-1 years of "
  "experience. Open to 2025 and 2026 graduates.", ["fulltime_vs_internship"], type="full_time",
  location="Bengaluru", pay_status="paid", currency="INR", period="year", pay_min=1200000,
  pay_max=1800000, required_skills=["react", "node.js", "typescript", "sql"],
  other_requirements=["0-1 years experience"], eligible_grad_years=[2025, 2026])
J("j10", "Machine Learning Engineer", "Vertex Mobility", "Remote within India",
  "Full-time. Salary INR 20-30 LPA. Requirements: Python, machine learning, PyTorch, Docker, AWS. "
  "3+ years of experience.", ["fulltime_vs_internship"], type="full_time", **R,
  pay_status="paid", currency="INR", period="year", pay_min=2000000, pay_max=3000000,
  required_skills=["python", "machine learning", "pytorch", "docker", "aws"],
  other_requirements=["3+ years experience"])
J("j11", "Machine Learning Intern", "Northwind Labs", "Remote India",
  "(via JobBoardX) 3-month internship, January 2027 start. Stipend INR 25,000 - 30,000 / month. "
  "Skills: Python, Machine Learning, PyTorch. Good to have: SQL. 2026 and 2027 graduates.",
  ["duplicate"], kind="aggregator", **R, **M, pay_min=25000, pay_max=30000,
  required_skills=["python", "machine learning", "pytorch"], preferred_skills=["sql"],
  eligible_grad_years=[2026, 2027], start_window="2027-01", duration_months=3, canonical_group="j01")
J("j12", "Data Analyst Intern", "Marigold Retail", "Remote (India)",
  "Stipend INR 12,000 per month. Applications close on 30 November 2026. Requirements: SQL, data "
  "analysis, Python.", ["explicit_deadline"], **R, **M, pay_min=12000, pay_max=12000,
  required_skills=["sql", "data analysis", "python"], verification_status="expired",
  expires_at="2026-11-30")
J("j13", "NLP Intern", "Sparrow Labs", "Remote India",
  "INR 22,000 per month. Requirements: Python, NLP, PyTorch.", ["closed_404"],
  fresh={"source": {"http_status": 404, "error": None, "page_text": ""}, "official": None,
         "checked_at": NOW}, **R, **M, pay_min=22000, pay_max=22000,
  required_skills=["python", "nlp", "pytorch"], verification_status="verified_closed")
J("j14", "Computer Vision Intern", "Aperture Vision", "Remote India",
  "INR 24,000 per month. Requirements: Python, computer vision, PyTorch.", ["http200_closure_text"],
  fresh={"source": {"http_status": 200, "error": None,
                    "page_text": "Computer Vision Intern - Aperture Vision. We are no longer "
                                 "accepting applications for this position."},
         "official": None, "checked_at": NOW}, **R, **M, pay_min=24000, pay_max=24000,
  required_skills=["python", "computer vision", "pytorch"], verification_status="verified_closed")
J("j15", "DevOps Intern", "Stratus Infra", "Remote India",
  "INR 16,000 per month. Requirements: Docker, AWS, Linux.", ["check_error"],
  fresh={"source": {"http_status": None, "error": "timeout", "page_text": ""}, "official": None,
         "checked_at": NOW}, **R, **M, pay_min=16000, pay_max=16000,
  required_skills=["docker", "aws", "linux"], verification_status="check_error")
J("j16", "Data Engineer Intern", "Delta Streams", "Remote India",
  "Posted 2026-12-10. INR 20,000 per month. Requirements: Python, SQL, Apache Spark.",
  ["official_match"], kind="aggregator",
  official_url="https://careers.example.invalid/delta-streams/data-engineer-intern",
  fresh={"source": {"http_status": 200, "error": None,
                    "page_text": "Data Engineer Intern - Delta Streams. Apply now."},
         "official": {"http_status": 200, "error": None,
                      "page_text": "Data Engineer Intern - Delta Streams. Apply now."},
         "checked_at": NOW}, **R, **M, pay_min=20000, pay_max=20000,
  required_skills=["python", "sql", "spark"], published_at="2026-12-10",
  verification_status="verified_active", official_url_confirmed=True)
J("j17", "ML Intern", "Delta Streams", "Remote India",
  "INR 22,000 per month. Requirements: Python, machine learning, scikit-learn.",
  ["official_mismatch", "alias_ml"], kind="aggregator",
  official_url="https://careers.example.invalid/delta-streams/senior-ml-engineer",
  fresh={"source": {"http_status": 200, "error": None,
                    "page_text": "ML Intern - Delta Streams. Apply now."},
         "official": {"http_status": 200, "error": None,
                      "page_text": "Senior ML Engineer - Delta Streams. 5+ years required."},
         "checked_at": NOW}, **R, **M, pay_min=22000, pay_max=22000,
  required_skills=["python", "machine learning", "scikit-learn"],
  verification_status="verified_active", official_url_confirmed=False)
J("j18", "Research Intern", "Prism Labs", "Remote India",
  "INR 30,000 per month. Open to 2025 graduates only. Requirements: Python, ML, statistics.",
  ["grad_year_mismatch"], **R, **M, pay_min=30000, pay_max=30000,
  required_skills=["python", "machine learning", "statistics"], eligible_grad_years=[2025])
J("j19", "AI Intern", "Kestrel AI", "Remote India",
  "INR 28,000 per month. Open to 2026 graduates. Requirements: Python, PyTorch, NLP.",
  ["grad_year_match"], **R, **M, pay_min=28000, pay_max=28000,
  required_skills=["python", "pytorch", "nlp"], eligible_grad_years=[2026])
J("j20", "Python Developer Intern", "Oakridge Software", "Remote India",
  "INR 15,000 per month. Requirements: Python.", ["few_requirements"], **R, **M,
  pay_min=15000, pay_max=15000, required_skills=["python"])
J("j21", "Growth Analytics Intern", "Bluebird Commerce", "Remote India",
  "INR 10,000 per month. We are looking for curious, motivated people who learn fast and enjoy "
  "solving problems.", ["insufficient_info"], **R, **M, pay_min=10000, pay_max=10000)
J("j22", "LLM Applications Intern", "Nimbus AI", "Remote (India)",
  "INR 35,000-40,000 per month. Requirements: Python, LLM, FastAPI. Preferred: Docker. "
  "2026-2027 graduates.", ["baseline"], fresh=active("LLM Applications Intern", "Nimbus AI"),
  **R, **M, pay_min=35000, pay_max=40000, required_skills=["python", "llm", "fastapi"],
  preferred_skills=["docker"], eligible_grad_years=[2026, 2027], verification_status="verified_active")
J("j23", "Data Science Intern", "Redwood Insights", "Bengaluru, on-site",
  "INR 20,000-25,000 per month. Requirements: Python, pandas, scikit-learn, SQL. Preferred: "
  "statistics.", ["baseline"], fresh=active("Data Science Intern", "Redwood Insights"),
  work_mode="onsite", location="Bengaluru", **M, pay_min=20000, pay_max=25000,
  required_skills=["python", "pandas", "scikit-learn", "sql"], preferred_skills=["statistics"],
  verification_status="verified_active")
J("j24", "Frontend Intern", "Loom & Co", "Remote India",
  "INR 18,000 per month. Requirements: React, TypeScript, CSS. Preferred: Tailwind.",
  ["baseline"], **R, **M, pay_min=18000, pay_max=18000,
  required_skills=["react", "typescript", "css"], preferred_skills=["tailwind"])
J("j25", "Full-Stack Intern", "Fernhill", "Remote India",
  "INR 20,000-25,000 per month. Requirements: React, Node.js, TypeScript, MongoDB.",
  ["baseline"], fresh=active("Full-Stack Intern", "Fernhill"), **R, **M, pay_min=20000,
  pay_max=25000, required_skills=["react", "node.js", "typescript", "mongodb"],
  verification_status="verified_active")
J("j26", "Backend Intern", "Granite Tech", "Pune (hybrid)",
  "INR 22,000 per month. Requirements: Java, SQL, Docker.", ["baseline"], work_mode="hybrid",
  location="Pune", **M, pay_min=22000, pay_max=22000, required_skills=["java", "sql", "docker"])
J("j27", "ML Intern", "Saffron AI", "Remote India",
  "INR 15,000 per month. Requirements: Python, machine learning, scikit-learn. Preferred: Docker.",
  ["baseline"], **R, **M, pay_min=15000, pay_max=15000,
  required_skills=["python", "machine learning", "scikit-learn"], preferred_skills=["docker"])
J("j28", "AI Intern", "Willow Data", "Remote India",
  "Stipend INR 5,000 per week. Requirements: Python, ML, TensorFlow.", ["period_mismatch", "alias_ml"],
  **R, pay_status="paid", currency="INR", period="week", pay_min=5000, pay_max=5000,
  required_skills=["python", "machine learning", "tensorflow"])
J("j29", "Computer Vision Intern", "Zenith Imaging", "Remote India",
  "INR 26,000 per month. Requirements: Python, OpenCV, deep learning. Preferred: PyTorch.",
  ["baseline"], **R, **M, pay_min=26000, pay_max=26000,
  required_skills=["python", "opencv", "deep learning"], preferred_skills=["pytorch"])
J("j30", "Data Analyst Intern", "Tangerine Retail", "Remote India",
  "INR 14,000 per month. Requirements: SQL, Excel, data analysis. Preferred: Tableau.",
  ["baseline"], **R, **M, pay_min=14000, pay_max=14000,
  required_skills=["sql", "excel", "data analysis"], preferred_skills=["tableau"])
J("j31", "Software Engineer Intern", "Arbor Global", "Remote, worldwide",
  "USD 800 per month. Requirements: Python, Git, SQL.", ["currency_mismatch"],
  work_mode="remote", remote_region="Worldwide", pay_status="paid", currency="USD", period="month",
  pay_min=800, pay_max=800, required_skills=["python", "git", "sql"])
J("j32", "ML Research Intern", "Cedar Research", "Remote India",
  "INR 30,000-35,000 per month. Requirements: Python, PyTorch, deep learning. Preferred: NLP. "
  "Open to 2026-2027 graduates.", ["baseline"], fresh=active("ML Research Intern", "Cedar Research"),
  **R, **M, pay_min=30000, pay_max=35000, required_skills=["python", "pytorch", "deep learning"],
  preferred_skills=["nlp"], eligible_grad_years=[2026, 2027], verification_status="verified_active")
J("j33", "Python Backend Intern", "Maple Cloud", "Remote India",
  "INR 20,000 per month. Start date: January 2027. Requirements: Python, FastAPI, SQL, Docker.",
  ["availability_match"], fresh=active("Python Backend Intern", "Maple Cloud"), **R, **M,
  pay_min=20000, pay_max=20000, required_skills=["python", "fastapi", "sql", "docker"],
  start_window="2027-01", verification_status="verified_active")
J("j34", "MLOps Intern", "Foxglove Systems", "Bengaluru, on-site",
  "INR 25,000 per month. Start date: 1 December 2026. Requirements: Python, Docker, AWS, ML.",
  ["availability_mismatch", "alias_ml"], work_mode="onsite", location="Bengaluru", **M,
  pay_min=25000, pay_max=25000, required_skills=["python", "docker", "aws", "machine learning"],
  start_window="2026-12")
J("j35", "Data Science Intern", "Ivory Metrics", "Remote India",
  "Compensation is performance-based incentives; no fixed amount. Requirements: Python, "
  "statistics, SQL.", ["undisclosed_pay"], **R, required_skills=["python", "statistics", "sql"])
J("j36", "AI Intern", "Juniper AI", "Remote India",
  "INR 20,000 per month. Requirements: Python, ML, NLP. Preferred: LLM.", ["alias_ml"], **R, **M,
  pay_min=20000, pay_max=20000, required_skills=["python", "machine learning", "nlp"],
  preferred_skills=["llm"])
J("j37", "Full Stack Intern", "Quill Apps", "Pune, on-site",
  "INR 17,000 per month. Requirements: React, Node.js, SQL.", ["baseline"], work_mode="onsite",
  location="Pune", **M, pay_min=17000, pay_max=17000, required_skills=["react", "node.js", "sql"])
J("j38", "Software Intern", "Larkspur", "Remote India",
  "INR 25,000 - 35,000 per month. Requirements: Python, JavaScript, Git.", ["baseline"], **R, **M,
  pay_min=25000, pay_max=35000, required_skills=["python", "javascript", "git"])
J("j39", "ML Consultant (6-month contract)", "Mosaic Advisory", "Remote India",
  "Contract, 6 months. INR 80,000 per month. Requirements: Python, ML, AWS.",
  ["contract_type", "alias_ml"], type="contract", duration_months=6,
  other_requirements=["6-month contract"], **R, **M, pay_min=80000, pay_max=80000,
  required_skills=["python", "machine learning", "aws"])
J("j40", "Associate Data Scientist", "Harbor Analytics", "Hyderabad",
  "Full-time. 8-10 LPA. Requirements: Python, SQL, ML, statistics. Open to 2025 and 2026 graduates.",
  ["fulltime_vs_internship", "alias_ml"], type="full_time", location="Hyderabad",
  pay_status="paid", currency="INR", period="year", pay_min=800000, pay_max=1000000,
  required_skills=["python", "sql", "machine learning", "statistics"],
  eligible_grad_years=[2025, 2026])


# ---- keep ~18 synthetic edge cases; every regression case stays covered (see tests) ----
KEEP = ["j01", "j02", "j04", "j05", "j06", "j07", "j08", "j10", "j11", "j12", "j14", "j15",
        "j16", "j17", "j18", "j20", "j34", "j39"]
SYN = [j for j in JOBS if j["id"] in KEEP]
SYN_EXP = {k: v for k, v in EXPECTED.items() if k in KEEP}

# ---- public records: imported as given; expected fields authored only from the excerpt ----
PUB_DEFAULT = dict(type="internship", location=None, work_mode=None, remote_region=None,
                   pay_status="unknown", pay_min=None, pay_max=None, currency=None, period=None,
                   required_skills=[], preferred_skills=[], other_requirements=[],
                   eligible_grad_years=[], required_degree_levels=[], required_skill_groups=[],
                   start_window=None, duration_months=None, verification_status="verified_active", published_at=None, expires_at=None,
                   official_url_confirmed=True)
PUB_EXP_RAW = {
 "p01": dict(work_mode="remote", remote_region="India",
             required_skills=["python", "django", "git", "sql"], preferred_skills=["next.js", "jquery"],
             other_requirements=["pursuing or recently completed CS or related degree", "easy DSA"]),
 "p02": dict(work_mode="remote", remote_region="India", required_degree_levels=["bachelor"],
             required_skills=["python", "data structures", "algorithms", "api", "embeddings",
                              "vector databases", "rag", "prompt engineering", "tool calling", "git",
                              "rest api", "json"],
             required_skill_groups=[{"kind": "any_of", "skills": ["llm", "chatbots", "agents"], "min_required": 1}],
             preferred_skills=["langchain", "langgraph", "llamaindex", "crewai", "autogen"],
             other_requirements=["B.Tech/B.E. in CS or AI", "backend concepts"]),
 "p03": dict(location="Bengaluru", work_mode="onsite", eligible_grad_years=[2027],
             required_degree_levels=["bachelor", "master"],
             required_skills=[], required_skill_groups=[{"kind": "any_of", "skills": ["java", "c", "c++", "scala", "python"], "min_required": 1}],
             start_window="2027-01", duration_months=5,
             other_requirements=["CGPA 8 and above", "circuital branches only", "preferably CS"]),
 "p04": dict(location="Bengaluru", required_degree_levels=["mba"],
             other_requirements=["currently enrolled in an MBA or management programme (IIM, ISB or equivalent)"]),
 "p05": dict(location="Bengaluru", pay_status="paid",
             required_skills=["owasp top 10", "penetration testing", "burp suite", "metasploit", "nmap",
                              "postman", "scripting"],
             required_skill_groups=[{"kind": "any_of", "skills": ["python", "go", "java", "javascript"], "min_required": 1}],
             preferred_skills=["aws", "gcp"],
             other_requirements=["CTFs or bug bounties", "communication",
                                 "bug bounty hall of fame preferred", "open source security work preferred"]),
 "p06": dict(location="Bengaluru", work_mode="onsite", pay_status="paid",
             required_skills=["python", "llm", "testing", "debugging"],
             required_skill_groups=[{"kind": "any_of", "skills": ["prompting", "fine-tuning", "retrieval", "agents", "evaluation"], "min_required": 1}],
             other_requirements=["AI/ML project depth with LLMs and rigorous evaluation",
                                 "one end-to-end project", "systems thinking", "full-time onsite"]),
 "p07": dict(location="Bengaluru", work_mode="onsite", required_skills=["debugging"],
             other_requirements=["CS or Engineering degree from a Tier 1 college",
                                 "programming fundamentals in any modern language",
                                 "at least one prior backend or AI internship",
                                 "interest in distributed systems and serverless",
                                 "problem solving", "open source or backend/AI projects preferred"]),
 "p08": dict(work_mode="remote", remote_region="India",
             required_skills=["data structures", "algorithms", "system design", "rag", "agentic ai", "llm"],
             preferred_skills=["gen ai", "ai frameworks", "cloud platforms", "api integration"],
             other_requirements=["pursuing or recently completed CS or related degree", "problem solving",
                                 "end-to-end AI/ML projects", "communication"]),
 "p09": dict(work_mode="remote", remote_region="India", required_degree_levels=["bachelor"],
             eligible_grad_years=[2023, 2024, 2025],
             required_skills=["test automation", "test automation frameworks", "software testing",
                              "browser developer tools"],
             other_requirements=["bachelor's in computer science or computer engineering"]),
 "p10": dict(location="Bengaluru", required_skills=["java", "spring", "html", "css", "javascript", "react", "struts"],
             contradictions=["work_mode"]),
 "p11": dict(location="Chennai", required_degree_levels=["master", "phd"],
             required_skills=["sql", "statistics", "experimentation", "a/b testing"],
             required_skill_groups=[{"kind": "any_of", "skills": ["python", "r"], "min_required": 1}],
             preferred_skills=["tableau", "data modelling", "machine learning"],
             other_requirements=["MS or PhD degree",
                                 "analytics or internship experience preferred"]),
 "p12": dict(location="Bengaluru", required_degree_levels=["bachelor", "master"],
             required_skills=["user research", "design thinking", "service design", "journey mapping",
                              "information architecture", "product interface design",
                              "human-computer interaction", "data visualisation", "accessibility"],
             other_requirements=["design, HCI or related field", "communication"]),
 "p13": dict(work_mode="remote", remote_region="United States",
             required_skills=["data structures", "algorithms", "system design", "rag", "agentic ai", "llm"],
             preferred_skills=["gen ai", "ai frameworks", "cloud platforms", "api integration"],
             other_requirements=["pursuing or recently completed CS or related degree", "problem solving",
                                 "end-to-end AI/ML projects", "communication"]),
 "p14": dict(work_mode="remote", remote_region="United States", pay_status="paid", pay_min=20, pay_max=20,
             currency="USD", period="hour", start_window="2027-06", expires_at="2027-02-14",
             other_requirements=["current student or graduated within 12 months"]),
 "p15": dict(work_mode="remote", remote_region="United States", pay_status="paid", pay_min=25, pay_max=25,
             currency="USD", period="hour", start_window="2027-06", expires_at="2027-02-14",
             other_requirements=["current student or recent graduate"]),
 "p16": dict(work_mode="remote", remote_region="United States", required_degree_levels=["master", "phd"],
             required_skills=["python", "llm fine-tuning", "nlp", "deep learning"],
             required_skill_groups=[{"kind": "any_of", "skills": ["c++", "java"], "min_required": 1}],
             preferred_skills=["aws", "google cloud"],
             other_requirements=["master's or PhD students"]),
 "p17": dict(location="Bengaluru", verification_status="verified_closed"),
 "p18": dict(work_mode="remote", remote_region="US and Canada", pay_status="paid", pay_min=46.15,
             pay_max=46.15, currency="USD", period="hour", eligible_grad_years=[2028, 2029],
             expires_at="2026-10-16", verification_status="verified_closed"),
 "p19": dict(work_mode="remote", remote_region="US and Canada", verification_status="verified_closed"),
 "p20": dict(work_mode="remote", remote_region="Ireland", start_window="2027-01",
             duration_months=6, verification_status="verified_closed"),
 "p21": dict(location="Bengaluru", verification_status="verified_closed"),
 "p22": dict(location="Bengaluru", duration_months=6, expires_at="2026-12-06",
             verification_status="expired"),
}
PUB_COVERS = {
 "p01": ["undisclosed_pay"],
 "p03": ["grad_year_stated", "onsite_only", "start_window_stated", "any_of_skill_list"],
 "p04": ["degree_level_mismatch", "insufficient_info"],
 "p05": ["pay_paid_amount_unknown", "any_of_skill_list"], "p06": ["pay_paid_amount_unknown", "any_of_skill_list"],
 "p07": ["insufficient_info"], "p09": ["grad_year_stated", "grad_year_mismatch", "degree_level_stated"],
 "p10": ["contradictory_sources"], "p11": ["degree_level_mismatch", "any_of_skill_list"],
 "p13": ["near_duplicate_not_merged", "remote_region_us"],
 "p14": ["currency_mismatch", "period_mismatch", "explicit_deadline", "insufficient_info"],
 "p15": ["currency_mismatch", "period_mismatch", "explicit_deadline", "insufficient_info",
         "taught_on_the_job_not_required"],
 "p16": ["degree_level_mismatch", "remote_region_us"], "p17": ["closed_404"],
 "p18": ["closed_redirect", "grad_year_stated"], "p19": ["closed_text"], "p20": ["closed_text"],
 "p21": ["closed_404"], "p22": ["expired_deadline"],
}
CLOSED_FETCH = {  # what the owner observed; no values invented
 "p17": dict(http_status=404, error=None, page_text="Page returns 404: posting might have closed or been removed."),
 "p18": dict(http_status=None, error=None, page_text="Link redirects to the company job list; posting not present."),
 "p19": dict(http_status=None, error=None, page_text="Page says the job is no longer open."),
 "p20": dict(http_status=None, error=None, page_text="Page says the job is no longer open."),
 "p21": dict(http_status=404, error=None, page_text="Workday returns 404 for this posting."),
 "p22": dict(http_status=None, error=None, page_text="Workday refuses the posting. End date 6 December 2026."),
}


def build_public() -> tuple[list[dict], dict[str, dict]]:
    src = json.loads((ROOT / "official_jobs_v2.json").read_text(encoding="utf-8"))
    jobs, exp = [], {}
    for r in src:
        pid = r["id"]
        if r["fixture_type"] != "public" or not r["source_url"].startswith("http"):
            raise SystemExit(f"{pid}: not a public record with a real URL")
        if pid in CLOSED_FETCH:
            fetch = CLOSED_FETCH[pid]
        else:
            fetch = dict(http_status=None, error=None, page_text=(
                f'Open on the official page as checked by the project owner on {r["retrieved_date"]}: '
                f'{r["title"]} - {r["company"]}.'))
        jobs.append({
            "id": pid, "fixture_type": "public", "source_kind": "company",
            "source_url": r["source_url"], "retrieved_date": r["retrieved_date"],
            "verified_by_user": True, "official_url": r["official_url"],
            "title_raw": r["title"], "company_raw": r["company"], "location_raw": r["location"],
            "text": r["excerpt"], "excerpt_type": r["excerpt_type"], "observed_status": r["status"],
            "freshness_fixture": {"source": {**fetch, "error": fetch["error"]}, "official": None,
                                  "checked_at": r["retrieved_date"] + "T00:00:00Z", "curated": True},
            "covers": PUB_COVERS.get(pid, ["baseline"]),
        })
        e = dict(PUB_DEFAULT); e.update(PUB_EXP_RAW[pid]); e["canonical_group"] = pid
        e.setdefault("contradictions", [])
        exp[pid] = e
    return jobs, exp


QUERIES = json.loads((ROOT / "data/labels/queries.json").read_text(encoding="utf-8"))
EVIDENCE_JOBS = ["j01", "j02", "j06", "j16", "j17", "p01", "p02", "p06", "p08", "p10"]


def dump(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_label_templates(root: Path, jobs: list[dict], queries: list[dict], expected: dict) -> list[str]:
    """Create BLANK label templates only if absent. Existing files are never opened or overwritten."""
    rel = root / "data/labels/relevance_to_fill.csv"
    evi = root / "data/labels/expected_evidence_to_fill.csv"
    created = []
    title = {j["id"]: f'{j["title_raw"]} - {j["company_raw"]}' for j in jobs}
    if not rel.exists():
        with rel.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["query_id", "query_text", "candidate_id", "job_id", "job_title",
                        "relevance", "expected_eligibility", "notes"])
            for q in queries:
                for j in jobs:
                    w.writerow([q["id"], q["text"], q["candidate_id"], j["id"], title[j["id"]], "", "", ""])
        created.append(rel.name)
    if not evi.exists():
        with evi.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["candidate_id", "job_id", "requirement", "expected_state",
                        "evidence_quote_or_bullet_id"])
            for jid in EVIDENCE_JOBS:
                e = expected[jid]
                reqs = e["required_skills"] + [x for g in e.get("required_skill_groups", []) for x in g["skills"]]
                for skill in reqs:
                    w.writerow(["redacted_real", jid, skill, "", ""])
        created.append(evi.name)
    return created


def main() -> None:
    fx = ROOT / "data/fixtures/jobs_synthetic.json"
    ex = ROOT / "data/labels/expected_fields.json"
    # synthetic records beyond the generated KEEP set (e.g. j41-j54) live only in the fixture files
    old_syn = json.loads(fx.read_text(encoding="utf-8")) if fx.exists() else []
    old_exp = json.loads(ex.read_text(encoding="utf-8")) if ex.exists() else {}
    keep_ids = {j["id"] for j in SYN}
    extras = [j for j in old_syn if j["id"] not in keep_ids]
    extra_exp = {j["id"]: {"required_skill_groups": [], **old_exp[j["id"]]} for j in extras}

    pub, pub_exp = build_public()
    syn_all = sorted(SYN + extras, key=lambda j: int(j["id"][1:]))
    allj = pub + syn_all
    allexp = {**pub_exp, **SYN_EXP, **extra_exp}
    dump(ROOT / "data/fixtures/jobs_public.json", pub)
    dump(fx, syn_all)
    dump(ex, allexp)
    created = write_label_templates(ROOT, allj, QUERIES, allexp)

    lines = ["# Jobs for labelling (generated)\n",
             "Records p01-p22 are public (condensed excerpts, not word for word). Records j* are synthetic.\n"]
    for j in allj:
        extra = f' | observed status: {j["observed_status"]}' if j.get("observed_status") else ""
        lines.append(f'## {j["id"]} [{j["fixture_type"]}] - {j["title_raw"]} @ {j["company_raw"]}\n'
                     f'*Location:* {j["location_raw"]}  \n*Source:* {j["source_kind"]}{extra}\n\n{j["text"]}\n')
    (ROOT / "data/labels/jobs_for_labelling.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {len(pub)} public + {len(syn_all)} synthetic jobs; label files created: {created or 'none (existing files untouched)'}")


if __name__ == "__main__":
    main()
