"""multihop-benchmark-v1: the files are the frozen ones, and the comparison pairs questions. Scores here are invented."""
import hashlib
import json
from pathlib import Path

from scientific_network.evaluation import multihop_benchmark as mb

ROOT = Path(__file__).resolve().parents[1] / mb.BENCHMARK


def test_files_match_the_receipt_and_share_no_question():
    receipt = json.loads((ROOT / "receipt.json").read_text())
    texts = []
    for split, facts in receipt["splits"].items():
        rows = mb.read(ROOT / f"{split}.jsonl")
        assert hashlib.sha256((ROOT / f"{split}.jsonl").read_bytes()).hexdigest() == facts["sha256"]
        assert len(rows) == facts["questions"] and all(r["split"] == split and r["reference_answer"] for r in rows)
        texts += [r["text"] for r in rows]
    assert len(texts) == len(set(texts)) == 83


def test_comparison_pairs_questions_and_leaves_unfinished_ones_out():
    row = lambda q, hops, score: {"question_id": q, "hops": hops, "score": score, "seconds": 1, "tokens": 5}  # noqa: E731
    before = [row("a", "1", 1.0), row("b", "2", 0.0), row("c", "3", 1.0)]
    after = [row("a", "1", 1.0), row("b", "2", 1.0), {"question_id": "c", "hops": "3", "unfinished": "time limit"}]
    table = mb.compare(before, after)
    assert "| All | 2 | 0.500 | 1.000 |" in table and "| Multi-hop | 1 | 0.000 | 1.000 |" in table
    assert "after: 2 finished, 1 unfinished" in table


def test_number_must_be_in_the_text():
    ref = {"answer_type": "number", "reference_answer": 1043}
    assert mb.number_in_text(ref, "There are 1,043 papers.") and not mb.number_in_text(ref, "Many papers.")
    assert mb.number_in_text({"answer_type": "set", "reference_answer": []}, "x") is None
