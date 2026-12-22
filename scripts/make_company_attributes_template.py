"""Write data/fixtures/company_attributes.json: every company name from the job data, all values null.

Fill the values yourself from sources you can cite (source, as_of). Never overwrites an existing file unless --force.
Usage: backend/.venv/Scripts/python.exe scripts/make_company_attributes_template.py [--force]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.ingest import load_jobs  # noqa: E402

OUT = ROOT / "data" / "fixtures" / "company_attributes.json"


def main() -> None:
    if OUT.exists() and "--force" not in sys.argv:
        sys.exit(f"{OUT} exists; pass --force to overwrite")
    jobs, _ = load_jobs()
    names = sorted({j.company for j in jobs})
    blank = {"size": None, "funding": None, "business_model": None, "customers": None, "source": None, "as_of": None}
    OUT.write_text(json.dumps({n: dict(blank) for n in names}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(names)} companies to {OUT}")


if __name__ == "__main__":
    main()
