"""Unit tests for ask_global_eval coverage, stage timings, and v1/v2 scoring."""
from __future__ import annotations

from pathlib import Path
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "apps" / "research-explorer" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from ask_global_eval import summarize_records  # noqa: E402


def _reports():
    return [
        {
            "community_id": "research:L1:0",
            "network": "research",
            "level": 1,
            "title": "Community L1:0 - Multi-Agent Pathfinding and Reasoning",
        },
        {
            "community_id": "research:L1:1",
            "network": "research",
            "level": 1,
            "title": "Research community L1:1 focuses on efficient systems and trustworthy ML with stable trends in 2024-2025.",
        },
        {
            "community_id": "research:L1:4",
            "network": "research",
            "level": 1,
            "title": "Community research:L1:4: Multimodal learning and video captioning",
        },
    ]


def test_findings_and_answer_coverage_count_distinct_communities_by_id_or_title():
    reports = _reports()
    records = [
        {
            "id": "gdev-corpus-1",
            "elapsed": 12.0,
            "terminal": "final",
            "final": {
                "answer_source": "model",
                "answer": (
                    "Synthesis of themes.\n"
                    "- Multi-Agent Pathfinding and Reasoning (Level-1 community L1:0) — MAPF expanded [step 1].\n"
                    "- Efficient systems and trustworthy ML — compression leads [step 1].\n"
                    "Multimodal learning is not enough unless the full community title appears."
                ),
                "agent": {
                    "stage_timings_s": {
                        "planner_s": 1.2,
                        "map_batches_s": 8.0,
                        "reduce_s": 0.0,
                        "writer_s": 2.4,
                        "other_tools_s": 0.0,
                        "total_s": 12.0,
                    }
                },
                "steps": [
                    {
                        "tool": "search_communities",
                        "ids": ["research:L1:0", "research:L1:1", "research:L1:4"],
                        "details": {"reports_used": ["research:L1:0", "research:L1:1", "research:L1:4"]},
                        "rows": [
                            {"community_id": "research:L1:0", "claim": "c0"},
                            {"community_id": "research:L1:1", "claim": "c1"},
                        ],
                    }
                ],
            },
        }
    ]
    out = summarize_records(records, reports)
    case = out["cases"][0]
    # Mapped: 3 communities; findings handed to writer: 2; named in answer: L1:0 and L1:1 = 2 (L1:4 was omitted)
    assert case["reports_used_count"] == 3
    assert case["findings_community_count"] == 2
    assert case["answer_community_count"] == 2
    assert case["findings_coverage"] == round(2 / 3, 4)
    assert case["answer_coverage"] == round(2 / 3, 4)
    assert out["findings_coverage_whole_corpus_mean"] == round(2 / 3, 4)
    assert out["answer_coverage_whole_corpus_mean"] == round(2 / 3, 4)
    assert out["fallback_count"] == 0
    assert out["stage_timings_s"]["map_batches_s"]["median"] == 8.0
