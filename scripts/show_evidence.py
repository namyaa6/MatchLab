"""Print the evidence behind chosen requirements for a candidate (read-only, no labels)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import fixtures  # noqa: E402
from app.services.match import EvidenceIndex, build_evidence, match_skill  # noqa: E402
from app.services.normalize import load_vocab  # noqa: E402

cid = sys.argv[1]
skills = sys.argv[2:]
c = next(x for x in fixtures.load_candidates() if x.id == cid)
idx = EvidenceIndex(build_evidence(c))
v = load_vocab()
for s in skills:
    m = match_skill(s, idx, set(c.confirmed_missing_skills), "required", v)
    print(f"\n== {s}: {m.state.value}" + (f" via {m.matched_via}" if m.matched_via else ""))
    print("  ", m.explanation)
    for e in idx.by_tag.get(s, []):
        print(f"   - [{e.section}{'/' + e.parent_id if e.parent_id else ''}] {e.text[:150]}")
