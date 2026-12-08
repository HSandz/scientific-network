"""GraphRAG retrieval modes: local search (entity-centric) and global search (map-reduce over reports) (spec §6.2)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
import time
from typing import Any, Callable

import numpy as np

from scientific_network.rag.grounding import is_number_supported, norm as _norm, numbers_in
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

_COMPARE_TRIGGER_RE = re.compile(
    r"\b(?:compare|comparison|differ|difference|differences|versus|vs\.?|contrast|between)\b",
    re.I,
)
_COMPARE_PREFIX_RE = re.compile(
    r"^(?:how\s+do(?:es)?\s+(?:the\s+)?(?:research\s+)?themes?\s+(?:of|in|between)\s+"
    r"|compare\s+(?:the\s+)?(?:research\s+)?themes?\s+(?:of|in|between)\s+"
    r"|what\s+(?:is|are)\s+the\s+(?:main\s+)?differences?\s+(?:between|across)\s+"
    r"|compare\s+|contrast\s+)",
    re.I,
)
_COMPARE_SUFFIX_RE = re.compile(r"(?:\s+(?:differ|compare)|\s*[?.!])+$", re.I)
_COMPARE_HARD_SPLIT_RE = re.compile(r"\s+(?:versus|vs\.?|compared\s+(?:to|with))\s+", re.I)
_COMPARE_SOFT_SPLIT_RE = re.compile(r"\s+(?:and|with)\s+", re.I)
_STOP_CMP_TOKENS = frozenset({
    "the", "a", "an", "of", "in", "on", "and", "or", "for", "with", "to",
    "research", "community", "communities", "theme", "themes", "topic", "topics", "between",
})
_TREND_QUERY_RE = re.compile(
    r"\b(?:trend|trends|grow|growing|growth|emerge|emerging|fast-growing|shift|shifts|expansion|expand|"
    r"expanding|rising|declin\w*|change|changes|2021|2022|2023|2024|2025|year|years|trajectory|evolution)\b",
    re.I,
)


def _short_cid(cid: str) -> str:
    return cid.split(":", 1)[-1] if ":" in cid else cid


def clean_community_title(report: dict[str, Any]) -> str:
    """Human-readable community title without raw 'Research community L1:N:' boilerplate."""
    cid = str(report.get("community_id") or "")
    text = str(report.get("title") or cid).strip().rstrip(".")
    text = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+(?:research:)?L[01]:\d+\s*[-:]\s*", "", text)
    text = re.sub(r"^(?:Research\s+)?[Cc]ommunity\s+(?:research:)?L[01]:\d+\s+focuses\s+on\s+", "", text)
    text = re.sub(r"\s*\(L[01]\)\s*$", "", text)
    text = re.sub(r"\s+[Rr]esearch\s+[Cc]ommunity$", "", text)
    text = text.strip()
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text or cid


def _first_sentence(text: str, limit: int = 135) -> str:
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return ""
    sent = re.split(r"(?<=[.!?])\s+", cleaned, maxsplit=1)[0]
    if len(sent) <= limit:
        return sent
    return sent[: limit - 3].rsplit(" ", 1)[0].rstrip(",;:") + "..."


def _global_map_v5_schema(short_ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["items"],
        "properties": {
            "items": {
                "type": "array",
                "maxItems": max(1, len(short_ids)),
                "items": {
                    "type": "object",
                    "required": ["id", "relevant", "claim"],
                    "properties": {
                        "id": {"type": "string", "enum": short_ids},
                        "relevant": {"type": "boolean"},
                        "claim": {"type": "string", "maxLength": 140},
                    },
                    "additionalProperties": False,
                },
            },
        },
        "additionalProperties": False,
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


def _cmp_tokens(text: str) -> set[str]:
    return {tok for tok in _norm(text).split() if tok not in _STOP_CMP_TOKENS and len(tok) > 1}


def resolve_comparison_sides(
    query: str,
    *,
    l1_reports: list[dict[str, Any]],
    communities: dict[str, Any],
    compare_with: str | None = None,
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    threshold: float = 0.38,
) -> dict[str, Any]:
    """Deterministically resolve both comparison sides against L1 report titles and labels (lexical + embedding)."""
    explicit = str(compare_with or "").strip()
    if not explicit and not _COMPARE_TRIGGER_RE.search(query):
        return {"is_comparison": False, "sides": []}

    candidate_pairs: list[tuple[str, str]] = []
    if explicit:
        left_raw = _COMPARE_SUFFIX_RE.sub("", _COMPARE_PREFIX_RE.sub("", query)).strip()
        right_raw = _COMPARE_SUFFIX_RE.sub("", _COMPARE_PREFIX_RE.sub("", explicit)).strip()
        if left_raw and right_raw:
            candidate_pairs.append((left_raw, right_raw))
    else:
        stripped = _COMPARE_SUFFIX_RE.sub("", _COMPARE_PREFIX_RE.sub("", str(query).strip())).strip()
        hard = _COMPARE_HARD_SPLIT_RE.split(stripped, maxsplit=1)
        if len(hard) == 2 and hard[0].strip() and hard[1].strip():
            candidate_pairs.append((hard[0].strip(), hard[1].strip()))
        else:
            matches = list(_COMPARE_SOFT_SPLIT_RE.finditer(stripped))
            for m in matches:
                left = stripped[: m.start()].strip()
                right = stripped[m.end() :].strip()
                if left and right:
                    candidate_pairs.append((left, right))

    if not candidate_pairs:
        return {"is_comparison": False, "sides": []}

    l1_profiles: list[dict[str, Any]] = []
    rep_vecs: dict[str, np.ndarray] = {}
    for rep in l1_reports:
        cid = str(rep["community_id"])
        clean_title = clean_community_title(rep)
        raw_title = str(rep.get("title") or cid)
        comm = communities.get(cid) or {}
        ent_names = [
            str(e.get("name") or "")
            for e in (comm.get("top_entities") or [])[:8]
            if isinstance(e, dict) and e.get("name")
        ]
        l1_profiles.append({
            "report": rep,
            "cid": cid,
            "clean_norm": _norm(clean_title),
            "title_tokens": _cmp_tokens(f"{clean_title} {raw_title}"),
            "label_tokens": _cmp_tokens(" ".join(ent_names)),
            "clean_title": clean_title,
        })

    if embed_fn is not None:
        if vector_store is not None:
            for prof in l1_profiles:
                row_vec = vector_store.search_by_ids("community_report", [prof["cid"]]) if hasattr(vector_store, "search_by_ids") else []
                if row_vec and isinstance(row_vec[0].get("vector"), np.ndarray):
                    rep_vecs[prof["cid"]] = row_vec[0]["vector"]
        for prof in l1_profiles:
            if prof["cid"] not in rep_vecs:
                vec = np.asarray(embed_fn(prof["clean_title"]), dtype=np.float32).ravel()
                nrm = float(np.linalg.norm(vec))
                if nrm > 0:
                    rep_vecs[prof["cid"]] = vec / nrm

    def _best_for_side(side_text: str) -> dict[str, Any]:
        s_norm = _norm(side_text)
        s_toks = _cmp_tokens(side_text)
        if not s_toks:
            return {"query": side_text, "resolved": False, "report": None, "score": 0.0}
        q_vec = None
        if embed_fn is not None and rep_vecs:
            qv = np.asarray(embed_fn(side_text), dtype=np.float32).ravel()
            qn = float(np.linalg.norm(qv))
            if qn > 0:
                q_vec = qv / qn

        ranked: list[tuple[float, dict[str, Any]]] = []
        for prof in l1_profiles:
            cid = prof["cid"]
            cid_short = _norm(_short_cid(cid))
            exact_bonus = 0.0
            if s_norm == cid_short or s_norm == _norm(cid):
                exact_bonus = 1.0
            elif len(s_norm) >= 8 and (s_norm in prof["clean_norm"] or prof["clean_norm"] in s_norm):
                exact_bonus = 0.92
            t_hit = len(s_toks & prof["title_tokens"]) / len(s_toks)
            t_jacc = len(s_toks & prof["title_tokens"]) / max(1, len(s_toks | prof["title_tokens"]))
            l_hit = len(s_toks & prof["label_tokens"]) / len(s_toks)
            lex = max(exact_bonus, min(0.95, 0.7 * t_hit + 0.2 * t_jacc + 0.35 * l_hit))
            cos = float(np.dot(q_vec, rep_vecs[cid])) if (q_vec is not None and cid in rep_vecs) else 0.0
            if lex == 0.0 and cos < 0.58:
                score = min(0.25, max(0.0, 0.4 * cos))
            else:
                score = max(lex, 0.55 * lex + 0.45 * max(0.0, cos))
            ranked.append((score, prof))
        ranked.sort(key=lambda item: (-item[0], -int(item[1]["report"].get("paper_count") or 0)))
        best_score, best_prof = ranked[0]
        return {
            "query": side_text,
            "resolved": best_score >= threshold,
            "report": best_prof["report"] if best_score >= threshold else None,
            "score": round(best_score, 4),
        }

    best_pair: tuple[float, list[dict[str, Any]]] | None = None
    for left, right in candidate_pairs:
        s1 = _best_for_side(left)
        s2 = _best_for_side(right)
        distinct_bonus = 0.25 if (s1["resolved"] and s2["resolved"] and s1["report"]["community_id"] != s2["report"]["community_id"]) else 0.0
        pair_score = s1["score"] + s2["score"] + distinct_bonus
        if best_pair is None or pair_score > best_pair[0]:
            best_pair = (pair_score, [s1, s2])

    assert best_pair is not None
    sides = best_pair[1]
    if not any(s["resolved"] for s in sides) and not explicit:
        # Avoid hijacking non-comparison phrasing that merely contains "between" or "contrast" without named sides
        return {"is_comparison": True, "sides": sides}
    return {"is_comparison": True, "sides": sides}


def select_community_reports(
    query: str,
    *,
    all_reports: list[dict[str, Any]],
    communities: dict[str, Any],
    subject_ids: tuple[str, ...] | list[str] = (),
    compare_with: str | None = None,
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    max_reports: int = 16,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Select reports by community hierarchy: all 16 L1 (corpus), top 12 L0 (subject), or 6+6 L0 (comparison)."""
    l1_reports = sorted(
        [r for r in all_reports if _is_l1_research(r)],
        key=lambda r: (-int(r.get("paper_count") or 0), str(r.get("community_id"))),
    )
    all_l1_ids = {str(r["community_id"]) for r in l1_reports}
    rep_by_id = {str(r["community_id"]): r for r in all_reports}

    cmp_info = resolve_comparison_sides(
        query,
        l1_reports=l1_reports,
        communities=communities,
        compare_with=compare_with,
        vector_store=vector_store,
        embed_fn=embed_fn,
    ) if l1_reports else {"is_comparison": False, "sides": []}
    if cmp_info["is_comparison"]:
        resolved_sides = [s for s in cmp_info["sides"] if s["resolved"] and s["report"] is not None]
        unresolved_sides = [s["query"] for s in cmp_info["sides"] if not s["resolved"]]
        if not resolved_sides:
            return [], {
                "selection_mode": "comparison_l0",
                "matched_l1_ids": [],
                "l1_total": len(all_l1_ids),
                "l1_coverage": None,
                "total_candidates": 0,
                "resolved_sides": [],
                "unresolved_sides": unresolved_sides,
                "side_map": {},
                "side_counts": {},
                "side_totals": {},
            }

        l0_cap = min(max_reports, 12)
        side_lists: list[tuple[str, str, list[str]]] = []
        side_totals: dict[str, int] = {}
        total_candidates = 0
        for s in resolved_sides:
            l1_rep = s["report"]
            l1_cid = str(l1_rep["community_id"])
            l1_title = clean_community_title(l1_rep)
            comm = communities.get(l1_cid) or {}
            children = [str(ch) for ch in (comm.get("children") or []) if str(ch) in rep_by_id]
            children.sort(key=lambda cid: (-int(rep_by_id[cid].get("paper_count") or 0), cid))
            side_lists.append((l1_cid, l1_title, children))
            side_totals[l1_cid] = len(children)
            total_candidates += len(children)

        # Allocate up to 6 per side when both resolved (reusing spare capacity up to 12 total), or up to 12 for 1 side.
        per_side_target = 6 if len(side_lists) >= 2 else l0_cap
        picked_ids: list[str] = []
        side_map: dict[str, str] = {}
        side_counts: dict[str, int] = {l1_cid: 0 for l1_cid, _, _ in side_lists}
        leftovers: list[tuple[str, str, str]] = []
        for l1_cid, l1_title, children in side_lists:
            for ch in children[:per_side_target]:
                if ch not in side_map:
                    picked_ids.append(ch)
                    side_map[ch] = f"{l1_title} ({_short_cid(l1_cid)})"
                    side_counts[l1_cid] += 1
            for ch in children[per_side_target:]:
                leftovers.append((l1_cid, l1_title, ch))
        for l1_cid, l1_title, ch in leftovers:
            if len(picked_ids) >= l0_cap:
                break
            if ch not in side_map:
                picked_ids.append(ch)
                side_map[ch] = f"{l1_title} ({_short_cid(l1_cid)})"
                side_counts[l1_cid] += 1

        selected_cmp = [rep_by_id[cid] for cid in picked_ids]
        return selected_cmp, {
            "selection_mode": "comparison_l0",
            "matched_l1_ids": [s["report"]["community_id"] for s in resolved_sides],
            "l1_total": len(all_l1_ids),
            "l1_coverage": None,
            "total_candidates": total_candidates,
            "resolved_sides": [
                {"query": s["query"], "community_id": s["report"]["community_id"], "title": clean_community_title(s["report"])}
                for s in resolved_sides
            ],
            "unresolved_sides": unresolved_sides,
            "side_map": side_map,
            "side_counts": side_counts,
            "side_totals": side_totals,
        }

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
            l0_cap = min(max_reports, 12)
            selected_l0 = [rep_by_id[cid] for cid in unique_l0[:l0_cap]]
            return selected_l0, {
                "selection_mode": "subject_l0",
                "matched_l1_ids": matched_l1_ids,
                "l1_total": len(all_l1_ids),
                "l1_coverage": None,
                "total_candidates": len(unique_l0),
                "resolved_sides": [],
                "unresolved_sides": [],
                "side_map": {},
                "side_counts": {},
                "side_totals": {},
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
                "total_candidates": len(matched_l1_reports),
                "resolved_sides": [],
                "unresolved_sides": [],
                "side_map": {},
                "side_counts": {},
                "side_totals": {},
            }

    if l1_reports:
        chosen = l1_reports[:max_reports]
        l1_hits = len({str(r["community_id"]) for r in chosen} & all_l1_ids)
        return chosen, {
            "selection_mode": "fallback_l1" if subjects else "all_l1",
            "matched_l1_ids": [],
            "l1_total": len(all_l1_ids),
            "l1_coverage": round(l1_hits / len(all_l1_ids), 4) if all_l1_ids else None,
            "total_candidates": len(l1_reports),
            "resolved_sides": [],
            "unresolved_sides": [],
            "side_map": {},
            "side_counts": {},
            "side_totals": {},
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
    return selected, {
        "selection_mode": "synthetic_fallback",
        "matched_l1_ids": [],
        "l1_total": 0,
        "l1_coverage": None,
        "total_candidates": len(all_reports),
        "resolved_sides": [],
        "unresolved_sides": [],
        "side_map": {},
        "side_counts": {},
        "side_totals": {},
    }


def _build_closed_typed_numbers(
    rep: dict[str, Any],
    comm: dict[str, Any] | None,
    query: str,
    claim: str,
    rep_scope: str,
) -> list[dict[str, Any]]:
    """Deterministic closed-set typed numbers from community report/JSON fields."""
    cid = str(rep["community_id"])
    nums: list[dict[str, Any]] = []
    paper_cnt = rep.get("paper_count")
    size_val = rep.get("size")
    if isinstance(paper_cnt, (int, float)) and not isinstance(paper_cnt, bool):
        nums.append({
            "value": int(paper_cnt) if float(paper_cnt).is_integer() else paper_cnt,
            "meaning": "papers in the community",
            "scope": rep_scope,
            "report": cid,
        })

    by_year = (comm or {}).get("papers_by_year") if isinstance(comm, dict) else None
    wants_years = bool(_TREND_QUERY_RE.search(query) or _TREND_QUERY_RE.search(claim))
    if wants_years and isinstance(by_year, dict) and by_year.get("2021") is not None and by_year.get("2025") is not None:
        y21 = int(by_year["2021"])
        y25 = int(by_year["2025"])
        nums.append({"value": y21, "meaning": "papers in year 2021", "scope": rep_scope, "report": cid})
        nums.append({"value": y25, "meaning": "papers in year 2025", "scope": rep_scope, "report": cid})
        nums.append({"value": y25 - y21, "meaning": "growth between 2021 and 2025", "scope": rep_scope, "report": cid})
    elif (
        isinstance(size_val, (int, float))
        and not isinstance(size_val, bool)
        and (paper_cnt is None or abs(float(size_val) - float(paper_cnt)) > 1e-9)
    ):
        nums.append({
            "value": int(size_val) if float(size_val).is_integer() else size_val,
            "meaning": "entities in the community",
            "scope": rep_scope,
            "report": cid,
        })
    return nums


def map_community_findings(
    query: str,
    *,
    llm: LLMClient,
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json"),
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    top_reports: int = 16,
    batch_size: int | None = None,
    prompt_version: str = "rag-global-v5",
    map_max_tokens: int = 480,
    subject_ids: tuple[str, ...] | list[str] = (),
    compare_with: str | None = None,
    communities_path: Path | None = None,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """Map pass over community reports: 1 claim per relevant report (<=16 L1 / <=12 L0), parallel across local slots."""
    all_reports = json.loads(reports_path.read_text(encoding="utf-8")).get("reports", []) if reports_path.exists() else []
    if not all_reports:
        return {
            "points": [],
            "reports_used": [],
            "selection_mode": "empty",
            "matched_l1_ids": [],
            "l1_coverage": None,
            "total_candidates": 0,
            "resolved_sides": [],
            "unresolved_sides": [],
            "side_counts": {},
            "side_totals": {},
            "workers": 1,
            "parallel": False,
            "map_batches_s": 0.0,
            "map_stats": {"batches": 0, "succeeded": 0, "failed": 0, "truncated": 0},
        }

    communities = _load_research_communities(communities_path, reports_path)
    selected, sel_meta = select_community_reports(
        query,
        all_reports=all_reports,
        communities=communities,
        subject_ids=subject_ids,
        compare_with=compare_with,
        vector_store=vector_store,
        embed_fn=embed_fn,
        max_reports=top_reports,
    )
    if not selected:
        return {
            "points": [],
            "reports_used": [],
            "selection_mode": sel_meta["selection_mode"],
            "matched_l1_ids": sel_meta["matched_l1_ids"],
            "l1_coverage": sel_meta["l1_coverage"],
            "total_candidates": sel_meta["total_candidates"],
            "resolved_sides": sel_meta["resolved_sides"],
            "unresolved_sides": sel_meta["unresolved_sides"],
            "side_counts": sel_meta["side_counts"],
            "side_totals": sel_meta["side_totals"],
            "workers": 1,
            "parallel": False,
            "map_batches_s": 0.0,
            "map_stats": {"batches": 0, "succeeded": 0, "failed": 0, "truncated": 0},
        }

    eff_workers = max(1, min(4, int(max_workers or 1)))
    if batch_size is None:
        eff_batch = min(8, max(4, math.ceil(len(selected) / eff_workers)))
    else:
        eff_batch = max(1, int(batch_size))

    batches = [selected[i : i + eff_batch] for i in range(0, len(selected), eff_batch)]
    eff_workers = min(eff_workers, len(batches))
    mode = sel_meta["selection_mode"]

    if mode == "all_l1":
        map_system = (
            "Return 1 item per report id in the batch summarizing its main theme or direction for the question (<120 chars, "
            "plain text without raw counts). Mark relevant=true for every community that contributes to the corpus overview, "
            "and relevant=false only if unrelated."
        )
    elif mode == "comparison_l0":
        map_system = (
            "These sub-community reports belong to the two Level-1 communities being compared. Return 1 item per report id "
            "with relevant=true and a concise 1-sentence claim (<120 chars, plain text without raw counts) summarizing its "
            "focus for its side of the comparison (mark relevant=false only if completely off-topic)."
        )
    elif mode == "subject_l0":
        map_system = (
            "These sub-community reports come from the parent Level-1 community cluster(s) containing the subject. Return 1 item "
            "per report id with relevant=true and a concise 1-sentence claim (<120 chars, plain text without raw counts) "
            "summarizing its research focus within the cluster (mark relevant=false only if clearly unrelated)."
        )
    else:
        map_system = (
            "Return at most 1 item per report id in the batch: relevant=true with a concise 1-sentence claim (<120 chars, "
            "plain text without raw counts) if the report relates to the question, or relevant=false with an empty claim if not."
        )

    def _run_batch(batch_idx: int, batch: list[dict[str, Any]]) -> dict[str, Any]:
        t0 = time.monotonic()
        short_to_rep = {_short_cid(str(r["community_id"])): r for r in batch}
        short_ids = list(short_to_rep.keys())
        schema = _global_map_v5_schema(short_ids)

        user_msg = (
            f"Question: {query}\nReports:\n"
            + json.dumps(
                [
                    {
                        "id": _short_cid(str(r["community_id"])),
                        "title": clean_community_title(r),
                        "summary": str(r.get("summary") or "")[:220],
                        "finding": next(
                            (
                                str(kf.get("claim") or kf.get("statement") or "")[:140]
                                for kf in (r.get("key_findings") or [])[:1]
                                if isinstance(kf, dict)
                            ),
                            "",
                        ),
                    }
                    for r in batch
                ],
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        by_short: dict[str, dict[str, Any]] = {}
        truncated = 0
        succeeded = 0
        failed = 0
        try:
            res = llm.complete(
                prompt_version=f"{prompt_version}-map",
                system=map_system,
                user=user_msg,
                schema=schema,
                schema_name="global_map_v5",
                max_tokens=map_max_tokens,
            )
            if isinstance(res.parsed, dict):
                succeeded = 1
                raw_items = res.parsed.get("items")
                if isinstance(raw_items, list):
                    for item in raw_items:
                        if not isinstance(item, dict):
                            continue
                        sid = str(item.get("id") or "").strip()
                        if sid in short_to_rep and sid not in by_short:
                            by_short[sid] = item
                elif isinstance(res.parsed.get("points"), list):
                    for pt in res.parsed["points"]:
                        if not isinstance(pt, dict):
                            continue
                        sid = _short_cid(str(pt.get("community_id") or "")).strip() or (short_ids[0] if len(short_ids) == 1 else "")
                        if sid in short_to_rep and sid not in by_short:
                            by_short[sid] = {"id": sid, "relevant": True, "claim": pt.get("claim", "")}
            else:
                failed = 1
        except LLMError as exc:
            failed = 1
            msg = str(exc).lower()
            if "unexpected end" in msg or "unterminated" in msg or "eof" in msg:
                truncated = 1

        points: list[dict[str, Any]] = []
        for rep_idx, rep in enumerate(batch):
            cid = str(rep["community_id"])
            sid = _short_cid(cid)
            mapped_item = by_short.get(sid)
            if mapped_item is not None:
                if not mapped_item.get("relevant"):
                    continue
                claim_txt = " ".join(str(mapped_item.get("claim") or "").split())[:150]
                if not claim_txt:
                    claim_txt = _first_sentence(rep.get("summary") or clean_community_title(rep))
            elif mode == "all_l1" or failed:
                # Never silently drop an L1 community if omitted from output or if a batch truncated.
                claim_txt = _first_sentence(rep.get("summary") or clean_community_title(rep))
            else:
                continue

            comm = communities.get(cid)
            title = clean_community_title(rep)
            level_val = int(rep.get("level", 0))
            side_label = sel_meta["side_map"].get(cid, "")
            scope = (
                f"Level-{level_val} community {sid} under {side_label}"
                if side_label
                else f"Level-{level_val} community {sid}"
            )
            typed_nums = _build_closed_typed_numbers(rep, comm, query, claim_txt, scope)
            rpids = list(
                dict.fromkeys(
                    str(p)
                    for kf in (rep.get("key_findings") or [])[:3]
                    if isinstance(kf, dict)
                    for p in (kf.get("paper_ids") or [])
                    if p
                )
            )[:3]
            sub_entities = [
                str(e.get("name"))
                for e in ((comm or {}).get("top_entities") or [])[:6]
                if isinstance(e, dict) and e.get("name")
            ]
            points.append({
                "community_id": cid,
                "short_id": sid,
                "level": level_val,
                "title": title,
                "side": side_label,
                "scope": scope,
                "claim": claim_txt,
                "numbers": typed_nums,
                "paper_ids": rpids,
                "sub_entities": sub_entities,
                "_order": (batch_idx, rep_idx),
            })
        return {
            "points": points,
            "succeeded": succeeded,
            "failed": failed,
            "truncated": truncated,
            "duration_s": round(time.monotonic() - t0, 4),
        }

    t_wave = time.monotonic()
    if eff_workers > 1:
        with ThreadPoolExecutor(max_workers=eff_workers) as pool:
            batch_results = list(pool.map(lambda item: _run_batch(item[0], item[1]), enumerate(batches)))
    else:
        batch_results = [_run_batch(idx, b) for idx, b in enumerate(batches)]
    map_batches_s = round(time.monotonic() - t_wave, 4)

    map_batches = len(batches)
    map_succeeded = sum(r["succeeded"] for r in batch_results)
    map_failed = sum(r["failed"] for r in batch_results)
    map_truncated = sum(r["truncated"] for r in batch_results)
    raw_points = [pt for r in batch_results for pt in r["points"]]

    # Keep exact 1 point per distinct community in selection order (already ordered by relevance / paper_count).
    seen_comms: set[str] = set()
    final_points: list[dict[str, Any]] = []
    for pt in sorted(raw_points, key=lambda p: p["_order"]):
        cid = pt["community_id"]
        if cid in seen_comms:
            continue
        seen_comms.add(cid)
        final_points.append({k: v for k, v in pt.items() if k != "_order"})

    return {
        "points": final_points,
        "reports_used": [r["community_id"] for r in selected],
        "selection_mode": mode,
        "matched_l1_ids": sel_meta["matched_l1_ids"],
        "l1_coverage": sel_meta["l1_coverage"],
        "total_candidates": sel_meta["total_candidates"],
        "resolved_sides": sel_meta["resolved_sides"],
        "unresolved_sides": sel_meta["unresolved_sides"],
        "side_counts": sel_meta["side_counts"],
        "side_totals": sel_meta["side_totals"],
        "workers": eff_workers,
        "parallel": eff_workers > 1,
        "map_batches_s": map_batches_s,
        "batch_durations_s": [r["duration_s"] for r in batch_results],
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
