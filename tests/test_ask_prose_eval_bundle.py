from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "apps" / "research-explorer" / "scripts" / "ask_prose_eval_bundle.py"


def _load_bundle_mod():
    spec = importlib.util.spec_from_file_location("ask_prose_eval_bundle", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ask_prose_eval_bundle"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_build_prose_eval_items_includes_totals_fallback_and_disambiguation():
    mod = _load_bundle_mod()
    records = [
        {"run": 1, "id": "conv-A-1", "question": "Skip me", "final": {"mode": "query", "answer": "hi", "steps": []}},
        {
            "run": 1,
            "id": "rank-org-1",
            "question": "Top orgs?",
            "final": {
                "mode": "query",
                "outcome": "answered",
                "answer": "Alpha leads [step 1].",
                "answer_steps": [2],
                "steps": [
                    {"step": 1, "tool": "find", "rows": [{"id": "topic:1"}], "total_count": 1},
                    {
                        "step": 2,
                        "tool": "aggregate",
                        "result_kind": "ranking",
                        "title": "Top orgs",
                        "columns": [{"key": "name", "label": "Organization", "format": "text"}],
                        "rows": [{"id": "organization:1", "name": "Alpha", "paper_count": 5}],
                        "total_count": 10,
                        "population_papers": 42,
                        "caveats": ["partial"],
                    },
                ],
            },
        },
        {
            "run": 1,
            "id": "edge-1",
            "question": "Unanswered empty step",
            "final": {
                "mode": "query",
                "outcome": "empty",
                "answer": "Nothing found.",
                "answer_steps": [],
                "steps": [
                    {"step": 1, "tool": "find", "rows": [{"id": "x"}], "total_count": 1},
                    {"step": 2, "tool": "neighbors", "result_kind": "neighborhood", "rows": [], "total_count": 0, "population_papers": 0},
                ],
            },
        },
        {
            "run": 1,
            "id": "ambig-1",
            "question": "Who is Wei Wang?",
            "final": {
                "mode": "query",
                "outcome": "ambiguous",
                "answer": "Several researchers match.",
                "answer_steps": [],
                "steps": [{"step": 1, "tool": "find", "rows": [{"id": "r1"}, {"id": "r2"}], "total_count": 2}],
                "disambiguation": [{"name": "Wei Wang", "candidates": [{"id": "r1"}, {"id": "r2"}]}],
            },
        },
    ]
    items = mod.build_prose_eval_items(records, run=1)
    assert [it["id"] for it in items] == ["rank-org-1", "edge-1", "ambig-1"]

    rank_step = items[0]["returned_rows"][0]
    assert rank_step["step"] == 2
    assert rank_step["row_count"] == 1
    assert rank_step["total_count"] == 10
    assert rank_step["population_papers"] == 42
    assert rank_step["rows"] == [{"id": "organization:1", "name": "Alpha", "paper_count": 5}]

    edge_step = items[1]["returned_rows"][0]
    assert edge_step["step"] == 2
    assert edge_step["row_count"] == 0
    assert edge_step["total_count"] == 0
    assert edge_step["population_papers"] == 0

    assert items[2]["disambiguation"][0]["name"] == "Wei Wang"
