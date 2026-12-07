"""GraphRAG retrieval modes: local search (entity-centric) and global search (map-reduce over reports) (spec §6.2)."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Callable

import numpy as np

from scientific_network.rag.llm import LLMClient, LLMError
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore
from scientific_network.rag.tools import RAGToolset

_TERMS = re.compile(r"[^\W_]+", re.UNICODE)


def query_excerpt(text: str, query: str, limit: int) -> str:
    """Keep a query-relevant sentence and nearby context inside the excerpt budget."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    terms = {word for word in _TERMS.findall(query.casefold()) if len(word) >= 3}

    def overlap(value):
        return sum(map(len, terms.intersection(_TERMS.findall(value.casefold()))))

    index = max(range(len(sentences)), key=lambda i: overlap(sentences[i]))
    sentence = sentences[index]
    if len(sentence) > limit:
        matches = [token for token in _TERMS.finditer(sentence) if token.group().casefold() in terms]
        anchor = max(matches, key=lambda token: len(token.group())).start() if matches else 0
        start = min(max(0, anchor - limit // 3), len(sentence) - limit)
        if start:
            start = sentence.rfind(" ", 0, start) + 1
        excerpt = sentence[start:start + limit]
        return excerpt if start + limit == len(sentence) else excerpt.rsplit(" ", 1)[0]
    if index + 1 < len(sentences) and len(sentence) + 1 + len(sentences[index + 1]) <= limit:
        return f"{sentence} {sentences[index + 1]}"
    if index and len(sentences[index - 1]) + 1 + len(sentence) <= limit:
        return f"{sentences[index - 1]} {sentence}"
    return sentence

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
    chunk_search: Callable[[str, np.ndarray, int], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Entity-centric local search: link entities -> k-hop neighborhoods -> related reports + chunks -> budget pack."""
    q_vec = embed_fn(query)
    matched_entities = vector_store.search("entity_description", q_vec, top_k=top_entities)
    matched_reports = vector_store.search("community_report", q_vec, top_k=top_reports)
    matched_chunks = (chunk_search(query, q_vec, top_chunks) if chunk_search is not None
                      else vector_store.search("abstract_chunk", q_vec, top_k=top_chunks))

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


def map_community_findings(
    query: str,
    *,
    llm: LLMClient,
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json"),
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    top_reports: int = 14,
    batch_size: int = 5,
    prompt_version: str = "rag-global-v3",
    map_max_tokens: int = 1024,
) -> dict[str, Any]:
    """The map pass of a corpus-wide search: ranked claims from the closest community reports (spec §6.2).

    The reduce step is whoever writes the answer from these claims.
    """
    all_reports = json.loads(reports_path.read_text(encoding="utf-8")).get("reports", []) if reports_path.exists() else []
    if not all_reports:
        return {
            "points": [],
            "reports_used": [],
            "map_stats": {"batches": 0, "succeeded": 0, "failed": 0, "truncated": 0},
        }

    # Select top relevant reports (preferring L1 research + top N1/N2 by vector similarity if available, else centrality)
    selected: list[dict[str, Any]]
    if vector_store is not None and embed_fn is not None:
        q_vec = embed_fn(query)
        hits = vector_store.search("community_report", q_vec, top_k=top_reports)
        hit_ids = [h["id"] for h in hits]
        by_id = {r["community_id"]: r for r in all_reports}
        selected = [by_id[cid] for cid in hit_ids if cid in by_id]
    else:
        selected = sorted(all_reports, key=lambda r: (-int(r.get("level", 0)), -int(r.get("centrality_rating", 0)), -int(r.get("paper_count", 0))))[:top_reports]

    # Map pass over report batches
    map_points: list[dict[str, Any]] = []
    allowed_pids: set[str] = set()
    map_batches = 0
    map_succeeded = 0
    map_failed = 0
    map_truncated = 0
    for start in range(0, len(selected), batch_size):
        batch = selected[start:start + batch_size]
        map_batches += 1
        for rep in batch:
            for kf in rep.get("key_findings", [])[:4]:
                allowed_pids.update(kf.get("paper_ids", []))
        user_msg = (
            f"Question: {query}\n\n"
            "Community reports:\n"
            + json.dumps([{
                "community_id": r["community_id"], "network": r["network"], "title": r["title"],
                "summary": r["summary"], "key_findings": r.get("key_findings", [])[:4], "paper_count": r["paper_count"],
            } for r in batch], ensure_ascii=False)
        )
        try:
            res = llm.complete(
                prompt_version=f"{prompt_version}-map",
                system=(
                    "Extract at most 4 concise single-sentence claims from these community reports relevant to the question. "
                    "Keep each claim under 220 characters with at most 3 paper_ids, using ONLY numbers and paper_ids present in the reports."
                ),
                user=user_msg,
                schema=GLOBAL_MAP_SCHEMA,
                schema_name="global_map",
                max_tokens=map_max_tokens,
            )
            if isinstance(res.parsed, dict):
                map_succeeded += 1
                for pt in res.parsed.get("points", []):
                    clean_pids = [p for p in pt.get("paper_ids", []) if p in allowed_pids]
                    map_points.append({
                        "claim": pt["claim"],
                        "importance": int(pt.get("importance", 5)),
                        "paper_ids": clean_pids,
                    })
            else:
                map_failed += 1
        except LLMError as exc:
            map_failed += 1
            if "unexpected end" in str(exc).lower() or "unterminated" in str(exc).lower() or "eof" in str(exc).lower():
                map_truncated += 1
            continue

    map_points.sort(key=lambda p: -p["importance"])
    return {
        "points": map_points[:12],
        "reports_used": [r["community_id"] for r in selected],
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
    top_reports: int = 14,
    batch_size: int = 5,
    prompt_version: str = "rag-global-v3",
    map_max_tokens: int = 1024,
) -> dict[str, Any]:
    """Corpus-wide map-reduce over community reports, as the ``qa-eval-v1`` benchmark runs it.

    The app uses ``map_community_findings`` and writes the answer with its one answer writer.
    """
    mapped = map_community_findings(
        query, llm=llm, reports_path=reports_path, vector_store=vector_store, embed_fn=embed_fn,
        top_reports=top_reports, batch_size=batch_size, prompt_version=prompt_version, map_max_tokens=map_max_tokens,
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

    # Reduce pass (with 1 faithfulness retry so global synthesis avoids placeholders or ungrounded entities)
    from scientific_network.evaluation.legacy_grounding import verify_answer_faithfulness

    reduce_sys = (
        "Synthesize a clear, concise answer to the question using ONLY the ranked community findings below.\n"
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
