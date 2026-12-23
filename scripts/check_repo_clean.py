"""Fail if a tracked file is private or secret. Usable locally and in CI.

    python scripts/check_repo_clean.py [--repo PATH] [--untracked]

Rules (the matched text is never printed, only file, line and rule name):
  private_path    anything under data/private/, any *.db / *.sqlite / *.sqlite3 file, .env files (not .env.example),
                  PDF or Word files under data/private/ or under an exports/ folder
  secret_pattern  private key blocks and API-key-like strings (sk-..., AKIA..., ghp_..., xox..., AIza...)
  email           an email address whose domain is not example.invalid / example.com, or example@gmail.com
Checks tracked files (git ls-files); --untracked also checks files git would add (not ignored).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

MAX_BYTES = 2_000_000
ALLOWED_EMAIL_DOMAINS = {"example.invalid", "example.com"}
ALLOWED_EMAILS = {"example@gmail.com"}
SECRET_PATTERNS = {
    "private_key_block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "openai_style_key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "slack_token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")


def path_problems(rel: str) -> list[str]:
    p = PurePosixPath(rel)
    parts, name, low = p.parts, p.name, p.name.lower()
    out = []
    if parts[:2] == ("data", "private"):
        out.append("private_path: under data/private/")
    if low.endswith((".db", ".sqlite", ".sqlite3")):
        out.append("private_path: database file")
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        out.append("private_path: .env file")
    if low.endswith((".pdf", ".docx")) and (parts[:2] == ("data", "private") or "exports" in parts[:-1]):
        out.append("private_path: exported or private resume")
    return out


def scan_text(rel: str, text: str) -> list[str]:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for rule, rx in SECRET_PATTERNS.items():
            if rx.search(line):
                out.append(f"{rel}:{n}: secret_pattern: {rule}")
        for m in EMAIL.finditer(line):
            full = m.group(0).lower()
            if m.group(1).lower() not in ALLOWED_EMAIL_DOMAINS and full not in ALLOWED_EMAILS:
                out.append(f"{rel}:{n}: email: address outside the allowed example domains")
    return out


def list_files(repo: Path, untracked: bool) -> list[str]:
    args = ["git", "ls-files", "-z"] + (["-co", "--exclude-standard"] if untracked else [])
    raw = subprocess.run(args, cwd=repo, capture_output=True, check=True).stdout
    return sorted({f for f in raw.decode("utf-8", "replace").split("\0") if f})


def check(repo: Path, untracked: bool = False) -> list[str]:
    problems = []
    for rel in list_files(repo, untracked):
        for pr in path_problems(rel):
            problems.append(f"{rel}: {pr}")
        f = repo / rel
        if not f.is_file() or f.stat().st_size > MAX_BYTES:
            continue
        data = f.read_bytes()
        if b"\0" in data:
            continue
        problems += scan_text(rel, data.decode("utf-8", "replace"))
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--untracked", action="store_true", help="also check files git would add")
    a = ap.parse_args(argv)
    problems = check(Path(a.repo), a.untracked)
    for p in problems:
        print(p)
    print(f"repo check: {'FAILED, ' + str(len(problems)) + ' problem(s)' if problems else 'clean'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
