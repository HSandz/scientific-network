"""Unit tests for W5.5 global search: level-aware selection, parallel map, and typed numbers."""
from __future__ import annotations

import json
from pathlib import Path
import threading
from types import SimpleNamespace

from scientific_network.rag.answer import display_row
from scientific_network.rag.catalog import TOOLS, ToolContext
from scientific_network.rag.conversation import MeteredLLM
from scientific_network.rag.grounding import find_raw_field_labels, format_value
from scientific_network.rag.retrieval import map_community_findings, select_community_reports
from scientific_network.rag.tools import column


def _synthetic_reports_and_communities():
    reports = []
    communities = {}
    for idx in range(16):
        l1_id = f"research:L1:{idx}"
        l0_a = f"research:L0:{idx}_0"
        l0_b = f"research:L0:{idx}_1"
        sub = f"topic:t{idx}"
        reports.append({
            "community_id": l1_id,
            "network": "research",
            "level": 1,
            "size": 100 + idx,
            "paper_count": 1000 + idx * 50,
            "title": f"L1 Community {idx}",
            "summary": f"Summary of community {idx} with {1000 + idx * 50} papers.",
            "key_findings": [
                {"statement": f"Top finding in L1 {idx} ({1000 + idx * 50} papers).", "paper_ids": [f"paper:aaai:2024:{idx}"]}
            ],
            "centrality_rating": 10 - (idx % 5),
        })
        reports.append({
            "community_id": l0_a,
            "network": "research",
            "level": 0,
            "size": 25 + idx,
            "paper_count": 300 + idx,
            "title": f"L0 Child A {idx}",
            "summary": f"L0 subcommunity A for {sub}.",
            "key_findings": [
                {"statement": f"L0 A finding ({300 + idx} papers).", "paper_ids": [f"paper:aaai:2024:{idx}a"]}
            ],
            "centrality_rating": 8,
        })
        reports.append({
            "community_id": l0_b,
            "network": "research",
            "level": 0,
            "size": 20 + idx,
            "paper_count": 200 + idx,
            "title": f"L0 Child B {idx}",
            "summary": "Sibling L0 subcommunity B.",
            "key_findings": [
                {"statement": f"L0 B finding ({200 + idx} papers).", "paper_ids": [f"paper:aaai:2024:{idx}b"]}
            ],
            "centrality_rating": 6,
        })
        communities[l1_id] = {
            "community_id": l1_id,
            "network": "research",
            "level": 1,
            "members": [{"id": sub, "label": "Topic", "name": sub}, {"id": f"method:m{idx}", "label": "Method"}],
            "children": [l0_a, l0_b],
        }
        communities[l0_a] = {
            "community_id": l0_a,
            "network": "research",
            "level": 0,
            "parent_id": l1_id,
            "members": [{"id": sub, "label": "Topic", "name": sub}],
            "children": [],
        }
        communities[l0_b] = {
            "community_id": l0_b,
            "network": "research",
            "level": 0,
            "parent_id": l1_id,
            "members": [{"id": f"method:m{idx}", "label": "Method"}],
            "children": [],
        }
    return reports, communities


def test_select_community_reports_uses_all_16_l1_for_corpus_and_l0_for_subject():
    reports, communities = _synthetic_reports_and_communities()

    whole, whole_meta = select_community_reports(
        "What are the main themes?",
        all_reports=reports,
        communities=communities,
        subject_ids=(),
    )
    assert len(whole) == 16
    assert all(r["level"] == 1 for r in whole)
    assert whole_meta["selection_mode"] == "all_l1"
    assert whole_meta["l1_coverage"] == 1.0

    subj, subj_meta = select_community_reports(
        "What are the main themes in t3?",
        all_reports=reports,
        communities=communities,
        subject_ids=("topic:t3",),
    )
    assert [r["community_id"] for r in subj] == ["research:L0:3_0", "research:L0:3_1"]
    assert subj_meta["selection_mode"] == "subject_l0"
    assert subj_meta["matched_l1_ids"] == ["research:L1:3"]


def test_parallel_map_runs_concurrently_meters_threadsafely_and_validates_typed_numbers(tmp_path: Path):
    reports, communities = _synthetic_reports_and_communities()
    rep_path = tmp_path / "community-reports.json"
    comm_path = tmp_path / "research-communities.json"
    rep_path.write_text(json.dumps({"reports": reports}), encoding="utf-8")
    comm_path.write_text(json.dumps({"communities": communities}), encoding="utf-8")

    barrier = threading.Barrier(2, timeout=2.0)

    class ConcurrentStubLLM:
        def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
            barrier.wait()
            marker = "research:L1:15" if "research:L1:15" in user else "research:L1:0"
            if marker == "research:L1:15":
                parsed = {
                    "points": [
                        {
                            "claim": "L1 Community 15 spans 1750 papers in recent tracks.",
                            "community_id": "research:L1:15",
                            "importance": 9,
                            "numbers": [
                                {"value": 1750, "meaning": "topic count", "scope": "wrong scope", "report": "other"},
                                {"value": 999999, "meaning": "hallucinated", "scope": "x", "report": "y"},
                            ],
                            "paper_ids": ["paper:aaai:2024:15", "paper:aaai:2024:bad"],
                        }
                    ]
                }
            else:
                parsed = {
                    "points": [
                        {
                            "claim": "L1 Community 0 covers 1000 papers.",
                            "community_id": "research:L1:0",
                            "importance": 7,
                            "numbers": [
                                {"value": 1000, "meaning": "topic count", "scope": "x", "report": "y"},
                            ],
                            "paper_ids": ["paper:aaai:2024:0"],
                        }
                    ]
                }
            return SimpleNamespace(
                content=json.dumps(parsed),
                parsed=parsed,
                prompt_tokens=100,
                completion_tokens=40,
                finish_reason="stop",
                cache_hit=False,
                attempts=1,
            )

    metered = MeteredLLM(ConcurrentStubLLM())
    out = map_community_findings(
        "What are the main themes?",
        llm=metered,
        reports_path=rep_path,
        communities_path=comm_path,
        max_workers=2,
    )
    assert out["selection_mode"] == "all_l1"
    assert out["l1_coverage"] == 1.0
    assert out["parallel"] is True
    assert out["map_stats"]["batches"] == 2
    assert out["map_stats"]["succeeded"] == 2
    assert metered.tokens == 280

    pt15 = next(p for p in out["points"] if p["community_id"] == "research:L1:15")
    assert pt15["paper_ids"] == ["paper:aaai:2024:15"]
    assert pt15["numbers"] == [
        {
            "value": 1750,
            "meaning": "papers in the community",
            "scope": "research:L1:15: L1 Community 15",
            "report": "research:L1:15",
        }
    ]

    formatted = format_value(pt15["numbers"], "text")
    assert formatted == "1750 (papers in the community, research:L1:15: L1 Community 15)"
    assert find_raw_field_labels(formatted) == []


def test_search_communities_tool_uses_linked_subjects_and_produces_label_free_rows(tmp_path: Path):
    reports, communities = _synthetic_reports_and_communities()
    rep_path = tmp_path / "community-reports.json"
    comm_path = tmp_path / "research-communities.json"
    rep_path.write_text(json.dumps({"reports": reports}), encoding="utf-8")
    comm_path.write_text(json.dumps({"communities": communities}), encoding="utf-8")

    class BackendStub:
        def get_nodes_by_ids(self, ids):
            return []

        def paper_rows(self, ids, limit=12):
            return []

        def papers_linked_subjects(self, ids):
            return []

        def citations_between_papers(self, ids):
            return []

    class ToolsetStub:
        backend = BackendStub()

        def find_mentions(self, text):
            return [{"text": "t4", "candidates": [{"id": "topic:t4", "name": "t4", "label": "Topic", "paper_count": 500}], "ambiguous": False}]

    class SingleLLM:
        def complete(self, **kwargs):
            parsed = {
                "points": [
                    {
                        "claim": "Subcommunity A covers 304 papers on t4.",
                        "community_id": "research:L0:4_0",
                        "importance": 8,
                        "numbers": [{"value": 304, "meaning": "papers", "scope": "L0", "report": "research:L0:4_0"}],
                        "paper_ids": ["paper:aaai:2024:4a"],
                    }
                ]
            }
            return SimpleNamespace(content=json.dumps(parsed), parsed=parsed, prompt_tokens=50, completion_tokens=20, cache_hit=False)

    ctx = ToolContext(toolset=ToolsetStub(), llm=SingleLLM(), reports_path=rep_path)
    res = TOOLS["search_communities"].run(ctx, {"query": "themes in t4"})
    assert res.result_kind == "findings"
    assert res.details["selection_mode"] == "subject_l0"
    assert set(res.details["reports_used"]) == {"research:L0:4_0", "research:L0:4_1"}
    disp = display_row(res.rows[0], [column("scope", "Community scope"), column("claim", "Finding (AI-generated)"), column("numbers", "Typed numbers")])
    assert "304 (papers in the community, research:L0:4_0: L0 Child A 4)" in disp["Typed numbers"]
    assert find_raw_field_labels(json.dumps(disp)) == []
