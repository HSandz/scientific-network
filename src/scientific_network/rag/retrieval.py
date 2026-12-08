"""GraphRAG retrieval modes: local search (entity-centric) and global search (map-reduce over reports) (spec §6.2)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
from typing import Any, Callable

import numpy as np

from scientific_network.rag.grounding import is_number_supported, numbers_in
from scientific_network.rag.llm import LLMClient, LLMError
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore
from scientific_network.rag.tools import RAGToolset

GLOBAL_MAP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["points"],
    "properties": {
        "points": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "required": ["claim", "importance", "paper_ids"],
                "properties": {
                    "claim": {"type": "string", "maxLength": 240},
                    "importance": {"type": "integer", "minimum": 1, "maximum": 10},
                    "paper_ids": {"type": "array", "maxItems": 3, "items": {"type": "string"}},
                },
            },
        },
    },
}

GLOBAL_MAP_V4_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["points"],
    "properties": {
        "points": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "required": ["claim", "community_id", "importance", "numbers", "paper_ids"],
                "properties": {
                    "claim": {"type": "string", "maxLength": 200},
                    "community_id": {"type": "string"},
                    "importance": {"type": "integer", "minimum": 1, "maximum": 10},
                    "numbers": {
                        "type": "array",
                        "maxItems": 2,
                        "items": {
                            "type": "object",
                            "required": ["value", "meaning"],
                            "properties": {
                                "value": {"type": "number"},
                                "meaning": {"type": "string", "maxLength": 45},
                            },
                        },
                    },
                    "paper_ids": {"type": "array", "maxItems": 2, "items": {"type": "string"}},
                },
            },
        },
    },
}


def _pack_within_budget(sections: list[tuple[str, str]], char_budget: int) -> tuple[str, list[str]]:
    packed: list[str] = []
    included_labels: list[str] = []
    used = 0
    for label, text in sections:
        block = f"## {label}\n{text.strip()}\n"
        if used + len(block) > char_budget:
            remaining = char_budget - used
            if remaining > 200:
                packed.append(block[:remaining])
                included_labels.append(label)
            break
        packed.append(block)
        included_labels.append(label)
        used += len(block)
    return "\n".join(packed), included_labels


def local_search(
    query: str,
    *,
    toolset: RAGToolset,
    vector_store: SQLiteVectorStore,
    embed_fn: Callable[[str], np.ndarray],
    char_budget: int = 14000,
    top_reports: int = 4,
    top_entities: int = 6,
    top_chunks: int = 10,
) -> dict[str, Any]:
    """Entity-centric local search: link entities -> k-hop neighborhoods -> related reports + chunks -> budget pack."""
    q_vec = embed_fn(query)
    matched_entities = vector_store.search("entity_description", q_vec, top_k=top_entities)
    matched_reports = vector_store.search("community_report", q_vec, top_k=top_reports)
    matched_chunks = vector_store.search("abstract_chunk", q_vec, top_k=top_chunks)

    # Also run deterministic name/surface entity find over query noun phrases / tokens
    linked_ids: list[str] = []
    for e in matched_entities[:3]:
        linked_ids.append(e["id"])

    # Pull 1-hop neighborhoods for top linked entities
    neighbor_lines: list[str] = []
    subgraph_nodes: dict[str, dict[str, Any]] = {}
    subgraph_edges: list[dict[str, Any]] = []
    paper_ids: list[str] = []

    for eid in linked_ids[:2]:
        nb = toolset.neighbors(eid, limit=15)
        for n in nb.subgraph_nodes:
            subgraph_nodes[n["id"]] = n
        subgraph_edges.extend(nb.subgraph_edges[:15])
        paper_ids.extend(nb.paper_ids)
        for r in nb.rows[:10]:
            support = f", support={r['support_count']}" if r.get("support_count") is not None else ""
            neighbor_lines.append(f"- {eid} --[{r['relation']}]--> {r['name']} ({r['id']}{support})")

    report_lines = []
    for rep in matched_reports:
        pids = rep.get("metadata", {}).get("paper_ids", [])
        paper_ids.extend(pids)
        report_lines.append(f"- [{rep['id']}] {rep['text']} (papers: {', '.join(pids[:5])})")

    entity_lines = [f"- [{e['id']}] {e['text']}" for e in matched_entities]
    chunk_lines = []
    for c in matched_chunks:
        pid = c.get("metadata", {}).get("paper_id")
        if pid:
            paper_ids.append(pid)
        chunk_lines.append(f"- [{pid}] {c['text']}")

    context, sections_used = _pack_within_budget([
        ("Entity descriptions", "\n".join(entity_lines)),
        ("1-hop graph neighbors", "\n".join(neighbor_lines) or "None"),
        ("Related community reports", "\n".join(report_lines) or "None"),
        ("Abstract sentence chunks", "\n".join(chunk_lines) or "None"),
    ], char_budget)

    return {
        "mode": "local",
        "linked_entity_ids": linked_ids,
        "context": context,
        "sections_used": sections_used,
        "paper_ids": list(dict.fromkeys(paper_ids))[:60],
        "subgraph_nodes": list(subgraph_nodes.values()),
        "subgraph_edges": subgraph_edges,
        "matched_reports": [r["id"] for r in matched_reports],
        # The same hits as records, for callers that show them as rows.
        "entities": matched_entities,
        "reports": matched_reports,
        "chunks": matched_chunks,
    }


def _load_research_communities(communities_path: Path | None, reports_path: Path) -> dict[str, Any]:
    path = communities_path or reports_path.with_name("research-communities.json")
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("communities", {}) or {}


def _is_l1_research(report: dict[str, Any]) -> bool:
    return report.get("network") == "research" and int(report.get("level", -1)) == 1


def _member_ids(comm: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for item in comm.get("members") or []:
        if isinstance(item, dict):
            if item.get("id"):
                out.add(str(item["id"]))
        elif item:
            out.add(str(item))
    return out


def select_community_reports(
    query: str,
    *,
    all_reports: list[dict[str, Any]],
    communities: dict[str, Any],
    subject_ids: tuple[str, ...] | list[str] = (),
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    max_reports: int = 16,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Select reports by community hierarchy: all L1 for whole-corpus, L0 children of matched L1 for subjects."""
    l1_reports = sorted(
        [r for r in all_reports if _is_l1_research(r)],
        key=lambda r: (-int(r.get("paper_count") or 0), str(r.get("community_id"))),
    )
    all_l1_ids = {str(r["community_id"]) for r in l1_reports}
    rep_by_id = {str(r["community_id"]): r for r in all_reports}

    subjects = {str(sid) for sid in subject_ids if sid}
    if subjects and communities:
        l1_comms = [c for c in communities.values() if c.get("network") == "research" and int(c.get("level", -1)) == 1]
        matched_l1_ids: list[str] = []
        matched_l0_ids: list[str] = []
        direct_l0_ids: set[str] = set()
        for comm in l1_comms:
            cid = str(comm.get("community_id") or "")
            l1_members = _member_ids(comm)
            children = [str(ch) for ch in (comm.get("children") or [])]
            l0_hit = False
            for ch in children:
                ch_members = _member_ids(communities.get(ch) or {})
                if ch_members & subjects:
                    direct_l0_ids.add(ch)
                    l0_hit = True
            if (l1_members & subjects) or l0_hit:
                matched_l1_ids.append(cid)
                for ch in children:
                    if ch in rep_by_id:
                        matched_l0_ids.append(ch)

        if matched_l0_ids:
            vec_rank: dict[str, int] = {}
            if vector_store is not None and embed_fn is not None:
                q_vec = embed_fn(query)
                hits = vector_store.search("community_report", q_vec, top_k=min(len(rep_by_id), 64))
                vec_rank = {str(h["id"]): idx for idx, h in enumerate(hits)}
            unique_l0 = list(dict.fromkeys(matched_l0_ids))
            unique_l0.sort(
                key=lambda cid: (
                    0 if cid in direct_l0_ids else 1,
                    vec_rank.get(cid, 10_000),
                    -int(rep_by_id[cid].get("paper_count") or 0),
                    cid,
                )
            )
            selected_l0 = [rep_by_id[cid] for cid in unique_l0[:max_reports]]
            return selected_l0, {
                "selection_mode": "subject_l0",
                "matched_l1_ids": matched_l1_ids,
                "l1_total": len(all_l1_ids),
                "l1_coverage": None,
            }

        matched_l1_reports = [rep_by_id[cid] for cid in matched_l1_ids if cid in rep_by_id]
        if matched_l1_reports:
            matched_l1_reports.sort(key=lambda r: (-int(r.get("paper_count") or 0), str(r.get("community_id"))))
            chosen = matched_l1_reports[:max_reports]
            l1_hits = len({str(r["community_id"]) for r in chosen} & all_l1_ids)
            return chosen, {
                "selection_mode": "subject_l1",
                "matched_l1_ids": matched_l1_ids,
                "l1_total": len(all_l1_ids),
                "l1_coverage": round(l1_hits / len(all_l1_ids), 4) if all_l1_ids else None,
            }

    if l1_reports:
        chosen = l1_reports[:max_reports]
        l1_hits = len({str(r["community_id"]) for r in chosen} & all_l1_ids)
        return chosen, {
            "selection_mode": "fallback_l1" if subjects else "all_l1",
            "matched_l1_ids": [],
            "l1_total": len(all_l1_ids),
            "l1_coverage": round(l1_hits / len(all_l1_ids), 4) if all_l1_ids else None,
        }

    # Unit-test fixtures with synthetic non-research reports still select cleanly.
    selected: list[dict[str, Any]]
    if vector_store is not None and embed_fn is not None:
        q_vec = embed_fn(query)
        hits = vector_store.search("community_report", q_vec, top_k=max_reports)
        selected = [rep_by_id[str(h["id"])] for h in hits if str(h["id"]) in rep_by_id]
    else:
        selected = sorted(
            all_reports,
            key=lambda r: (-int(r.get("level", 0)), -int(r.get("centrality_rating", 0)), -int(r.get("paper_count", 0))),
        )[:max_reports]
    return selected, {"selection_mode": "synthetic_fallback", "matched_l1_ids": [], "l1_total": 0, "l1_coverage": None}


def _resolve_batch_report(pt: dict[str, Any], batch: list[dict[str, Any]]) -> dict[str, Any] | None:
    by_id = {str(r["community_id"]): r for r in batch}
    cid = str(pt.get("community_id") or "").strip()
    if cid in by_id:
        return by_id[cid]
    for num in pt.get("numbers") or []:
        if isinstance(num, dict):
            rep_id = str(num.get("report") or "").strip()
            if rep_id in by_id:
                return by_id[rep_id]
    pt_pids = {str(p) for p in (pt.get("paper_ids") or []) if p}
    if pt_pids:
        best: tuple[int, dict[str, Any]] | None = None
        for r in batch:
            r_pids = {str(p) for kf in r.get("key_findings", [])[:4] for p in kf.get("paper_ids", [])}
            overlap = len(pt_pids & r_pids)
            if overlap and (best is None or overlap > best[0]):
                best = (overlap, r)
        if best is not None:
            return best[1]
    return batch[0] if len(batch) == 1 else None


def _validate_typed_numbers(pt: dict[str, Any], rep: dict[str, Any], rep_scope: str) -> list[dict[str, Any]]:
    cid = str(rep["community_id"])
    rep_blob = json.dumps(
        {k: rep.get(k) for k in ("paper_count", "size", "summary", "key_findings", "title", "centrality_rating")},
        ensure_ascii=False,
    )
    allowed_nums = numbers_in(rep_blob)
    if isinstance(rep.get("paper_count"), (int, float)):
        allowed_nums.add(float(rep["paper_count"]))
    if isinstance(rep.get("size"), (int, float)):
        allowed_nums.add(float(rep["size"]))

    paper_cnt = rep.get("paper_count")
    size_val = rep.get("size")
    cleaned: list[dict[str, Any]] = []
    seen_pairs: set[tuple[float, str]] = set()

    def _normalize_meaning(val: float, raw_meaning: str) -> str:
        if isinstance(paper_cnt, (int, float)) and abs(val - float(paper_cnt)) < 1e-9:
            return "papers in the community"
        if (
            isinstance(size_val, (int, float))
            and abs(val - float(size_val)) < 1e-9
            and (paper_cnt is None or abs(float(size_val) - float(paper_cnt)) > 1e-9)
        ):
            return "entities in the community"
        text = " ".join(str(raw_meaning or "").split())[:80]
        return text or "count in community report"

    for num in pt.get("numbers") or []:
        if not isinstance(num, dict):
            continue
        raw_val = num.get("value")
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
            continue
        fval = float(raw_val)
        if not is_number_supported(str(raw_val), allowed_nums):
            continue
        meaning = _normalize_meaning(fval, str(num.get("meaning") or ""))
        key = (fval, meaning)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        out_val: int | float = int(fval) if fval.is_integer() else raw_val
        cleaned.append({"value": out_val, "meaning": meaning, "scope": rep_scope, "report": cid})

    claim_nums = numbers_in(str(pt.get("claim") or ""))
    if isinstance(paper_cnt, (int, float)) and any(abs(float(paper_cnt) - v) < 1e-9 for v in claim_nums):
        key = (float(paper_cnt), "papers in the community")
        if key not in seen_pairs:
            cleaned.insert(
                0,
                {
                    "value": int(paper_cnt) if float(paper_cnt).is_integer() else paper_cnt,
                    "meaning": "papers in the community",
                    "scope": rep_scope,
                    "report": cid,
                },
            )
    return cleaned[:4]


def map_community_findings(
    query: str,
    *,
    llm: LLMClient,
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json"),
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    top_reports: int = 16,
    batch_size: int | None = None,
    prompt_version: str = "rag-global-v4",
    map_max_tokens: int = 1024,
    subject_ids: tuple[str, ...] | list[str] = (),
    communities_path: Path | None = None,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """Map pass over community reports: all 16 L1 (whole-corpus) or L0 children of matched L1 (subject), run in parallel."""
    all_reports = json.loads(reports_path.read_text(encoding="utf-8")).get("reports", []) if reports_path.exists() else []
    if not all_reports:
        return {
            "points": [],
            "reports_used": [],
            "selection_mode": "empty",
            "l1_coverage": None,
            "workers": 1,
            "parallel": False,
            "map_stats": {"batches": 0, "succeeded": 0, "failed": 0, "truncated": 0},
        }

    communities = _load_research_communities(communities_path, reports_path)
    selected, sel_meta = select_community_reports(
        query,
        all_reports=all_reports,
        communities=communities,
        subject_ids=subject_ids,
        vector_store=vector_store,
        embed_fn=embed_fn,
        max_reports=top_reports,
    )
    if not selected:
        return {
            "points": [],
            "reports_used": [],
            "selection_mode": sel_meta["selection_mode"],
            "l1_coverage": sel_meta["l1_coverage"],
            "workers": 1,
            "parallel": False,
            "map_stats": {"batches": 0, "succeeded": 0, "failed": 0, "truncated": 0},
        }

    eff_workers = max(1, min(4, int(max_workers or 1)))
    if batch_size is None:
        # Target one parallel wave on 2 slots for up to 16 reports (batch_size <= 8), keeping <= 8 reports per prompt.
        eff_batch = min(8, max(4, math.ceil(len(selected) / eff_workers)))
    else:
        eff_batch = max(1, int(batch_size))

    batches = [selected[i : i + eff_batch] for i in range(0, len(selected), eff_batch)]
    eff_workers = min(eff_workers, len(batches))

    map_system = (
        "Extract at most 4 concise single-sentence claims from these community reports relevant to the question. "
        "Set community_id to the exact report community_id and record up to 2 numbers per claim with exact meaning "
        '(use "papers in the community" for a report paper_count). Use ONLY numbers and up to 2 paper_ids from that '
        "report; keep each claim under 190 characters."
    )

    def _run_batch(batch_idx: int, batch: list[dict[str, Any]]) -> dict[str, Any]:
        rep_pids_map: dict[str, set[str]] = {}
        allowed_pids: set[str] = set()
        for rep in batch:
            rpids = {str(p) for kf in rep.get("key_findings", [])[:4] for p in kf.get("paper_ids", [])}
            rep_pids_map[str(rep["community_id"])] = rpids
            allowed_pids.update(rpids)

        user_msg = (
            f"Question: {query}\n\n"
            "Community reports:\n"
            + json.dumps(
                [
                    {
                        "community_id": r["community_id"],
                        "title": r.get("title") or r["community_id"],
                        "paper_count": r.get("paper_count"),
                        "size": r.get("size"),
                        "summary": r.get("summary"),
                        "key_findings": [
                            {
                                "claim": kf.get("claim") or kf.get("statement") or "",
                                "paper_ids": (kf.get("paper_ids") or [])[:2],
                            }
                            for kf in r.get("key_findings", [])[:2]
                            if isinstance(kf, dict)
                        ],
                    }
                    for r in batch
                ],
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        points: list[dict[str, Any]] = []
        truncated = 0
        succeeded = 0
        failed = 0
        try:
            res = llm.complete(
                prompt_version=f"{prompt_version}-map",
                system=map_system,
                user=user_msg,
                schema=GLOBAL_MAP_V4_SCHEMA,
                schema_name="global_map_v4",
                max_tokens=map_max_tokens,
            )
            if isinstance(res.parsed, dict):
                succeeded = 1
                for pt_idx, pt in enumerate(res.parsed.get("points", [])):
                    rep = _resolve_batch_report(pt, batch)
                    if rep is None:
                        continue
                    cid = str(rep["community_id"])
                    rep_scope = f"{cid}: {rep.get('title') or cid}"[:120]
                    rpids = rep_pids_map.get(cid) or allowed_pids
                    clean_pids = [p for p in pt.get("paper_ids", []) if p in rpids] or [
                        p for p in pt.get("paper_ids", []) if p in allowed_pids
                    ]
                    typed_nums = _validate_typed_numbers(pt, rep, rep_scope)
                    points.append({
                        "claim": str(pt["claim"]).strip(),
                        "community_id": cid,
                        "scope": rep_scope,
                        "importance": int(pt.get("importance", 5)),
                        "numbers": typed_nums,
                        "paper_ids": clean_pids[:3],
                        "_order": (batch_idx, pt_idx),
                    })
            else:
                failed = 1
        except LLMError as exc:
            failed = 1
            msg = str(exc).lower()
            if "unexpected end" in msg or "unterminated" in msg or "eof" in msg:
                truncated = 1
        return {"points": points, "succeeded": succeeded, "failed": failed, "truncated": truncated}

    if eff_workers > 1:
        with ThreadPoolExecutor(max_workers=eff_workers) as pool:
            batch_results = list(pool.map(lambda item: _run_batch(item[0], item[1]), enumerate(batches)))
    else:
        batch_results = [_run_batch(idx, b) for idx, b in enumerate(batches)]

    map_batches = len(batches)
    map_succeeded = sum(r["succeeded"] for r in batch_results)
    map_failed = sum(r["failed"] for r in batch_results)
    map_truncated = sum(r["truncated"] for r in batch_results)
    all_points = [pt for r in batch_results for pt in r["points"]]

    # Select top claim per distinct community first so all represented L1/L0 communities surface cleanly.
    all_points.sort(key=lambda p: (-p["importance"], p["_order"]))
    diverse: list[dict[str, Any]] = []
    rest: list[dict[str, Any]] = []
    seen_comms: set[str] = set()
    for pt in all_points:
        clean_pt = {k: v for k, v in pt.items() if k != "_order"}
        cid = clean_pt["community_id"]
        if cid not in seen_comms:
            seen_comms.add(cid)
            diverse.append(clean_pt)
        else:
            rest.append(clean_pt)
    final_points = (diverse + rest)[:16]

    return {
        "points": final_points,
        "reports_used": [r["community_id"] for r in selected],
        "selection_mode": sel_meta["selection_mode"],
        "matched_l1_ids": sel_meta["matched_l1_ids"],
        "l1_coverage": sel_meta["l1_coverage"],
        "workers": eff_workers,
        "parallel": eff_workers > 1,
        "map_stats": {
            "batches": map_batches,
            "succeeded": map_succeeded,
            "failed": map_failed,
            "truncated": map_truncated,
        },
    }


def global_search(
    query: str,
    *,
    llm: LLMClient,
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json"),
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    top_reports: int = 16,
    batch_size: int | None = None,
    prompt_version: str = "rag-global-v4",
    map_max_tokens: int = 1024,
    subject_ids: tuple[str, ...] | list[str] = (),
    communities_path: Path | None = None,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """Corpus-wide map-reduce over community reports with scope-typed numbers."""
    mapped = map_community_findings(
        query,
        llm=llm,
        reports_path=reports_path,
        vector_store=vector_store,
        embed_fn=embed_fn,
        top_reports=top_reports,
        batch_size=batch_size,
        prompt_version=prompt_version,
        map_max_tokens=map_max_tokens,
        subject_ids=subject_ids,
        communities_path=communities_path,
        max_workers=max_workers,
    )
    if not mapped["reports_used"]:
        return {
            "mode": "global",
            "answer": "No community reports available.",
            "points": [],
            "paper_ids": [],
            "reports_used": [],
            "map_stats": mapped["map_stats"],
        }
    top_points = mapped["points"]

    from scientific_network.evaluation.legacy_grounding import verify_answer_faithfulness

    reduce_sys = (
        "Synthesize a clear, concise answer to the question using ONLY the community findings below.\n"
        "- Preserve each finding's exact community scope, and state every number strictly with the typed meaning "
        "and community scope given in its 'numbers' list (never present a community paper count as a topic count).\n"
        "- Copy complete paper IDs verbatim from the findings in brackets, e.g. [paper:aaai:2024:29823]. "
        "NEVER write placeholder citations like [paper:...] or [...].\n"
        "- Only state numbers and entity names present in the findings or question."
    )
    reduce_user = f"Question: {query}\n\nRanked community findings:\n" + json.dumps(top_points, ensure_ascii=False)
    answer_text = ""
    last_errs: list[str] = []
    for attempt in (0, 1):
        pv = f"{prompt_version}-reduce" if attempt == 0 else f"{prompt_version}-reduce-retry"
        msg = reduce_user if attempt == 0 else (
            reduce_user
            + f"\n\nYour previous answer failed faithfulness checks ({'; '.join(last_errs)}). "
            "Rewrite using ONLY exact numbers, entities, and verbatim paper IDs from the findings."
        )
        try:
            red = llm.complete(prompt_version=pv, system=reduce_sys, user=msg, max_tokens=600)
            cand = red.content.strip()
        except LLMError as exc:
            last_errs = [str(exc)]
            continue
        errs = verify_answer_faithfulness(cand, top_points, query)
        answer_text = cand
        if not errs:
            break
        last_errs = errs
    if not answer_text:
        answer_text = f"Global synthesis failed: {'; '.join(last_errs)}"

    cited_pids = [p for pt in top_points for p in pt.get("paper_ids", [])]
    return {
        "mode": "global",
        "answer": answer_text,
        "points": top_points,
        "paper_ids": list(dict.fromkeys(cited_pids))[:40],
        "reports_used": mapped["reports_used"],
        "map_stats": mapped["map_stats"],
        "ai_generated_label": "AI-generated from graph data",
    }
