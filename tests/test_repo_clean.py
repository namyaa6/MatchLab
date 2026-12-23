"""scripts/check_repo_clean.py on temporary fake repos. Fake secrets are assembled at run time so this file itself is clean."""
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_repo_clean", ROOT / "scripts" / "check_repo_clean.py")
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


def make_repo(tmp_path, files: dict[str, str | bytes]):
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes) else content.encode())
    git("add", "-A", "-f")
    return tmp_path


def run(tmp_path, files):
    return C.check(make_repo(tmp_path, files))


def test_clean_repo_passes_and_allows_env_example_and_example_emails(tmp_path):
    files = {"README.md": "hello", ".env.example": "KEY=\n", "a.txt": "sample@example.invalid " + "example@" + "gmail.com x@example.com",
             "data/fixtures/x.json": "{}"}
    assert run(tmp_path, files) == []


def test_private_paths_fail(tmp_path):
    files = {"data/private/resume.pdf": b"%PDF", "data/private/notes.txt": "x", "backend/m.db": b"x", "a/b.sqlite": b"x",
             ".env": "A=1", ".env.local": "A=1", "out/exports/cv.docx": b"x"}
    out = "\n".join(run(tmp_path, files))
    for name in ("data/private/resume.pdf", "data/private/notes.txt", "backend/m.db", "a/b.sqlite", ".env:", ".env.local", "out/exports/cv.docx"):
        assert name in out, name


def test_secret_patterns_fail_and_value_is_never_printed(tmp_path):
    secrets = {"k.txt": "key = sk-" + "a1B2" * 8, "aws.txt": "AKIA" + "A1B2C3D4E5F6G7H8",
               "gh.txt": "ghp_" + "a1B2c3" * 7, "slack.txt": "xoxb-" + "1234567890-abcdef",
               "pem.txt": "-----BEGIN " + "RSA PRIVATE KEY-----"}
    out = run(tmp_path, secrets)
    text = "\n".join(out)
    assert {"openai_style_key", "aws_access_key", "github_token", "slack_token", "private_key_block"} <= {
        r for r in ("openai_style_key", "aws_access_key", "github_token", "slack_token", "private_key_block") if r in text}
    for v in ("a1B2a1B2", "A1B2C3D4E5F6G7H8", "1234567890-abcdef"):
        assert v not in text


def test_real_looking_email_fails_without_printing_it(tmp_path):
    addr = "someone@" + "realcorp.org"
    out = run(tmp_path, {"notes.md": f"contact {addr}\n"})
    assert out == ["notes.md:1: email: address outside the allowed example domains"]
    assert addr not in "\n".join(out)


def test_binary_files_are_skipped(tmp_path):
    assert run(tmp_path, {"img.bin": b"\0\1" + b"someone@" + b"realcorp.org"}) == []


def test_main_exit_codes(tmp_path):
    r = make_repo(tmp_path, {"a.txt": "ok"})
    assert C.main(["--repo", str(r)]) == 0
    (r / "b.txt").write_text("someone@" + "realcorp.org")
    subprocess.run(["git", "add", "-A"], cwd=r, check=True)
    assert C.main(["--repo", str(r)]) == 1


def test_untracked_flag_sees_unstaged_files(tmp_path):
    r = make_repo(tmp_path, {"a.txt": "ok"})
    (r / "n.txt").write_text("someone@" + "realcorp.org")
    assert C.check(r) == [] and C.check(r, untracked=True)
