import json
from pathlib import Path

import pytest


@pytest.fixture
def pool_script(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "apps/research-explorer/scripts"))
    import ask_prose_eval_pool

    return ask_prose_eval_pool


def test_pool_is_deterministic_and_keeps_the_key_separate(pool_script):
    bundle = [{"id": "case-a", "question": "Question", "answer": "Answer", "returned_rows": [],
               "outcome": "answered", "disambiguation": ["private fixture"]}]
    systems = {system: bundle for system in pool_script.SYSTEMS}
    pool, key = pool_script.make_pool(systems, 17)
    assert pool_script.make_pool(systems, 17) == (pool, key)
    assert {row["id"] for row in pool} == key.keys()
    assert all(set(row) == {"id", "question", "answer", "returned_rows"} and len(row["id"]) == 24 for row in pool)
    assert {record["system"] for record in key.values()} == set(systems)
    with pytest.raises(ValueError, match="questions differ"):
        pool_script.make_pool({**systems, "g1": [{**bundle[0], "question": "Different"}]}, 17)


def test_verdict_reader_rejects_missing_extra_and_duplicate_ids(pool_script, tmp_path):
    path = tmp_path / "judgment.json"
    verdict = {"id": "one", "verdict": "partial", "reason": "Scope is incomplete."}
    path.write_text(json.dumps({"verdicts": [verdict]}))
    assert pool_script.read_verdicts([path], {"one": {}})["one"]["verdict"] == "partial"
    with pytest.raises(ValueError, match="missing"):
        pool_script.read_verdicts([path], {"one": {}, "two": {}})
    with pytest.raises(ValueError, match="invalid or duplicate"):
        pool_script.read_verdicts([path, path], {"one": {}})
    with pytest.raises(ValueError, match="invalid or duplicate"):
        pool_script.read_verdicts([path], {"two": {}})


def test_unblind_requires_both_evaluators_and_keeps_agreed_changes(pool_script):
    complete = "correct_and_complete"
    key = {f"{system}-{i}": {"system": system, "case": str(i)}
           for system in pool_script.SYSTEMS for i in range(3)}
    a = {opaque: {"verdict": complete, "reason": "Grounded."} for opaque in key}
    b = dict(a)
    for i in (0, 1):
        b[f"h1-retry-{i}"] = {"verdict": "partial", "reason": "Omitted a requested comparison."}
    a["h1-retry-0"] = b["h1-retry-0"]
    report = pool_script.unblind(key, a, b)
    assert report["decision"]["a"] == {"minimum": 2, "score": 2, "accepted": True}
    assert not report["accepted"]
    assert report["systems"]["h1-retry"]["agreed"] == 2
    assert report["systems"]["h1-retry"]["kappa"] == pytest.approx(0.4)
    assert report["changes"]["0"]["agreement"] == "loss"
    assert report["changes"]["1"]["agreement"] is None


def test_h2_pool_reports_both_comparisons(pool_script):
    systems = ("r9", "h1-retry", "h2")
    key = {name: {"system": name, "case": "case"} for name in systems}
    verdicts = {name: {"verdict": "correct_and_complete", "reason": "Grounded."} for name in systems}
    verdicts["h1-retry"] = {"verdict": "partial", "reason": "Incomplete."}
    report = pool_script.unblind(key, verdicts, verdicts)
    assert report["decision"]["a"]["score"] == 1
    assert report["changes"] == {}
    assert report["h1_changes"]["case"]["agreement"] == "loss"


def test_text_pool_pairs_selected_text_turns_and_requires_no_loss(pool_script):
    baseline = [{"id": cid, "run": 1, "question": cid, "final": {}}
                for cid in ("text-1", "conv-example-2", "other")]
    candidate = [{**row, "final": {"answer_steps": [1], "steps": [{"step": 1, "tool": "search_text"}]}}
                 if row["id"] == "conv-example-2" else row for row in baseline]
    bundles = pool_script.make_text_bundles(baseline, candidate)
    assert all([x["id"] for x in group] == ["text-1", "conv-example-2"] for group in bundles.values())
    _, key = pool_script.make_pool(bundles, 1401)
    complete = "correct_and_complete"
    a = {opaque: {"verdict": complete, "reason": "Grounded."} for opaque in key}
    b = dict(a)
    chosen = next(opaque for opaque, info in key.items() if info["system"] == "rag-v2")
    b[chosen] = {"verdict": "partial", "reason": "Incomplete."}
    report = pool_script.unblind(key, a, b)
    assert report["decision"]["a"]["minimum"] == 2
    assert not report["accepted"]
