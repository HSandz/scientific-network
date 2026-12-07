"""Unit tests for apps/research-explorer/scripts/ask_writer_replay.py."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scientific_network.rag.llm import LLMResult

SCRIPTS = Path(__file__).resolve().parents[1] / "apps/research-explorer/scripts"


@pytest.fixture()
def replay_mod(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import ask_writer_replay
    return ask_writer_replay


class _FakeLLM:
    def complete(self, **kwargs):
        if kwargs.get("schema") is not None:
            payload = {
                "lead": "{org} published {n} papers.",
                "refs": {"org": [1, 0, "name"], "n": [1, 0, "paper_count"]},
                "items": [],
                "notes": [],
                "papers": [],
            }
            return LLMResult(json.dumps(payload), payload, 10, 10, "stop", False, 1, "in", "out")
        text = "Alpha University leads with 6 papers [step 1]."
        return LLMResult(text, None, 10, 10, "stop", False, 1, "in", "out")


def test_replay_preserves_input_file_and_steps(replay_mod, tmp_path: Path):
    source = tmp_path / "source.jsonl"
    record = {
        "id": "rank-1",
        "question": "Which orgs?",
        "run": 1,
        "final": {
            "mode": "multi_hop",
            "language": "en",
            "answer": "Old answer",
            "answer_source": "model",
            "answer_steps": [1],
            "steps": [
                {
                    "step": 1,
                    "tool": "aggregate",
                    "result_kind": "ranking",
                    "title": "Papers by organization",
                    "columns": [
                        {"key": "name", "label": "Organization", "format": "text"},
                        {"key": "paper_count", "label": "Papers", "format": "int"},
                    ],
                    "rows": [{"id": "organization:1", "name": "Alpha University", "paper_count": 6}],
                    "row_count": 1,
                    "total_count": 1,
                    "paper_ids": [],
                }
            ],
        },
    }
    source.write_text(json.dumps(record) + "\n", encoding="utf-8")
    before_sha = hashlib.sha256(source.read_bytes()).hexdigest()

    replayed = replay_mod.replay_records([record], llm=_FakeLLM(), run_filter=1)
    after_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    assert before_sha == after_sha
    assert len(replayed) == 1
    out_final = replayed[0]["final"]
    assert out_final["steps"] == record["final"]["steps"]
    assert out_final["answer_steps"] == [1]
    assert "Alpha University" in out_final["answer"]
    assert "writer_prompt_version" in out_final["agent"]
    assert out_final["agent"]["writer_attempts"] == 1
