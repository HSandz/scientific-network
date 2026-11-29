"""Grounded answer synthesis, faithfulness verifier, and streaming orchestrator (spec §6.3 & §6.5)."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Callable, Iterator

import numpy as np

from scientific_network.rag.answer_format import compose_from_results
from scientific_network.rag.executor import iter_execute_plan
from scientific_network.rag.llm import LLMClient, LLMError
from scientific_network.rag.planner import link_entities, parse_question, plan_question, route_mode
from scientific_network.rag.retrieval import global_search, local_search
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore
from scientific_network.rag.tools import RAGToolset

_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_:])-?\d+(?:\.\d+)?%?")
_PAPER_ID_RE = re.compile(r"paper:(?:aaai|ijcai):\d{4}:[A-Za-z0-9_.-]*[A-Za-z0-9_-]")
_ENTITY_ID_RE = re.compile(r"\b(?:method|task|dataset|organization|researcher|topic|venue|research|N1|N2):[A-Za-z0-9_:-]+")
_BRACKET_RE = re.compile(r"\[([^\[\]\n]+)\]")
_ENTITY_PREFIX_RE = re.compile(
    r"\b(?:paper|method|task|dataset|organization|researcher|topic|venue|research|N1|N2):",
    re.I,
)
_PLACEHOLDER_WORDS = frozenset({"...", "…", "id", "paper", "papers", "citation", "citations", "tbd", "todo", "xxx"})

_CAP_SPAN_RE = re.compile(
    r"\b[A-Z][A-Za-z0-9'’-]*(?:[ \t]+(?:(?:of|for|and|in|on|the|at|to|from|by|with|de|di|&)[ \t]+)*[A-Z][A-Za-z0-9'’-]*)+"
    r"(?:[ \t]*\([A-Z][A-Za-z0-9 \t.-]{1,24}\))?"
)
_LIST_BOLD_HEAD_RE = re.compile(r"(?m)^\s*(?:[-*]|\d+\.)\s+\*\*([^*:\n]{2,110}?)\*\*")
_LIST_COLON_HEAD_RE = re.compile(r"(?m)^\s*(?:[-*]|\d+\.)\s+([^:\n]{2,90}?):")

_ACRONYM_MAP: dict[str, tuple[str, ...]] = {
    "llm": ("large language model", "large language models"),
    "llms": ("large language model", "large language models"),
    "gnn": ("graph neural network", "graph neural networks"),
    "gnns": ("graph neural network", "graph neural networks"),
    "cnn": ("convolutional neural network", "convolutional neural networks"),
    "cnns": ("convolutional neural network", "convolutional neural networks"),
    "nlp": ("natural language processing",),
    "rl": ("reinforcement learning",),
    "vlm": ("vision language model", "vision-language model"),
    "vlms": ("vision language model", "vision-language model"),
    "rag": ("retrieval augmented generation",),
    "qa": ("question answering",),
    "kg": ("knowledge graph", "knowledge graphs"),
    "ai": ("artificial intelligence",),
}

# Explicit generic prose/heading/metric words that never name an external domain entity.
_GENERIC_ENTITY_WORDS: frozenset[str] = frozenset({
    "a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or",
    "over", "per", "the", "to", "under", "vs", "with", "within", "across", "after",
    "before", "between", "during", "since", "not", "no", "none", "only", "based",
    "aaai", "ijcai", "ai", "summary", "key", "finding", "findings", "total", "paper",
    "papers", "share", "shares", "delta", "growth", "rate", "minimum", "threshold",
    "note", "notes", "step", "steps", "top", "ranked", "rank", "organization",
    "organizations", "researcher", "researchers", "method", "methods", "task", "tasks",
    "dataset", "datasets", "topic", "topics", "community", "communities", "graph",
    "graphs", "network", "networks", "corpus", "analysis", "result", "results",
    "evidence", "overview", "direction", "directions", "research", "main", "major",
    "retrieved", "trace", "table", "below", "above", "cutoff", "year", "years",
    "post", "pre", "increase", "increased", "decrease", "decreased", "rising",
    "emerging", "declining", "stable", "collaborator", "collaborators",
    "collaboration", "collaborations", "co", "occurrence", "occurring", "centrality",
    "pagerank", "lift", "rca", "leiden", "graphrag", "local", "global", "search",
    "report", "reports", "cited", "citations", "citation", "count", "counts",
    "example", "examples", "qualified", "excluded", "stopped", "matching", "records",
    "found", "could", "compose", "faithful", "answer", "inspect", "model", "models",
    "data", "metric", "metrics", "score", "scores", "period", "level", "category",
    "categories", "overall", "additional", "primary", "secondary", "other", "all",
    "high", "highest", "low", "lowest", "fastest", "growing", "most", "leading",
    "known", "unknown", "shown", "row", "rows", "item", "items", "value", "values",
    "percentage", "percent", "pp", "cagr", "slope", "ppr", "support", "supporting",
    "supported", "hub", "hubs", "broker", "brokers", "entity", "entities", "group",
    "groups", "cluster", "clusters", "venue", "venues", "title", "name", "names",
    "id", "ids", "both", "each", "more", "than", "fewer", "further", "however",
    "therefore", "including", "especially", "notably", "while", "these", "those",
    "this", "that", "there", "here", "one", "two", "three", "four", "five", "six",
    "seven", "eight", "nine", "ten", "first", "second", "third",
    "evaluated", "tested", "trained", "applied", "conducted", "reported", "using",
    "change", "annual", "personalized", "cutoff", "through", "cagr",
})


def _norm_text(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s.lower()).split())


def _collect_trace_strings(obj: Any, out: list[str]) -> None:
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for item in obj:
            _collect_trace_strings(item, out)
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect_trace_strings(v, out)


def _extract_allowed_numbers(obj: Any) -> set[float]:
    nums: set[float] = set()
    if isinstance(obj, bool):
        return nums
    if isinstance(obj, (int, float)):
        v = float(obj)
        nums.update({v, round(v, 1), round(v, 2), round(v, 3), round(v * 100.0, 1), round(v * 100.0, 2)})
        return nums
    if isinstance(obj, str):
        cleaned = _PAPER_ID_RE.sub(" ", obj)
        cleaned = _ENTITY_ID_RE.sub(" ", cleaned)
        for m in _NUMBER_RE.findall(cleaned):
            try:
                nums.add(float(m.rstrip("%")))
            except ValueError:
                continue
        return nums
    if isinstance(obj, list):
        for item in obj:
            nums |= _extract_allowed_numbers(item)
    elif isinstance(obj, dict):
        for v in obj.values():
            nums |= _extract_allowed_numbers(v)
    return nums


def _extract_answer_numbers(text: str) -> list[float]:
    cleaned = _PAPER_ID_RE.sub(" ", text)
    cleaned = _ENTITY_ID_RE.sub(" ", cleaned)
    # Ignore markdown ordered list prefixes ("1. "), hyphenated tokens (GPT-4, CIFAR-100, Qwen3.5-4B), 2D/3D, L0/L1, N1-N4
    cleaned = re.sub(r"(?m)^\s*\d+\.\s+", " ", cleaned)
    cleaned = re.sub(r"\b[A-Za-z][A-Za-z0-9.]*-\d+\b|\b\d+[Dd]\b|\bL[01](?::\d+)?\b|\bN[1-4]\b", " ", cleaned)
    out = []
    for m in _NUMBER_RE.findall(cleaned):
        try:
            out.append(float(m.rstrip("%")))
        except ValueError:
            continue
    return out


def _extract_candidate_entities(answer: str) -> list[str]:
    text_no_ids = _PAPER_ID_RE.sub(" ", answer)
    text_no_ids = _ENTITY_ID_RE.sub(" ", text_no_ids)
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        cleaned = raw.replace("**", "").strip(" \t\r\n.,;:!?\"'()[]")
        cleaned = re.sub(r"\s*\([^()]*\d[^()]*\)\s*$", "", cleaned).strip()
        # A list head cut at a colon inside a parenthetical ("X (lift: 3.2)" -> "X (lift") names X;
        # drop the unclosed parenthetical fragment (2026-11-26).
        cleaned = re.sub(r"\s*\([^()]*$", "", cleaned).strip()
        if len(cleaned) < 2 or not re.search(r"[A-Za-z]", cleaned):
            return
        key = _norm_text(cleaned)
        if key and key not in seen:
            seen.add(key)
            candidates.append(cleaned)

    for m in _LIST_BOLD_HEAD_RE.finditer(text_no_ids):
        _add(m.group(1))
    for m in _LIST_COLON_HEAD_RE.finditer(text_no_ids):
        _add(m.group(1))
    plain = text_no_ids.replace("**", "")
    for m in _CAP_SPAN_RE.finditer(plain):
        _add(m.group(0))
    return candidates


def _entity_in_trace(cand: str, allowed_norm_blob: str, allowed_norms: list[str]) -> bool:
    norm = _norm_text(cand)
    if not norm:
        return True
    words = norm.split()
    if all(w in _GENERIC_ENTITY_WORDS or w.isdigit() for w in words):
        return True

    variants = {norm}
    if norm.endswith("s") and len(norm) > 3:
        variants.add(norm[:-1])
    else:
        variants.add(norm + "s")
    for v in list(variants):
        if v.startswith("the ") and len(v) > 5:
            variants.add(v[4:])

    for v in variants:
        if f" {v} " in allowed_norm_blob:
            return True
        if len(v) >= 5 and any(v in s for s in allowed_norms):
            return True

    for w in words:
        for exp in _ACRONYM_MAP.get(w, ()):
            if exp in allowed_norm_blob:
                other_words = [ow for ow in words if ow != w]
                if all(ow in _GENERIC_ENTITY_WORDS or f" {ow} " in allowed_norm_blob for ow in other_words):
                    return True

    trimmed_words = list(words)
    while len(trimmed_words) > 1 and trimmed_words[0] in _GENERIC_ENTITY_WORDS:
        trimmed_words.pop(0)
        sub = " ".join(trimmed_words)
        if f" {sub} " in allowed_norm_blob or (len(sub) >= 5 and any(sub in s for s in allowed_norms)):
            return True

    for candidate_str in (cand, " ".join(trimmed_words)):
        if re.search(r"\s+(?:and|&)\s+", candidate_str, flags=re.I):
            parts = [p.strip() for p in re.split(r"\s+(?:and|&)\s+", candidate_str, flags=re.I) if p.strip()]
            if len(parts) >= 2:
                meaningful = [p for p in parts if not all(w in _GENERIC_ENTITY_WORDS or w.isdigit() for w in _norm_text(p).split())]
                if meaningful and all(len(p) >= 2 and _entity_in_trace(p, allowed_norm_blob, allowed_norms) for p in parts):
                    return True
    return False


def verify_answer_faithfulness(answer: str, trace_payload: Any, question: str) -> list[str]:
    """Verify answer faithfulness against the retrieved trace and question (spec §6.3).

    Rules enforced:
    1. **Numbers**: Every numeric value in ``answer`` (excluding numbers embedded inside valid
       paper/entity IDs, markdown ordered-list prefixes ``1. ``, and model/network tokens such as
       ``GPT-4``, ``CIFAR-100``, ``3D``, ``L0``/``L1``, ``N1``–``N4``) must match a number in
       ``trace_payload`` or ``question`` within ``max(0.01, 0.005 * abs(a))`` (also accepting
       percentage forms ``value * 100`` rounded to 1–2 decimals).
    2. **Bracketed and paper citations**:
       - Placeholder or truncated citations inside brackets (containing ``...``, ``…``, ``TBD``,
         ``TODO``, bare ``paper:``, or generic words like ``[citation]``/``[paper]``) are rejected.
       - Every bracketed or unbracketed ``paper:...`` / entity ID token must match the full ID
         pattern and appear verbatim in ``trace_payload`` (or ``question``).
    3. **Named entities**: Capitalized multi-word spans and list-item heads in ``answer`` are
       normalized and matched against strings in ``trace_payload`` and ``question`` (including
       singular/plural variants and explicit AI acronym expansions such as ``LLM`` ↔ ``large
       language model``). An explicit documented allowlist covers generic prose/metric/heading
       words (e.g. ``Key Findings``, ``Minimum Threshold``, ``AAAI``, ``IJCAI``) and contains no
       institution, researcher, method, task, or dataset names. Any unmatched entity is rejected.
    """
    errors: list[str] = []

    allowed_nums = _extract_allowed_numbers(trace_payload) | _extract_allowed_numbers(question)
    for val in _extract_answer_numbers(answer):
        if any(abs(val - a) <= max(0.01, 0.005 * abs(a)) for a in allowed_nums):
            continue
        errors.append(f"number {val:g} not in trace")

    trace_text = json.dumps(trace_payload, ensure_ascii=False)
    allowed_id_blob = trace_text + "\n" + question

    for bm in _BRACKET_RE.finditer(answer):
        inner = bm.group(1).strip()
        low = inner.lower()
        if "..." in inner or "…" in inner or low in _PLACEHOLDER_WORDS:
            errors.append(f"placeholder or truncated citation [{inner}]")
            continue
        if _ENTITY_PREFIX_RE.search(inner):
            tokens = [t.strip() for t in re.split(r"[,;]+", inner) if t.strip()]
            for tok in tokens:
                if _PAPER_ID_RE.fullmatch(tok):
                    if tok not in trace_text:
                        errors.append(f"cited paper {tok} not in trace")
                elif _ENTITY_ID_RE.fullmatch(tok):
                    if tok not in allowed_id_blob:
                        errors.append(f"cited entity {tok} not in trace")
                else:
                    errors.append(f"malformed or truncated citation token [{tok}]")

    for pid in sorted(set(_PAPER_ID_RE.findall(answer))):
        if pid not in trace_text:
            msg = f"cited paper {pid} not in trace"
            if msg not in errors:
                errors.append(msg)

    raw_strings: list[str] = [question]
    _collect_trace_strings(trace_payload, raw_strings)
    allowed_norms = [_norm_text(s) for s in raw_strings if isinstance(s, str) and s.strip()]
    allowed_norm_blob = " " + "  ".join(allowed_norms) + " "
    for cand in _extract_candidate_entities(answer):
        if not _entity_in_trace(cand, allowed_norm_blob, allowed_norms):
            errors.append(f"entity {cand!r} not in trace")

    return errors


_ANSWER_SYS = (
    "Answer the user question concisely using ONLY the retrieved graph trace below.\n"
    "Rules:\n"
    "- Every number you state MUST appear verbatim in the trace.\n"
    "- Mention ONLY organizations, researchers, methods, tasks, datasets, and topics present in the trace or question; NEVER invent entities.\n"
    "- Copy complete paper IDs verbatim from the trace's `paper_ids` field in brackets, e.g. [paper:aaai:2024:29823]. "
    "NEVER write placeholder or truncated citations such as [paper:...], [...], or ellipses inside brackets; if an item has no paper ID in the trace, omit the bracketed citation.\n"
    "- For share-growth questions, report BOTH paper counts (k of n papers) and shares, plus the minimum-paper threshold stated in the step note.\n"
    "- When a step shows top K of N deterministically ranked rows, state 'showing top K of N' cleanly; NEVER say the trace was truncated.\n"
    "- If the trace stopped on an empty step, clearly state that no matching records were found rather than guessing."
)


# rag-answer-v4 / rag-local-answer-v3 (2026-11-26, WORK-2026-11-26-001): separate citations from
# "papers in this result". Aggregate claims point to the trace step; a paper ID is cited only for a
# sentence about that specific paper. The qa-eval-v1 benchmark ran rag-answer-v3 / rag-local-answer-v2.
_ANSWER_SYS_V4 = (
    "Answer the user question concisely using ONLY the retrieved graph trace below.\n"
    "Rules:\n"
    "- Every number you state MUST appear verbatim in the trace.\n"
    "- Mention ONLY organizations, researchers, methods, tasks, datasets, and topics present in the trace or question; NEVER invent entities.\n"
    "- Aggregate claims (counts, shares, growth, rankings, co-occurrence, or any list computed over many papers) point to the trace step that computed them, written as [step N] with N the step number in the trace. "
    "Put [step N] at the end of each such sentence and after the introduction of each ranked or listed group, e.g. 'The organizations ranked by lift are [step 1]:'. Write each listed item as '- Name: the row's counts and metric values in words', keeping every count the rules below ask for. "
    "Write metric names in plain English (for example 'share change', 'lift', 'papers after 2022'); NEVER output raw snake_case field names like share_delta or post_gt_2022_share. "
    "NEVER attach paper IDs to aggregate claims: the papers listed with a step are example papers behind the count, not evidence for the sentence, and the interface lists them separately.\n"
    "- Cite a paper ID in brackets, copied verbatim (e.g. [paper:aaai:2024:29823]), ONLY when the sentence states something about that specific paper "
    "and the trace gives that paper as its own row or abstract excerpt. NEVER write placeholder or truncated citations such as [paper:...], [...], or ellipses inside brackets.\n"
    "- For share-growth questions, report BOTH paper counts (k of n papers) and shares, plus the minimum-paper threshold stated in the step note.\n"
    "- When a step shows top K of N deterministically ranked rows, state 'showing top K of N' cleanly; NEVER say the trace was truncated.\n"
    "- If the trace stopped on an empty step, clearly state that no matching records were found rather than guessing."
)

# rag-answer-v5 / rag-local-answer-v4 (2026-11-26, WORK-2026-11-26-003): summary-first answers for the
# redesigned Ask screen. Same evidence rules as v4; the answer leads with one plain sentence and the
# top 3-5 items, and leaves the full ranking to the interface's Table and Chart tabs. Shares are
# written as percentages (the faithfulness check accepts value x 100 rounded to 1-2 decimals).
# qa-eval-v1 stays frozen on rag-answer-v3 / rag-local-answer-v2.
_ANSWER_SYS_V5 = (
    "Answer the user question using ONLY the retrieved graph trace below. Write for a busy reader.\n"
    "Format:\n"
    "- Start with ONE plain sentence that answers the question directly, naming the top result, and end it with [step N] for the step that computed it.\n"
    "- If the answer is a ranking or a list, then give ONLY the top 3 to 5 items as bullets '- Name: the row's counts and metric values in words'. "
    "If the step has more rows than you listed, finish with one sentence: 'The full ranking of K is in the table.' where K is the step's shown_row_count.\n"
    "- Otherwise answer in two to four short sentences. No headings, no bold, no closing summary.\n"
    "Rules:\n"
    "- Every number you state MUST come from the trace. Write shares and share changes as percentages with one decimal "
    "(a share of 0.0488 is 4.9%; a share change of 0.0488 is +4.9 points); write a growth rate such as cagr 0.9146 as 91.5% a year; write lift or specialisation as 3.5 times.\n"
    "- Mention ONLY organizations, researchers, methods, tasks, datasets, and topics present in the trace or question; NEVER invent entities. "
    "Use the names as written in the trace; NEVER write internal identifiers such as organization:I123, method:Q42, N1:87, L0:122 or research:L1:4.\n"
    "- Aggregate claims (counts, shares, growth, rankings, co-occurrence, or any list computed over many papers) point to the trace step that computed them, written as [step N] at the end of the sentence or after the sentence introducing a list. "
    "Write metric names in plain English (for example 'share change', 'specialisation', 'papers after 2022'); NEVER output raw snake_case field names. "
    "NEVER attach paper IDs to aggregate claims.\n"
    "- Cite a paper ID in brackets, copied verbatim (e.g. [paper:aaai:2024:29823]), ONLY when the sentence states something about that specific paper "
    "and the trace gives that paper as its own row or abstract excerpt. NEVER write placeholder or truncated citations.\n"
    "- For share-growth questions, give BOTH paper counts (k of n papers) and shares for each listed item, and state the minimum-paper threshold from the step note once.\n"
    "- If the trace stopped on an empty step, say plainly that no matching records were found rather than guessing."
)

# rag-local-answer-v4: local search packs context sections, not numbered steps, so the summary-first
# local prompt asks for no [step N] references.
_LOCAL_ANSWER_SYS_V5 = (
    "Answer the user question using ONLY the retrieved graph context below. Write for a busy reader.\n"
    "Format:\n"
    "- Start with ONE plain sentence that answers the question directly.\n"
    "- Then add two to four short sentences with the most useful supporting facts (counts, related methods, tasks, datasets, groups). No headings, no bold, no bullet lists, no closing summary.\n"
    "Rules:\n"
    "- Every number you state MUST come from the context. Write shares as percentages with one decimal.\n"
    "- Mention ONLY organizations, researchers, methods, tasks, datasets, topics and communities present in the context or question; NEVER invent entities. "
    "Use names as written; NEVER write internal identifiers such as N1:42, N2:3, L0:122 or research:L1:4. Refer to a community by what it focuses on.\n"
    "- Do NOT write [step N] references: this context has no numbered steps.\n"
    "- Cite a paper ID in brackets, copied verbatim (e.g. [paper:aaai:2024:29823]), ONLY when the sentence states something about that specific paper "
    "and the context gives that paper as its own row or abstract excerpt. NEVER write placeholder or truncated citations.\n"
    "- If the context has nothing relevant, say plainly that no matching records were found rather than guessing."
)

# rag-answer-v6 / rag-local-answer-v5 (2026-11-29, D046): the model writes only community and
# GraphRAG prose (counts, rankings, lists and paths are formatted from the rows), in the
# language of the question.
_LANGUAGE_NAMES = {"en": "English", "vi": "Vietnamese"}
_ANSWER_SYS_V6 = _ANSWER_SYS_V5 + (
    "\n- Write the answer in the language named under 'Answer language'. Keep entity names and paper titles exactly as written in the trace."
)
_LOCAL_ANSWER_SYS_V6 = _LOCAL_ANSWER_SYS_V5 + (
    "\n- Write the answer in the language named under 'Answer language'. Keep entity names and paper titles exactly as written in the context."
)

_ANSWER_SYSTEMS: dict[str, str] = {
    "rag-answer-v3": _ANSWER_SYS,
    "rag-local-answer-v2": _ANSWER_SYS,
    "rag-answer-v4": _ANSWER_SYS_V4,
    "rag-local-answer-v3": _ANSWER_SYS_V4,
    "rag-answer-v5": _ANSWER_SYS_V5,
    "rag-local-answer-v4": _LOCAL_ANSWER_SYS_V5,
    "rag-answer-v6": _ANSWER_SYS_V6,
    "rag-local-answer-v5": _LOCAL_ANSWER_SYS_V6,
}
CURRENT_ANSWER_PROMPT = "rag-answer-v6"
CURRENT_LOCAL_ANSWER_PROMPT = "rag-local-answer-v5"
_STEP_REF_PROMPTS = frozenset({
    "rag-answer-v4", "rag-local-answer-v3", "rag-answer-v5", "rag-local-answer-v4",
    "rag-answer-v6", "rag-local-answer-v5",
})

_STEP_REF_RE = re.compile(r"\[\s*steps?\s+(\d+)(?:\s*(?:,|and|&|-|–)\s*(\d+))*\s*\]", re.I)
_STEP_NUM_RE = re.compile(r"\d+")


def _step_numbers(trace_payload: Any) -> set[int]:
    steps = trace_payload.get("steps") if isinstance(trace_payload, dict) else None
    out: set[int] = set()
    for idx, st in enumerate(steps or [], start=1):
        try:
            out.add(int(st.get("step", idx)))
        except (TypeError, ValueError):
            out.add(idx)
    return out or {1}


def check_step_references(answer: str, trace_payload: Any) -> list[str]:
    """Every [step N] reference must name a step that exists in the trace."""
    valid = _step_numbers(trace_payload)
    errors: list[str] = []
    for m in _STEP_REF_RE.finditer(answer):
        for num in _STEP_NUM_RE.findall(m.group(0)):
            if int(num) not in valid:
                errors.append(f"step reference {num} not in trace")
    return errors


def _direct_paper_ids_for_step(step: dict[str, Any]) -> set[str]:
    """Paper IDs that a step returns as their own rows (the step is *about* those papers)."""
    direct: set[str] = set()
    for row in step.get("rows") or []:
        if not isinstance(row, dict):
            continue
        for key in ("id", "paper_id"):
            val = row.get(key)
            if isinstance(val, str) and _PAPER_ID_RE.fullmatch(val):
                direct.add(val)
    return direct


_CHUNK_LINE_RE = re.compile(r"(?m)^- \[(paper:(?:aaai|ijcai):\d{4}:[A-Za-z0-9_.-]*[A-Za-z0-9_-])\]")


def chunk_paper_ids(context: str) -> set[str]:
    """Paper IDs whose abstract sentence was packed into a local-search context."""
    return set(_CHUNK_LINE_RE.findall(context or ""))


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for m in re.finditer(r"(?<=[.!?])\s+|\n+", text):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def label_answer_evidence(
    answer: str,
    steps: list[dict[str, Any]],
    *,
    extra_direct: dict[int, set[str]] | None = None,
) -> dict[str, Any]:
    """Separate citations from papers in the result (2026-11-26 product change).

    - ``citations``: a paper ID written next to a sentence, where the trace returns that paper as its
      own row (``papers`` tool) or as an abstract excerpt (local search). Only these are shown as
      citations.
    - ``result_papers``: per step, the example papers behind a count or list.
    - Inline paper IDs attached to aggregate claims are moved out of the sentence: the bracket is
      rewritten to the ``[step N]`` that produced the papers, and the papers stay listed under
      ``result_papers``.
    """
    direct_by_step: dict[int, set[str]] = {}
    step_of_pid: dict[str, int] = {}
    result_papers: list[dict[str, Any]] = []
    for idx, st in enumerate(steps or [], start=1):
        try:
            sno = int(st.get("step", idx))
        except (TypeError, ValueError):
            sno = idx
        direct = _direct_paper_ids_for_step(st) | set((extra_direct or {}).get(sno, set()))
        direct_by_step[sno] = direct
        pids = list(dict.fromkeys(st.get("paper_ids") or []))
        for row in st.get("rows") or []:
            if isinstance(row, dict):
                for pid in row.get("paper_ids") or []:
                    if isinstance(pid, str) and pid not in pids:
                        pids.append(pid)
        for pid in pids + sorted(direct):
            step_of_pid.setdefault(pid, sno)
        if pids:
            result_papers.append({
                "step": sno,
                "tool": st.get("tool"),
                "role": "papers_in_result",
                "paper_ids": pids,
            })
    all_direct = {pid for d in direct_by_step.values() for pid in d}

    moved: list[dict[str, Any]] = []

    def _rewrite(m: re.Match[str]) -> str:
        inner = m.group(1)
        tokens = [t.strip() for t in re.split(r"[,;]+", inner) if t.strip()]
        if not tokens or not any(_PAPER_ID_RE.fullmatch(t) for t in tokens):
            return m.group(0)
        keep: list[str] = []
        step_refs: list[int] = []
        for tok in tokens:
            if _PAPER_ID_RE.fullmatch(tok) and tok not in all_direct:
                sno = step_of_pid.get(tok)
                moved.append({"paper_id": tok, "step": sno})
                if sno is not None and sno not in step_refs:
                    step_refs.append(sno)
            else:
                keep.append(tok)
        parts: list[str] = []
        if keep:
            parts.append(f"[{', '.join(keep)}]")
        if step_refs:
            parts.append(f"[step {', '.join(str(n) for n in sorted(step_refs))}]")
        return " ".join(parts)

    rewritten = _BRACKET_RE.sub(_rewrite, answer)
    # Collapse repeated identical step references produced by adjacent brackets.
    rewritten = re.sub(r"(\[step [0-9, ]+\])(?:\s*\1)+", r"\1", rewritten)
    rewritten = re.sub(r"[ \t]+([.,;:])", r"\1", rewritten)
    rewritten = re.sub(r"[ \t]{2,}", " ", rewritten)

    citations: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for a, b in _sentence_spans(rewritten):
        sentence = rewritten[a:b].strip()
        for pid in _PAPER_ID_RE.findall(sentence):
            if pid in all_direct and (pid, a) not in seen:
                seen.add((pid, a))
                citations.append({"paper_id": pid, "step": step_of_pid.get(pid), "sentence": sentence})
    return {
        "answer": rewritten,
        "citations": citations,
        "result_papers": result_papers,
        "moved_inline_paper_ids": moved,
        "labelling_version": "evidence-labels-v1",
    }


# Entity IDs only. Community labels such as "N1:87" are how community reports name themselves.
_INTERNAL_ID_RE = re.compile(r"\b(?:method|task|dataset|organization|researcher|topic):[QAIT]\d+\b")
_ROW_NAME_KEYS = ("name", "entity_name", "neighbor_name", "label", "title")
_LIST_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)$")


def check_internal_ids(answer: str, question: str) -> list[str]:
    """A reader cannot tell one graph ID from another, so a swapped ID would look checked."""
    found = {m for m in _INTERNAL_ID_RE.findall(answer) if m not in question}
    return [f"internal identifier {m} written instead of a name" for m in sorted(found)]


def check_row_correspondence(answer: str, steps: list[dict[str, Any]], question: str) -> list[str]:
    """In a list line that names one result row, every number must belong to that row.

    The number check alone passes a value copied from another row. Totals and thresholds stated
    by a step are allowed on any line.
    """
    rows: dict[str, list[dict[str, Any]]] = {}
    shared: list[Any] = [question]
    for step in steps or []:
        shared += [step.get("note"), step.get("total_count"), step.get("population_papers"), step.get("args")]
        for row in step.get("rows") or []:
            if not isinstance(row, dict):
                continue
            name = next((row[k] for k in _ROW_NAME_KEYS if isinstance(row.get(k), str) and len(row[k]) > 2), None)
            if name:
                rows.setdefault(_norm_text(name), []).append(row)
    common = _extract_allowed_numbers(shared)
    errors: list[str] = []
    for line in answer.split("\n"):
        item = _LIST_LINE_RE.match(line)
        if not item:
            continue
        text = f" {_norm_text(item.group(1))} "
        named = [n for n in rows if f" {n} " in text]
        # A name contained in a longer matched name is not a second mention.
        named = [n for n in named if not any(n != other and n in other for other in named)]
        if len(named) != 1:
            continue
        own = _extract_allowed_numbers(rows[named[0]]) | common
        for value in _extract_answer_numbers(_STEP_REF_RE.sub(" ", item.group(1))):
            if not any(abs(value - a) <= max(0.01, 0.005 * abs(a)) for a in own):
                errors.append(f"number {value:g} does not belong to the row it is written next to")
    return errors


_NOISY_ROW_KEYS = frozenset({
    "edge_id",
    "source_id",
    "target_id",
    "center_id",
    "evidence_ids",
    "support_paper_ids",
    "fractional_weight",
    "evidence_kind",
})


_HUMANIZED_KEY_LABELS: dict[str, str] = {
    "share_delta": "share change",
    "pre_papers": "papers before cutoff",
    "post_papers": "papers after cutoff",
    "ppr_score": "personalized PageRank",
    "global_pagerank": "global PageRank",
    "subject_papers": "subject papers",
    "total_papers": "total papers",
    "support_count": "shared papers",
    "cagr_of_share_2021_2025": "annual share growth (CAGR 2021-2025)",
    "slope_of_share": "share trend slope",
    "slope_p_value": "trend p-value",
    "base_window_papers": "base-period papers",
    "recent_window_papers": "recent-period papers",
    "in_corpus_citations": "in-corpus citations",
    "share_of_group": "share of group papers",
    "first_active_year": "first active year",
    "group_key": "group",
    "entity_name": "name",
    "neighbor_name": "neighbor",
    "neighbor_label": "neighbor type",
    "neighbor_id": "neighbor ID",
    "entity_id": "entity ID",
}


def _strip_noisy_row_keys(row: Any) -> Any:
    if not isinstance(row, dict):
        return row
    out: dict[str, Any] = {}
    for k, v in row.items():
        if k in _NOISY_ROW_KEYS:
            continue
        m_pre = re.fullmatch(r"pre_le_(\d{4})_(subject_papers|total_papers|share)", k)
        m_post = re.fullmatch(r"post_gt_(\d{4})_(subject_papers|total_papers|share)", k)
        if m_pre:
            label = f"{m_pre.group(2).replace('_', ' ')} (through {m_pre.group(1)})"
        elif m_post:
            label = f"{m_post.group(2).replace('_', ' ')} (after {m_post.group(1)})"
        else:
            label = _HUMANIZED_KEY_LABELS.get(k, k)
        out[label] = v
    return out


def _compact_trace_for_prompt(
    trace_payload: Any,
    *,
    max_rows: int = 15,
    max_chars: int = 10500,
) -> Any:
    """Keep deterministically ranked top rows per step intact within prompt budget.

    Strips verbose internal edge metadata keys and, when multi-step JSON still exceeds
    ``max_chars``, trims earlier intermediate steps before reducing the final step so
    the LLM always receives valid JSON with the final step prioritized.
    """
    if not isinstance(trace_payload, dict) or "steps" not in trace_payload:
        return trace_payload
    raw_steps = list(trace_payload.get("steps") or [])
    n_steps = len(raw_steps)

    def _build(
        early_rows: int,
        early_pids: int,
        final_rows: int,
        final_pids: int,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, st in enumerate(raw_steps):
            rows = [_strip_noisy_row_keys(r) for r in (st.get("rows") or [])]
            total_n = int(st.get("row_count", len(rows)))
            is_last = idx == n_steps - 1
            row_cap = final_rows if is_last else min(max_rows, early_rows)
            pid_cap = final_pids if is_last else early_pids
            shown_rows = rows[:row_cap]
            out.append({
                "step": st.get("step"),
                "tool": st.get("tool"),
                "total_row_count": total_n,
                "shown_row_count": len(shown_rows),
                "ranking_note": (
                    f"Showing top {len(shown_rows)} of {total_n} deterministically ranked rows."
                    if total_n > len(shown_rows)
                    else f"All {len(shown_rows)} rows shown."
                ),
                "note": st.get("note", ""),
                "rows": shown_rows,
                "paper_ids": list(st.get("paper_ids") or [])[:pid_cap],
            })
        return out

    compacted = _build(max_rows, 25, max_rows, 25)
    if len(json.dumps({"steps": compacted}, ensure_ascii=False, separators=(",", ":"))) <= max_chars:
        return {"steps": compacted}

    for early_rows, early_pids in ((5, 5), (2, 3), (0, 2)):
        compacted = _build(early_rows, early_pids, max_rows, 25)
        if len(json.dumps({"steps": compacted}, ensure_ascii=False, separators=(",", ":"))) <= max_chars:
            return {"steps": compacted}

    for final_rows in range(max_rows - 1, -1, -1):
        compacted = _build(0, 2, final_rows, min(15, 25))
        if len(json.dumps({"steps": compacted}, ensure_ascii=False, separators=(",", ":"))) <= max_chars:
            return {"steps": compacted}
    return {"steps": _build(0, 0, 0, 5)}


def compose_grounded_answer(
    question: str,
    trace_payload: Any,
    llm: LLMClient,
    *,
    prompt_version: str = "rag-answer-v3",
    max_rows_in_prompt: int = 15,
    language: str | None = None,
    extra_checks: Callable[[str], list[str]] | None = None,
) -> dict[str, Any]:
    """Compose an answer from the trace with automatic faithfulness check + 1 retry."""
    prompt_trace = _compact_trace_for_prompt(trace_payload, max_rows=max_rows_in_prompt)
    trace_json = json.dumps(prompt_trace, ensure_ascii=False, separators=(",", ":"))

    last_errs: list[str] = []
    for attempt in (0, 1):
        pv = prompt_version if attempt == 0 else f"{prompt_version}-retry"
        user_msg = f"Question: {question}\n\nTrace:\n{trace_json}"
        if language:
            user_msg = f"Answer language: {_LANGUAGE_NAMES.get(language, 'English')}\n{user_msg}"
        if attempt == 1:
            user_msg += (
                f"\n\nYour previous answer failed faithfulness checks ({'; '.join(last_errs)}). "
                "Rewrite using ONLY exact numbers, entity names, and verbatim paper IDs present in the trace (no [paper:...] placeholders)."
            )
        try:
            system = _ANSWER_SYSTEMS.get(prompt_version, _ANSWER_SYS)
            res = llm.complete(prompt_version=pv, system=system, user=user_msg, max_tokens=700)
            ans = res.content.strip()
        except LLMError as exc:
            last_errs = [str(exc)]
            continue
        errs = verify_answer_faithfulness(ans, trace_payload, question)
        if prompt_version in _STEP_REF_PROMPTS:
            errs += check_step_references(ans, prompt_trace)
        if extra_checks is not None:
            errs += extra_checks(ans)
        if not errs:
            return {
                "answer": ans,
                "faithfulness_passed": True,
                "faithfulness_errors": [],
                "attempts": attempt + 1,
                "ai_generated_label": "AI-generated from graph data",
            }
        last_errs = errs

    return {
        "answer": "Could not compose a faithful answer from the retrieved graph trace; inspect the step tables below.",
        "faithfulness_passed": False,
        "faithfulness_errors": last_errs,
        "attempts": 2,
        "ai_generated_label": "AI-generated from graph data",
    }


def _label_fields(labels: dict[str, Any]) -> dict[str, Any]:
    return {
        "citations": labels["citations"],
        "result_papers": labels["result_papers"],
        "moved_inline_paper_ids": labels["moved_inline_paper_ids"],
        "evidence_labelling": labels["labelling_version"],
    }


def _citations_event(paper_ids: list[str], labels: dict[str, Any]) -> dict[str, Any]:
    """SSE payload: ``paper_ids`` (all papers touched, kept for older clients), direct citations and
    the per-step papers in the result."""
    return {
        "paper_ids": list(paper_ids or []),
        "citations": labels["citations"],
        "result_papers": labels["result_papers"],
        "evidence_labelling": labels["labelling_version"],
    }


def _emit_answer_tokens(answer_text: str) -> Iterator[dict[str, Any]]:
    words = answer_text.split(" ")
    for i in range(0, len(words), 6):
        chunk = (" " if i > 0 else "") + " ".join(words[i:i + 6])
        yield {"event": "token", "data": {"text": chunk}}


def run_ask(
    question: str,
    *,
    toolset: RAGToolset,
    llm: LLMClient,
    mode: str = "auto",
    resolved_overrides: dict[str, str] | None = None,
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json"),
    known_entities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run parse -> link -> route -> plan/retrieve -> execute -> grounded answer."""
    final_result: dict[str, Any] = {}
    for ev in stream_ask(
        question,
        toolset=toolset,
        llm=llm,
        mode=mode,
        resolved_overrides=resolved_overrides,
        vector_store=vector_store,
        embed_fn=embed_fn,
        reports_path=reports_path,
        known_entities=known_entities,
    ):
        if ev.get("event") == "done":
            final_result = ev["data"]
    return final_result


_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "ambiguous": "Several researchers match that name. Choose the one you mean.",
        "not_found": "Nothing in the graph is named {names}. Check the spelling or use the full name. The graph covers AAAI and IJCAI papers from 2021 to 2025.",
        "not_planned": "I could not turn this question into a query that answers it as asked, so I did not run a different one. "
                       "Say what to count, rank, compare or connect, for example 'Which organizations have the most papers in 2024?' or 'How are two named organizations connected?'",
        "no_summary": "I could not write a summary that passed the checks against the graph, so here is what was retrieved.",
        "reports": "The closest community reports:",
        "report_line": "{title} ({papers} papers)",
        "matches": "The closest matches in the graph:",
        "community": "Community {cid} has {size} members.",
        "papers": "{count} related papers are listed with this answer.",
    },
    "vi": {
        "ambiguous": "Có nhiều nhà nghiên cứu trùng tên này. Hãy chọn đúng người bạn muốn hỏi.",
        "not_found": "Không có thực thể nào trong đồ thị mang tên {names}. Hãy kiểm tra chính tả hoặc dùng tên đầy đủ. Đồ thị gồm các bài AAAI và IJCAI từ 2021 đến 2025.",
        "not_planned": "Tôi chưa chuyển được câu hỏi này thành một truy vấn trả lời đúng điều được hỏi, nên không chạy một truy vấn khác thay thế. "
                       "Hãy nói rõ cần đếm, xếp hạng, so sánh hay liên kết điều gì, ví dụ 'Tổ chức nào có nhiều bài báo nhất năm 2024?'.",
        "no_summary": "Tôi không viết được bản tóm tắt vượt qua bước kiểm tra với đồ thị, nên dưới đây là những gì đã truy xuất.",
        "reports": "Các báo cáo cộng đồng gần nhất:",
        "report_line": "{title} ({papers} bài báo)",
        "matches": "Những kết quả khớp nhất trong đồ thị:",
        "community": "Cộng đồng {cid} có {size} thành viên.",
        "papers": "Có {count} bài báo liên quan được liệt kê kèm câu trả lời.",
    },
}


def _message(language: str, key: str, **values: Any) -> str:
    return _MESSAGES.get(language, _MESSAGES["en"])[key].format(**values)


def _entity_names(toolset: RAGToolset, steps: list[dict[str, Any]], linked: list[dict[str, Any]]) -> dict[str, str]:
    """Names for every ID the steps' arguments mention."""
    names = {str(x["id"]): str(x.get("name") or x.get("text")) for x in linked if x.get("id")}
    wanted: list[str] = []
    for step in steps:
        args = step.get("args") or {}
        values: list[Any] = [args.get(k) for k in ("node_id", "source_id", "target_id", "scope")]
        entity_ids = args.get("entity_ids")
        values += [entity_ids] if isinstance(entity_ids, str) else list(entity_ids or [])
        values += [v for k, v in (args.get("filters") or {}).items() if k.endswith("_id")]
        for value in values:
            for item in (value if isinstance(value, list) else [value])[:5]:
                if isinstance(item, str) and ":" in item and item not in names and not item.startswith("paper:"):
                    wanted.append(item)
    if wanted:
        for node in toolset.backend.get_nodes_by_ids(list(dict.fromkeys(wanted))):
            names[str(node["id"])] = str(node.get("name") or node["id"])
    return names


def _retrieved_fallback(language: str, steps: list[dict[str, Any]]) -> str:
    """What was retrieved, in place of prose that failed its checks."""
    lines = [_message(language, "no_summary")]
    for step in steps:
        if step.get("empty"):
            continue
        number = step.get("step")
        if step.get("result_kind") == "report":
            for row in (step.get("rows") or [])[:3]:
                if row.get("title"):
                    lines.append("- " + _message(language, "report_line", title=row["title"], papers=row.get("paper_count", "?")) + f" [step {number}]")
        elif step.get("result_kind") == "community":
            for row in (step.get("rows") or [])[:2]:
                cid = row.get("title") or row.get("community_id") or row.get("id")
                if cid and row.get("size") is not None:
                    lines.append(_message(language, "community", cid=cid, size=row["size"]) + f" [step {number}]")
    return "\n".join(lines)


def _outcome_of(exec_res: dict[str, Any]) -> str:
    reason = exec_res.get("stopped_reason")
    return {
        None: "answered", "partial": "partial", "empty_step": "empty",
        "unsupported": "unsupported", "tool_error": "error",
    }.get(reason, "partial")


def _final_payload(
    *, question: str, mode: str, parsed: dict[str, Any], linked: list[dict[str, Any]],
    answer: str, plan: list[dict[str, Any]], steps: list[dict[str, Any]], outcome: str,
    answer_source: str, checks: list[str], paper_ids: list[str], nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]], labels: dict[str, Any], stopped_reason: str | None = None,
    stopped_at_step: int | None = None, ai_label: str | None = None,
) -> dict[str, Any]:
    return {
        "status": "ok",
        "question": question,
        "mode": mode,
        "parsed": parsed,
        "linked": linked,
        "plan": plan,
        "steps": steps,
        "stopped_reason": stopped_reason,
        "stopped_at_step": stopped_at_step,
        "outcome": outcome,
        "language": parsed.get("language") or "en",
        "answer": answer,
        # "results": formatted from query rows; "model": model prose that passed the checks;
        # "fallback": what was retrieved, because the model's prose did not pass them.
        "answer_source": answer_source,
        "faithfulness_passed": not checks,
        "faithfulness_errors": checks,
        "subgraph_nodes": nodes,
        "subgraph_edges": edges,
        "paper_ids": paper_ids,
        **_label_fields(labels),
        "ai_generated_label": ai_label or (
            "AI-generated from graph data" if answer_source == "model" else "Written from graph query results"
        ),
    }


def _disambiguation_result(
    question: str, parsed: dict[str, Any], linked: list[dict[str, Any]], disambiguation: list[dict[str, Any]],
    steps: list[dict[str, Any]],
) -> dict[str, Any]:
    language = parsed.get("language") or "en"
    return {
        "status": "needs_disambiguation",
        "outcome": "ambiguous",
        "question": question,
        "language": language,
        "parsed": parsed,
        "linked": linked,
        "disambiguation": disambiguation,
        "answer": _message(language, "ambiguous"),
        "answer_source": "results",
        "faithfulness_passed": True,
        "faithfulness_errors": [],
        "steps": steps,
        "subgraph_nodes": [],
        "subgraph_edges": [],
        "paper_ids": [],
        "ai_generated_label": "Written from graph query results",
    }


def stream_ask(
    question: str,
    *,
    toolset: RAGToolset,
    llm: LLMClient,
    mode: str = "auto",
    resolved_overrides: dict[str, str] | None = None,
    vector_store: SQLiteVectorStore | None = None,
    embed_fn: Callable[[str], np.ndarray] | None = None,
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json"),
    answer_prompt_version: str = CURRENT_ANSWER_PROMPT,
    local_answer_prompt_version: str = CURRENT_LOCAL_ANSWER_PROMPT,
    known_entities: list[dict[str, Any]] | None = None,
) -> Iterator[dict[str, Any]]:
    """Stream SSE-friendly stage events progressively as work happens.

    Sequence: ``stage(parsing)`` -> ``parsed`` (with linked entities) ->
    [``disambiguate`` + ``done`` if ambiguous] ->
    ``stage(planning)`` -> ``plan`` -> per-step ``step`` + ``subgraph`` ->
    ``stage(synthesizing)`` (only when the model writes) -> ``token`` chunks -> ``citations`` -> ``done``.

    ``known_entities`` are entities earlier answers in the conversation already identified.
    """
    yield {"event": "stage", "data": {"stage": "parsing", "mode": mode}}
    parsed = parse_question(question, llm)
    link_res = link_entities(
        parsed, toolset, resolved_overrides=resolved_overrides, question=question, known_entities=known_entities
    )
    language = parsed.get("language") or "en"
    linked = link_res["linked"]
    yield {
        "event": "parsed",
        "data": {"parsed": parsed, "linked": linked},
    }

    if link_res["needs_disambiguation"]:
        res = _disambiguation_result(question, parsed, linked, link_res["disambiguation"], [])
        yield {"event": "disambiguate", "data": res}
        yield {"event": "done", "data": res}
        return

    chosen_mode = route_mode(question, mode, parsed, linked)

    if chosen_mode == "global":
        yield {"event": "stage", "data": {"stage": "global_map_reduce", "mode": "global"}}
        g_res = global_search(
            question, llm=llm, reports_path=reports_path, vector_store=vector_store, embed_fn=embed_fn, language=language
        )
        stats = g_res.get("map_stats") or {}
        if stats.get("batches") and not stats.get("succeeded"):
            raise LLMError("request failed: no part of the community summary could be generated")
        step = {
            "step": 1,
            "tool": "community_report",
            "purpose": "global map-reduce",
            "status": "ok",
            "empty": False,
            "row_count": len(g_res["points"]),
            "rows": g_res["points"],
            "source_kind": "global_search",
            "result_kind": "findings",
            "note": f"Synthesized over {len(g_res['reports_used'])} community reports.",
            "paper_ids": g_res["paper_ids"],
            "evidence_ids": [],
        }
        errs = verify_answer_faithfulness(g_res["answer"], g_res["points"], question)
        errs += check_internal_ids(g_res["answer"], question)
        text, source = g_res["answer"], "model"
        if errs or text.startswith("Global synthesis failed"):
            reports = []
            for cid in g_res.get("reports_used", [])[:5]:
                found = toolset.community_report(cid)
                if not found.empty:
                    row = found.rows[0]
                    reports.append("- " + _message(language, "report_line", title=row.get("title"), papers=row.get("paper_count", "?")) + " [step 1]")
            text = "\n".join([_message(language, "no_summary"), _message(language, "reports"), *reports])
            source = "fallback"
        labels = label_answer_evidence(text, [step])
        yield {"event": "step", "data": step}
        yield {"event": "subgraph", "data": {"nodes": [], "edges": []}}
        yield from _emit_answer_tokens(labels["answer"])
        yield {"event": "citations", "data": _citations_event(g_res["paper_ids"], labels)}
        yield {"event": "done", "data": _final_payload(
            question=question, mode="global", parsed=parsed, linked=linked, answer=labels["answer"], plan=[],
            steps=[step], outcome="answered" if source == "model" else "partial", answer_source=source,
            checks=errs if source == "model" else [], paper_ids=g_res["paper_ids"], nodes=[], edges=[], labels=labels,
        )}
        return

    if chosen_mode == "local" and vector_store is not None and embed_fn is not None:
        yield {"event": "stage", "data": {"stage": "local_retrieve", "mode": "local"}}
        l_res = local_search(question, toolset=toolset, vector_store=vector_store, embed_fn=embed_fn)
        step = {
            "step": 1,
            "tool": "local_search",
            "purpose": "entity-centric neighborhood + chunks",
            "status": "ok",
            "empty": False,
            "row_count": len(l_res["paper_ids"]),
            "rows": [{"section": s} for s in l_res["sections_used"]],
            "source_kind": "local_search",
            "result_kind": "context",
            "note": f"Packed {len(l_res['sections_used'])} context sections.",
            "paper_ids": l_res["paper_ids"],
            "evidence_ids": [],
        }
        yield {"event": "step", "data": step}
        yield {"event": "subgraph", "data": {"nodes": l_res["subgraph_nodes"], "edges": l_res["subgraph_edges"]}}
        yield {"event": "stage", "data": {"stage": "synthesizing", "mode": "local"}}
        composed = compose_grounded_answer(
            question, l_res, llm, prompt_version=local_answer_prompt_version, language=language,
            extra_checks=lambda text: check_internal_ids(text, question),
        )
        text, source = composed["answer"], "model"
        if not composed["faithfulness_passed"]:
            names = [n["name"] for n in l_res["subgraph_nodes"][:8] if n.get("name")]
            lines = [_message(language, "no_summary")]
            if names:
                lines += [_message(language, "matches"), *[f"- {name}" for name in names]]
            lines.append(_message(language, "papers", count=len(l_res["paper_ids"])))
            text, source = "\n".join(lines), "fallback"
        labels = label_answer_evidence(text, [step], extra_direct={1: chunk_paper_ids(l_res.get("context", ""))})
        yield from _emit_answer_tokens(labels["answer"])
        yield {"event": "citations", "data": _citations_event(l_res["paper_ids"], labels)}
        yield {"event": "done", "data": _final_payload(
            question=question, mode="local", parsed=parsed, linked=linked, answer=labels["answer"], plan=[],
            steps=[step], outcome="answered" if source == "model" else "partial", answer_source=source,
            checks=composed["faithfulness_errors"] if source == "model" else [], paper_ids=l_res["paper_ids"],
            nodes=l_res["subgraph_nodes"], edges=l_res["subgraph_edges"], labels=labels,
        )}
        return

    yield {"event": "stage", "data": {"stage": "planning", "mode": chosen_mode}}
    planned = plan_question(question, parsed, linked, llm)
    plan = planned["steps"]
    yield {"event": "plan", "data": {"mode": chosen_mode, "plan": plan, "linked": linked, "plan_source": planned["source"]}}

    if not plan:
        if planned.get("model_unavailable"):
            raise LLMError("request failed: the model could not plan this question")
        not_found = planned.get("not_found") or []
        if not_found:
            text = _message(language, "not_found", names=", ".join(f"'{n}'" for n in not_found))
        else:
            text = _message(language, "not_planned")
        labels = label_answer_evidence(text, [])
        yield from _emit_answer_tokens(text)
        yield {"event": "citations", "data": _citations_event([], labels)}
        yield {"event": "done", "data": _final_payload(
            question=question, mode=chosen_mode, parsed=parsed, linked=linked, answer=text, plan=[], steps=[],
            outcome="not_found" if not_found else "unsupported", answer_source="results", checks=[],
            paper_ids=[], nodes=[], edges=[], labels=labels,
        )}
        return

    exec_res: dict[str, Any] = {
        "steps": [],
        "stopped_reason": None,
        "stopped_at_step": None,
        "ambiguity": None,
        "subgraph_nodes": [],
        "subgraph_edges": [],
        "paper_ids": [],
        "evidence_ids": [],
    }
    for inc in iter_execute_plan(plan, toolset, linked=linked):
        exec_res = {k: v for k, v in inc.items() if k != "step"}
        yield {"event": "step", "data": inc["step"]}
        yield {"event": "subgraph", "data": {"nodes": inc["subgraph_nodes"], "edges": inc["subgraph_edges"]}}
    steps = exec_res["steps"]
    outcome = _outcome_of(exec_res)

    ambiguity = exec_res.get("ambiguity")
    nothing_else = not any(s.get("status") == "ok" and s.get("result_kind") != "entity" for s in steps)
    if ambiguity and nothing_else:
        res = _disambiguation_result(question, parsed, linked, [ambiguity], steps)
        yield {"event": "disambiguate", "data": res}
        yield {"event": "done", "data": res}
        return

    ai_label: str | None = None
    text = compose_from_results(
        steps, parsed, names=_entity_names(toolset, steps, linked), language=language
    )
    source, checks = "results", []
    if text is None:
        usable = [s for s in steps if s.get("status", "ok") == "ok" and not s.get("empty")]
        yield {"event": "stage", "data": {"stage": "synthesizing", "mode": chosen_mode}}
        composed = compose_grounded_answer(
            question,
            {"steps": [{k: s.get(k) for k in ("step", "tool", "row_count", "rows", "note", "paper_ids")} for s in usable]},
            llm,
            prompt_version=answer_prompt_version,
            language=language,
            extra_checks=lambda answer: check_internal_ids(answer, question)
            + check_row_correspondence(answer, usable, question),
        )
        if composed["faithfulness_passed"]:
            text, source, ai_label = composed["answer"], "model", composed["ai_generated_label"]
        else:
            text, source = _retrieved_fallback(language, usable), "fallback"

    labels = label_answer_evidence(text, steps)
    yield from _emit_answer_tokens(labels["answer"])
    yield {"event": "citations", "data": _citations_event(exec_res["paper_ids"], labels)}
    yield {"event": "done", "data": _final_payload(
        question=question, mode=chosen_mode, parsed=parsed, linked=linked, answer=labels["answer"], plan=plan,
        steps=steps, outcome=outcome, answer_source=source, checks=checks,
        paper_ids=exec_res["paper_ids"], nodes=exec_res["subgraph_nodes"], edges=exec_res["subgraph_edges"],
        labels=labels, stopped_reason=exec_res["stopped_reason"], stopped_at_step=exec_res["stopped_at_step"],
        ai_label=ai_label,
    )}
