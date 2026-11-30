"""The grounding checks and local-search writer that ``qa-eval-v1`` ran, kept for that benchmark only.

Moved unchanged from ``rag/answer.py`` when the app's Ask got one new checker (D047). The
frozen benchmark scores answers with these helpers, so editing them would change what a
re-score of the stored outputs means. The app does not import this module. The prompts and
functions here describe commit ``36f0a65`` and later benchmark-compatible code, not the app.
"""

from __future__ import annotations

import json
import re
from typing import Any

from scientific_network.rag.llm import LLMClient, LLMError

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


def compose_grounded_answer(
    question: str,
    trace_payload: Any,
    llm: LLMClient,
    *,
    prompt_version: str = "rag-answer-v3",
) -> dict[str, Any]:
    """Compose an answer from a retrieved context with the faithfulness check and one retry.

    The benchmark passes a local-search context, which is sent whole.
    """
    trace_json = json.dumps(trace_payload, ensure_ascii=False, separators=(",", ":"))

    last_errs: list[str] = []
    for attempt in (0, 1):
        pv = prompt_version if attempt == 0 else f"{prompt_version}-retry"
        user_msg = f"Question: {question}\n\nTrace:\n{trace_json}"
        if attempt == 1:
            user_msg += (
                f"\n\nYour previous answer failed faithfulness checks ({'; '.join(last_errs)}). "
                "Rewrite using ONLY exact numbers, entity names, and verbatim paper IDs present in the trace (no [paper:...] placeholders)."
            )
        try:
            res = llm.complete(prompt_version=pv, system=_ANSWER_SYS, user=user_msg, max_tokens=700)
            ans = res.content.strip()
        except LLMError as exc:
            last_errs = [str(exc)]
            continue
        errs = verify_answer_faithfulness(ans, trace_payload, question)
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
