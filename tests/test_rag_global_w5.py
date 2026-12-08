"""Unit tests for W5.5 global search: level-aware selection, parallel map, and typed numbers."""
from __future__ import annotations

import json
from pathlib import Path
import threading
from types import SimpleNamespace

from scientific_network.rag.answer import (
    display_row,
    findings_count_footer,
    render_findings_items,
    write_answer,
)
from scientific_network.rag.catalog import TOOLS, ToolContext
from scientific_network.rag.conversation import MeteredLLM
from scientific_network.rag.grounding import (
    check_community_number_attribution,
    find_raw_field_labels,
    format_value,
)
from scientific_network.rag.retrieval import map_community_findings, resolve_comparison_sides, select_community_reports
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
            "scope": "Level-1 community L1:15",
            "report": "research:L1:15",
        },
        {
            "value": 115,
            "meaning": "entities in the community",
            "scope": "Level-1 community L1:15",
            "report": "research:L1:15",
        },
    ]

    formatted = format_value(pt15["numbers"], "text")
    assert formatted == "1,750 papers in the community; 115 entities in the community"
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
                "items": [
                    {
                        "id": "L0:4_0",
                        "relevant": True,
                        "claim": "Subcommunity A explores core methods for t4.",
                    },
                    {
                        "id": "L0:4_1",
                        "relevant": False,
                        "claim": "",
                    },
                ]
            }
            return SimpleNamespace(content=json.dumps(parsed), parsed=parsed, prompt_tokens=50, completion_tokens=20, cache_hit=False)

    ctx = ToolContext(toolset=ToolsetStub(), llm=SingleLLM(), reports_path=rep_path)
    res = TOOLS["search_communities"].run(ctx, {"query": "themes in t4"})
    assert res.result_kind == "findings"
    assert res.details["selection_mode"] == "subject_l0"
    assert set(res.details["reports_used"]) == {"research:L0:4_0", "research:L0:4_1"}
    assert [r["community_id"] for r in res.rows] == ["research:L0:4_0"]
    disp = display_row(res.rows[0], [column("title", "Community"), column("scope", "Community scope"), column("claim", "Finding (AI-generated)"), column("numbers", "Typed numbers")])
    assert "304 papers in the community" in disp["Typed numbers"]
    assert find_raw_field_labels(json.dumps(disp)) == []


def test_r17_all_16_l1_survive_l0_caps_at_12_and_code_renders_items(tmp_path: Path):
    reports, communities = _synthetic_reports_and_communities()
    # Add yearly counts and 15 L0 children to L1:0 to test closed-set yearly numbers & 12-cap footer.
    communities["research:L1:0"]["papers_by_year"] = {"2021": 400, "2025": 650}
    extra_children = []
    for k in range(14):
        cid = f"research:L0:0_extra_{k}"
        extra_children.append(cid)
        reports.append({
            "community_id": cid,
            "network": "research",
            "level": 0,
            "size": 10 + k,
            "paper_count": 100 + k,
            "title": f"Extra Child {k}",
            "summary": f"Extra subcommunity {k} research.",
            "key_findings": [{"statement": f"Finding {k}", "paper_ids": [f"paper:aaai:2024:e{k}"]}],
        })
        communities[cid] = {
            "community_id": cid,
            "network": "research",
            "level": 0,
            "parent_id": "research:L1:0",
            "members": [{"id": "topic:t0", "label": "Topic", "name": "t0"}],
            "children": [],
        }
    communities["research:L1:0"]["children"].extend(extra_children)
    rep_path = tmp_path / "community-reports.json"
    comm_path = tmp_path / "research-communities.json"
    rep_path.write_text(json.dumps({"reports": reports}), encoding="utf-8")
    comm_path.write_text(json.dumps({"communities": communities}), encoding="utf-8")

    # Test silent omission recovery in all_l1: return only 1 item per batch, all 16 L1s still survive.
    class SparseMapLLM:
        def complete(self, *, schema=None, **kwargs):
            first_id = schema["properties"]["items"]["items"]["properties"]["id"]["enum"][0]
            parsed = {"items": [{"id": first_id, "relevant": True, "claim": f"Growth and research trends in {first_id}."}]}
            return SimpleNamespace(content=json.dumps(parsed), parsed=parsed, prompt_tokens=40, completion_tokens=15, cache_hit=False)

    mapped_all = map_community_findings(
        "What growing trends span the corpus from 2021 to 2025?",
        llm=SparseMapLLM(),
        reports_path=rep_path,
        communities_path=comm_path,
        max_workers=2,
    )
    assert len(mapped_all["reports_used"]) == 16
    assert len(mapped_all["points"]) == 16
    pt0 = next(p for p in mapped_all["points"] if p["community_id"] == "research:L1:0")
    meanings = [n["meaning"] for n in pt0["numbers"]]
    assert meanings == [
        "papers in the community",
        "papers in year 2021",
        "papers in year 2025",
        "growth between 2021 and 2025",
    ]
    step = {
        "step": 1,
        "tool": "search_communities",
        "status": "ok",
        "result_kind": "findings",
        "total_count": 16,
        "rows": mapped_all["points"],
        "details": {"selection_mode": "all_l1", "total_candidates": 16},
    }
    rendered = render_findings_items(step)
    footer = findings_count_footer(step)
    assert len(rendered) == 16
    assert footer == ["16 of 16 Level-1 communities [step 1]."]
    assert find_raw_field_labels("\n".join([*rendered, *footer])) == []
    assert "1,000 papers in the community" in "\n".join(rendered)

    # Test L0 12-cap with 16 candidates (2 original + 14 extra).
    subj_sel, subj_meta = select_community_reports(
        "Themes in t0",
        all_reports=reports,
        communities=communities,
        subject_ids=("topic:t0",),
    )
    assert len(subj_sel) == 12
    assert subj_meta["total_candidates"] == 16
    l0_footer = findings_count_footer({
        "step": 1,
        "rows": [{"community_id": r["community_id"], "title": r["title"], "claim": "c", "numbers": []} for r in subj_sel],
        "total_count": 16,
        "details": {"selection_mode": "subject_l0", "total_candidates": 16},
    })
    assert l0_footer == ["12 of 16 Level-0 communities shown [step 1]."]


def test_r17_grounding_accepts_community_title_and_rejects_subentity_number_attribution():
    steps = [
        {
            "step": 1,
            "tool": "search_communities",
            "status": "ok",
            "result_kind": "findings",
            "total_count": 1,
            "rows": [
                {
                    "community_id": "research:L1:0",
                    "title": "Multi-Agent Pathfinding and Reasoning",
                    "level": 1,
                    "scope": "Level-1 community L1:0",
                    "claim": "Focuses on multi-agent systems and RL.",
                    "numbers": [
                        {"value": 3090, "meaning": "papers in the community", "scope": "Level-1 community L1:0", "report": "research:L1:0"},
                    ],
                    "sub_entities": ["Reinforcement learning", "Planning and reasoning"],
                    "paper_ids": ["paper:aaai:2025:34477"],
                }
            ],
            "details": {"selection_mode": "all_l1", "total_candidates": 1},
        }
    ]
    accepted = "Multi-Agent Pathfinding and Reasoning spans 3,090 papers in the community [step 1]."
    assert check_community_number_attribution(accepted, steps) == []

    rejected = "Reinforcement learning has 3,090 papers [step 1]."
    errs = check_community_number_attribution(rejected, steps)
    assert errs and "sub-entity" in errs[0]

    class BadThenGoodLLM:
        def __init__(self, replies):
            self._replies = iter(replies)
            self.tokens = 0

        def complete(self, **kwargs):
            txt = next(self._replies)
            return SimpleNamespace(content=txt, parsed=None, prompt_tokens=10, completion_tokens=10, cache_hit=False)

    res = write_answer(
        "What are the main themes?",
        steps,
        BadThenGoodLLM([rejected, rejected]),
        final_numbers={1},
    )
    assert res["source"] == "fallback"
    assert res["attempts"] == 2
    assert "Reinforcement learning has 3,090 papers" not in res["answer"]
    assert "Multi-Agent Pathfinding and Reasoning" in res["answer"]


def test_r17_comparison_resolver_uses_planner_sides_and_flags_unresolved():
    l1_reports = [
        {"community_id": "research:L1:0", "network": "research", "level": 1, "paper_count": 3090, "title": "Community L1:0 - Multi-Agent Pathfinding and Reasoning"},
        {"community_id": "research:L1:1", "network": "research", "level": 1, "paper_count": 2965, "title": "Research community L1:1 focuses on efficient systems and trustworthy ML with stable trends in 2024-2025."},
    ]
    communities = {
        "research:L1:0": {"community_id": "research:L1:0", "level": 1, "children": [], "top_entities": [{"name": "Reinforcement learning"}]},
        "research:L1:1": {"community_id": "research:L1:1", "level": 1, "children": [], "top_entities": [{"name": "Efficient machine learning systems"}]},
    }
    res = resolve_comparison_sides(
        "Multi-Agent Pathfinding and Reasoning",
        compare_with="efficient systems and trustworthy ML",
        l1_reports=l1_reports,
        communities=communities,
    )
    assert res["is_comparison"] is True
    assert [s["report"]["community_id"] for s in res["sides"]] == ["research:L1:0", "research:L1:1"]
    assert all(s["resolved"] for s in res["sides"])

    partial = resolve_comparison_sides(
        "Multi-Agent Pathfinding and Reasoning",
        compare_with="Quantum Biology Hardware",
        l1_reports=l1_reports,
        communities=communities,
    )
    assert partial["is_comparison"] is True
    assert partial["sides"][0]["resolved"] is True
    assert partial["sides"][1]["resolved"] is False
    # Wording alone never makes a comparison: the planner names the second side.
    assert resolve_comparison_sides(
        "Compare Multi-Agent Pathfinding and Reasoning versus Quantum Biology Hardware.",
        l1_reports=l1_reports, communities=communities,
    ) == {"is_comparison": False, "sides": []}


def test_community_number_labels_and_named_scope():
    steps = [{
        "result_kind": "findings",
        "rows": [
            {"community_id": "research:L1:0", "title": "Multi-Agent Pathfinding and Reasoning",
             "numbers": [{"value": 764}, {"value": 10}, {"value": 1}]},
            {"community_id": "research:L1:10",
             "title": "Causal inference and counterfactual reasoning dominate research in 2024-2025",
             "numbers": [{"value": 341}, {"value": 0}]},
        ],
    }]
    check = check_community_number_attribution
    assert not check(
        "Multi-Agent Pathfinding and Reasoning (research:L1:0) saw a rapid expansion with 764 papers in 2025, "
        "while the causal inference and counterfactual reasoning community (L1:10) had 341 papers.", steps,
    )
    assert not check(
        "At Level-1, the 10th report is the causal inference and counterfactual reasoning community, "
        "whereas Multi-Agent Pathfinding and Reasoning had 764 papers.", steps,
    )
    assert not check("In the causal inference and counterfactual reasoning community, it had 341 papers.", steps)
    assert check("Multi-Agent Pathfinding and Reasoning had 341 papers, while L1:10 had 764 papers.", steps)


def test_community_number_rejects_task_count_even_alongside_owner():
    steps = [{
        "result_kind": "findings",
        "rows": [
            {"community_id": "research:L1:5", "title": "Generative modeling research in China (2021-2025)",
             "numbers": [{"value": 1190}], "sub_entities": ["diffusion models"]},
            {"community_id": "research:L1:3", "title": "Rapid growth in computer vision research",
             "numbers": [{"value": 866}]},
        ],
    }]
    check = check_community_number_attribution
    assert not check(
        "Generative modeling research in China is characterized by a surge in diffusion models, "
        "with the main community L1:5 containing 1,190 papers total, "
        "while the computer vision community L1:3 shows a total of 866 papers.", steps,
    )
    assert check("In community L1:5, diffusion models had 1,190 papers.", steps)
    assert check("Community L1:5 has 1,190 papers on diffusion models.", steps)
    assert check("Generative modeling research in China (L1:99) has 1,190 papers.", steps)
