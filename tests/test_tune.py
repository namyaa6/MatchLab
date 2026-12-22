"""tune.py tests: synthetic rows only; the real label CSVs are never read."""
import json
import math

import pytest

from app import fixtures, tune

DEV = [q["id"] for q in fixtures.load_queries() if q["split"] == "dev"]
HELD = [q["id"] for q in fixtures.load_queries() if q["split"] != "dev"]
JOB_IDS = ["j01", "j04", "j20", "j41", "j51"]


def rows_for(ids, rel="1", elig="eligible"):
    return [{"query_id": q, "job_id": j, "relevance": rel, "expected_eligibility": elig, "notes": ""}
            for q in ids for j in JOB_IDS]


def test_ndcg_perfect_and_worst():
    assert tune.ndcg_at_k([3, 2, 1, 0, 0]) == pytest.approx(1.0)
    assert tune.ndcg_at_k([0, 0, 0, 0, 0]) == 0.0
    assert 0 < tune.ndcg_at_k([0, 1, 2, 3, 0]) < 1
    assert math.isclose(tune.ndcg_at_k([1, 0, 0, 0, 0]), 1.0)


def test_refuses_on_blank_dev_rows(tmp_path):
    rows = rows_for(DEV)
    rows[0]["relevance"] = ""
    with pytest.raises(SystemExit, match="blank"):
        tune.tune("dev", out=tmp_path / "w.json", rows=rows)
    assert not (tmp_path / "w.json").exists()


def test_refuses_non_dev_split(tmp_path):
    with pytest.raises(SystemExit):
        tune.tune("held_out", out=tmp_path / "w.json", rows=[])


def test_blank_held_out_rows_are_ignored(tmp_path):
    rows = rows_for(DEV) + rows_for(HELD, rel="", elig="")
    assert tune.blank_rows(rows, set(DEV)) == []
    rec = tune.tune("dev", out=tmp_path / "w.json", rows=rows)
    assert rec["split"] == "dev"


def test_output_structure_and_default_kept_when_nothing_valid(tmp_path):
    out = tmp_path / "w.json"
    rec = tune.tune("dev", out=out, rows=rows_for(DEV, rel="0"))
    on_disk = json.loads(out.read_text(encoding="utf-8"))
    assert on_disk == rec
    assert set(rec) >= {"fit_weight", "default", "grid", "ranking_valid_dev_queries", "embedder", "note", "split"}
    assert set(rec["grid"]) == {str(w) for w in tune.GRID}
    assert rec["fit_weight"] in tune.GRID
    assert rec["embedder"]["is_real"] is False      # tests run on the fallback embedder
