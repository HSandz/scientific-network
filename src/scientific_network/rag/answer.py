"""One grounded answer writer for every question, its checks, and what is shown when they fail.

For structured results, the model writes a JSON claim object with ``{placeholders}`` and
``[step, row, field]`` references constrained by a JSON schema; code resolves every value via
``format_value``, attaches ``[step N]`` footnotes, and adds ``N of M shown`` only when
``rows_total > rows_shown``. Text results (``search_text``, ``search_communities``,
``community_report``) stay prose and pass lexical checks against the trace.

A failed answer is rewritten once with the reasons. If it fails again, code writes one
sentence per selected step from its ``result_kind`` without a row dump.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable
import unicodedata

from scientific_network.rag.llm import LLMError

ANSWER_PROMPT_VERSION = "ask-answer-v2"
CURRENT_ANSWER_PROMPT = ANSWER_PROMPT_VERSION

_TEXT_TOOLS = frozenset({"search_text", "search_communities", "community_report"})
_TEXT_KINDS = frozenset({"context", "findings", "report"})
_STEP_FIELDS = frozenset({"population_papers", "rows_shown", "rows_total", "total_count"})

_ANSWER_TEXT_SYSTEM = (
    "You write the answer to a question about AAAI and IJCAI main-track papers from 2021 to 2025, using ONLY the "
    "query results you are given.\n"
    "Format: start with ONE plain sentence that answers the question, then give at most five short points or "
    "two to four short sentences. Never write 'the table has the rest' or 'N of M'. No headings, no bold.\n"
    "Rules:\n"
    "- Copy names, titles and numbers exactly as the results write them. Never calculate or count rows yourself.\n"
    "- Write in the same language as the question without translating entity names or paper titles.\n"
    "- Cite each paper as [paper:...] with its full 'cite' value, and end result sentences with [step N].\n"
    "- Mention any assumptions and any caveat when relevant.\n"
    "- Never answer from your own knowledge and never guess."
)

_ANSWER_V2_SYSTEM = (
    "You write the answer to a question about AAAI and IJCAI main-track papers from 2021 to 2025 using ONLY the "
    "query results provided.\n"
    "Reply with ONE JSON object: {\"lead\": str, \"refs\": {key: [step, row, field]}, "
    "\"items\": [{\"text\": str, \"refs\": {key: [step, row, field]}}], \"notes\": [str], \"papers\": [str]}.\n"
    "Rules:\n"
    "- Write in the same language as the question.\n"
    "- Put EVERY result value (entity name, paper title, number, percentage, or year-count) inside {placeholders}, "
    "and map every placeholder in refs to [step, row, field] (0-based row index, or null for step_fields like "
    "population_papers). Use short keys like {a}, {n}, {b}, {m}.\n"
    "- Never use a row index >= rows_shown (if rows_shown is 2, use only row 0 and row 1).\n"
    "- Each bullet in 'items' must describe ONE row: all refs in one item must belong to the same entity and row.\n"
    "- Formatted values ending in '%', 'points', or 'times' already include their unit word; do not repeat it.\n"
    "- Do NOT wrap words from the question (like venue names) in {} unless they come from a row field.\n"
    "- Write NO literal numbers outside placeholders, except years (2021-2025) or numbers already in the question.\n"
    "- Write NO [step N] brackets, NO 'the table has the rest', and NO 'N of M' text; code adds footnotes and "
    "'N of M shown' automatically when rows_total > rows_shown.\n"
    "- For rankings, trends, or lists with 3 or more rows, include the top 3 to 5 distinct rows (row 0, 1, 2, ...) "
    "in 'items', not just row 0. For comparisons, include all compared rows in 'items'. For a single fact or count, "
    "use items: [].\n"
    "- Result meanings: ranking = ordered top entities; comparison = named entities side by side; series = values "
    "per year; trend = 5-year subject trajectory; growth = pre/post split change; neighborhood = partners by shared "
    "papers; path = chain of links; paper_list = matching papers; profile = entity overview; community = group members.\n"
    "- population_papers is the total across ALL entities, NEVER one entity's count; for an entity's papers ALWAYS "
    "use [step, row, \"paper_count\"]. Use [step, null, \"population_papers\"] ONLY when asked how many papers match.\n"
    "- Leave 'notes' as [] unless 'assumptions' is present; do NOT copy caveats or raw numbers into 'notes'.\n"
    "- Only list paper IDs from Paper rows in 'papers' (leave [] if none).\n"
    "Example:\n"
    "{\"lead\":\"{a} has the most papers on reinforcement learning, with {na} papers.\","
    "\"refs\":{\"a\":[2,0,\"name\"],\"na\":[2,0,\"paper_count\"]},"
    "\"items\":[{\"text\":\"{a}: {na} papers\",\"refs\":{\"a\":[2,0,\"name\"],\"na\":[2,0,\"paper_count\"]}},"
    "{\"text\":\"{b}: {nb} papers\",\"refs\":{\"b\":[2,1,\"name\"],\"nb\":[2,1,\"paper_count\"]}}],"
    "\"notes\":[],\"papers\":[]}"
)

_PAPER_ID_RE = re.compile(r"paper:(?:aaai|ijcai):\d{4}:[A-Za-z0-9_.-]*[A-Za-z0-9_-]")
_BRACKET_RE = re.compile(r"\[([^\[\]\n]+)\]")
_STEP_REF_RE = re.compile(r"\[\s*(?:steps?|bước)\s+(\d+)(?:\s*(?:,|and|và|&|-|–)\s*(\d+))*\s*\]", re.I)
_INTERNAL_ID_RE = re.compile(r"\b(?:method|task|dataset|organization|researcher|topic|venue):[\w.-]*\w")
_LIST_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)$")
_LIST_MARKER_RE = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+")
_PLACEHOLDER_RE = re.compile(r"\{([^{}\n]+)\}")
# Digits that are part of a name ("GPT-4", "3D", "N2") or an ordinal ("2nd") are not quantities.
_NUMBER_RE = re.compile(r"(?<![^\W_])(?<![^\W\d_]-)\d+(?:[.,]\d+)*(?![^\W\d_])")
_WORD_RE = re.compile(r"[^\W_][\w'’]*(?:[.\-][\w'’]+)*")
_CONNECTORS = frozenset({"of", "the", "and", "for", "de", "di", "la", "&"})
_FALSE_REST_RE = re.compile(
    r"\b(?:table\s+has\s+the\s+rest|table\s+containing\s+the\s+rest|"
    r"more\s+in\s+the\s+table|rest\s+(?:are|is)\s+in\s+the\s+table)\b",
    re.I,
)
_N_OF_M_CLAIM_RE = re.compile(
    r"\b(?:showing|shows?|top|listed|list|first|only)?\s*(\d[\d,]*)\s+of\s+(\d[\d,]*)\b",
    re.I,
)
#: How the collection and its venues are named; true of every answer.
_ALWAYS_KNOWN = (
    "AAAI Conference on Artificial Intelligence; International Joint Conference on Artificial Intelligence; "
    "Research Trend Navigator"
)
_CORPUS_YEARS = (2021, 2025)

_MAX_ROWS_FINAL = 10
_MAX_ROWS_EARLIER = 4
_MAX_TRACE_CHARS = 9000

MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "assumption": "Assumption:",
        "ambiguous": "Several researchers match that name. Choose the one you mean.",
        "no_summary": "I could not write a summary that passed the checks against the graph, so here is what was retrieved.",
        "nothing": "Nothing was retrieved that answers this.",
        "lookup_only": "I found possible matches for the names, but did not run a query that answers the question. See Name matches.",
        "not_run": "I could not turn this question into a query. Say what to count, rank, compare or connect.",
        "reply": "I answer questions about AAAI and IJCAI main-track papers from 2021 to 2025. "
                 "Try asking about a method, topic, dataset, researcher or organization.",
    },
    "vi": {
        "assumption": "Giả định:",
        "ambiguous": "Có nhiều nhà nghiên cứu trùng tên này. Hãy chọn đúng người bạn muốn hỏi.",
        "no_summary": "Tôi không viết được bản tóm tắt vượt qua bước kiểm tra với đồ thị, nên dưới đây là những gì đã truy xuất.",
        "nothing": "Không truy xuất được dữ liệu nào trả lời câu hỏi này.",
        "lookup_only": "Tôi tìm được các tên có thể khớp nhưng chưa chạy được truy vấn trả lời câu hỏi. Xem các tên khớp trong bảng.",
        "not_run": "Tôi chưa chuyển được câu hỏi này thành truy vấn. Hãy nói rõ cần đếm, xếp hạng, so sánh hay liên kết điều gì.",
        "reply": "Tôi trả lời các câu hỏi về bài báo AAAI và IJCAI (2021–2025). "
                 "Hãy hỏi về một phương pháp, chủ đề, bộ dữ liệu, nhà nghiên cứu hoặc tổ chức.",
    },
}


def message(language: str, key: str) -> str:
    return MESSAGES.get(language, MESSAGES["en"])[key]


# ── what the writer reads ───────────────────────────────────────────────────

def format_value(value: Any, fmt: str) -> str | None:
    """A cell as a person reads it. None is shown as undefined, never as zero."""
    if value is None:
        return "undefined"
    if isinstance(value, (list, tuple)):
        return "; ".join(str(v) for v in value[:3]) or None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if fmt in ("share", "share_change"):
        percent = value * 100
        digits = f"{percent:.1f}" if percent == 0 or abs(percent) >= 0.095 else f"{percent:.2g}"
        if fmt == "share":
            return f"{digits}%"
        return f"{'+' if percent > 0 else ''}{digits} points"
    if fmt == "times":
        return f"{value:.1f} times"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:.0f}" if abs(value) >= 1000 else f"{value:.4g}"
    return str(int(value))


def display_row(row: dict[str, Any], columns: list[dict[str, str]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in columns:
        if item["key"] in row:
            text = format_value(row[item["key"]], item.get("format", "text"))
            if text not in (None, ""):
                out[item["label"]] = text
    if row.get("type") == "Paper" and _PAPER_ID_RE.fullmatch(str(row.get("id"))):
        out["cite"] = row["id"]
    elif row.get("paper_ids") and "claim" in row:
        out["papers"] = list(row["paper_ids"])[:3]
    return out


def _table_counts(step: dict[str, Any]) -> tuple[int, int]:
    """Actual UI table rows shown and total matching entities for ``step``."""
    shown = int(step.get("row_count") or len(step.get("rows") or []))
    total = int(step["total_count"]) if step.get("total_count") is not None else shown
    return shown, total


def _selected_steps(steps: list[dict[str, Any]], final_numbers: set[int]) -> list[dict[str, Any]]:
    selected = [s for s in steps if s.get("step") in final_numbers] if final_numbers else []
    if not selected:
        selected = [s for s in steps if s.get("tool") != "find" or s.get("status", "ok") != "ok" or s.get("empty")]
    return selected or steps


def _is_text_mode(steps: list[dict[str, Any]], final_numbers: set[int]) -> bool:
    selected = _selected_steps(steps, final_numbers)
    nonempty = [s for s in selected if s.get("status", "ok") == "ok" and not s.get("empty") and s.get("rows")]
    if not nonempty:
        return True
    return all(
        s.get("tool") in _TEXT_TOOLS or s.get("result_kind") in _TEXT_KINDS
        for s in nonempty
    )


def writer_trace(
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    assumptions: list[str] | None = None,
) -> dict[str, Any]:
    """The results as the prose writer reads them: only selected ``answer_steps`` plus assumptions."""
    shown = _selected_steps(steps, final_numbers)

    def build(final_rows: int, earlier_rows: int) -> dict[str, Any]:
        out = []
        for step in shown:
            cap = final_rows if (not final_numbers or step["step"] in final_numbers) else earlier_rows
            cols = step.get("columns") or []
            rows = [display_row(r, cols) for r in (step.get("rows") or [])[:cap]]
            entry: dict[str, Any] = {
                "step": step["step"],
                "result": step.get("title") or step.get("tool"),
                "result_kind": step.get("result_kind") or "",
            }
            if step.get("status", "ok") != "ok" or step.get("empty"):
                entry["status"] = step.get("status") if step.get("status", "ok") != "ok" else "found nothing"
            if cols:
                entry["columns"] = [
                    {
                        "key": c.get("key", ""),
                        "label": c.get("label", ""),
                        "meaning": c.get("meaning") or c.get("label") or c.get("key", ""),
                    }
                    for c in cols
                ]
            for key in ("note", "caveats"):
                if step.get(key):
                    entry[key] = step[key]
            if step.get("details", {}).get("summary"):
                entry["summary"] = step["details"]["summary"]
            if step.get("population_papers") is not None:
                entry["population_papers"] = step["population_papers"]
                entry["population_meaning"] = (
                    "distinct papers matching the query filters (state this when asked how many papers match)"
                )
            table_shown, table_total = _table_counts(step)
            entry["rows_shown"] = table_shown
            entry["rows_total"] = table_total
            if rows:
                entry["rows"] = rows
            out.append(entry)
        payload: dict[str, Any] = {"steps": out}
        if assumptions:
            payload["assumptions"] = list(assumptions)
        return payload

    for final_rows, earlier_rows in ((_MAX_ROWS_FINAL, _MAX_ROWS_EARLIER), (8, 2), (6, 1), (5, 0)):
        trace = build(final_rows, earlier_rows)
        if len(json.dumps(trace, ensure_ascii=False, separators=(",", ":"))) <= _MAX_TRACE_CHARS:
            break
    return trace


def _structured_row(row: dict[str, Any], idx: int, columns: list[dict[str, str]]) -> dict[str, Any]:
    out: dict[str, Any] = {"row": idx}
    for col in columns:
        key = col.get("key", "")
        if key not in row:
            continue
        raw = row[key]
        if key in ("papers_by_year", "share_by_year") and isinstance(raw, dict):
            fmt = "int" if key == "papers_by_year" else "share"
            for year, val in raw.items():
                text = format_value(val, fmt)
                if text not in (None, ""):
                    out[f"{key}.{year}"] = text
            continue
        if key == "relation" and isinstance(raw, str):
            out[key] = raw.replace("_", " ").lower()
            continue
        if raw is None:
            continue
        text = format_value(raw, col.get("format", "text"))
        if text not in (None, ""):
            out[key] = text
    if row.get("type") == "Paper" and _PAPER_ID_RE.fullmatch(str(row.get("id"))):
        out["cite"] = row["id"]
    return out


def writer_trace_v2(
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    assumptions: list[str] | None = None,
) -> dict[str, Any]:
    """Structured trace with raw column keys, 0-based row indices, and meanings for ``ask-answer-v2``."""
    selected = [
        s for s in _selected_steps(steps, final_numbers)
        if s.get("status", "ok") == "ok" and not s.get("empty") and s.get("rows")
    ]

    def build(cap: int) -> dict[str, Any]:
        out = []
        for step in selected:
            cols = step.get("columns") or []
            rows = [_structured_row(r, idx, cols) for idx, r in enumerate((step.get("rows") or [])[:cap])]
            table_shown, table_total = _table_counts(step)
            step_fields: dict[str, Any] = {
                "rows_shown": format_value(table_shown, "int"),
                "rows_total": format_value(table_total, "int"),
            }
            if step.get("population_papers") is not None:
                step_fields["population_papers"] = format_value(step["population_papers"], "int")
                step_fields["population_papers_meaning"] = (
                    f"distinct papers matching the query filters (cite as [{step['step']}, null, \"population_papers\"])"
                )
            entry: dict[str, Any] = {
                "step": step["step"],
                "result": step.get("title") or step.get("tool"),
                "result_kind": step.get("result_kind") or "",
                "rows_shown": table_shown,
                "rows_total": table_total,
                "step_fields": step_fields,
                "columns": [
                    {
                        "key": c.get("key", ""),
                        "label": c.get("label", ""),
                        "meaning": c.get("meaning") or c.get("label") or c.get("key", ""),
                    }
                    for c in cols
                ],
                "rows": rows,
            }
            if step.get("note"):
                entry["note"] = step["note"]
            if step.get("caveats"):
                entry["caveats"] = step["caveats"]
            out.append(entry)
        payload: dict[str, Any] = {"steps": out}
        if assumptions:
            payload["assumptions"] = list(assumptions)
        return payload

    for cap in (_MAX_ROWS_FINAL, 8, 6, 5):
        trace = build(cap)
        if len(json.dumps(trace, ensure_ascii=False, separators=(",", ":"))) <= _MAX_TRACE_CHARS:
            break
    return trace


def _direct_paper_ids(steps: Iterable[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for step in steps:
        for row in step.get("rows") or []:
            if not isinstance(row, dict):
                continue
            for key in ("id", "paper_id"):
                val = row.get(key)
                if isinstance(val, str) and _PAPER_ID_RE.fullmatch(val) and val not in seen:
                    seen.add(val)
                    out.append(val)
    return out


def answer_v2_schema(steps: list[dict[str, Any]], trace: dict[str, Any]) -> dict[str, Any]:
    """Per-call JSON schema constraining steps, fields, and paper IDs for ``ask-answer-v2``."""
    step_nums = sorted({s["step"] for s in trace.get("steps") or []}) or [1]
    fields: set[str] = set(_STEP_FIELDS)
    for st in trace.get("steps") or []:
        for col in st.get("columns") or []:
            if col.get("key"):
                fields.add(col["key"])
        for row in st.get("rows") or []:
            for k in row:
                if k != "row":
                    fields.add(k)
    field_enum = sorted(fields)
    ref_schema: dict[str, Any] = {
        "type": "array",
        "prefixItems": [
            {"type": "integer", "enum": step_nums},
            {"type": ["integer", "null"]},
            {"type": "string", "enum": field_enum},
        ],
        "minItems": 3,
        "maxItems": 3,
    }
    refs_obj: dict[str, Any] = {"type": "object", "additionalProperties": ref_schema}
    paper_ids = _direct_paper_ids(steps)[:60]
    papers_schema: dict[str, Any] = (
        {"type": "array", "maxItems": 10, "items": {"type": "string", "enum": paper_ids}}
        if paper_ids
        else {"type": "array", "maxItems": 0, "items": {"type": "string"}}
    )
    return {
        "type": "object",
        "required": ["lead", "refs", "items", "notes", "papers"],
        "additionalProperties": False,
        "properties": {
            "lead": {"type": "string"},
            "refs": refs_obj,
            "items": {
                "type": "array",
                "maxItems": 5,
                "items": {
                    "type": "object",
                    "required": ["text", "refs"],
                    "additionalProperties": False,
                    "properties": {"text": {"type": "string"}, "refs": refs_obj},
                },
            },
            "notes": {"type": "array", "maxItems": 2, "items": {"type": "string"}},
            "papers": papers_schema,
        },
    }


# ── checks ──────────────────────────────────────────────────────────────────

def _norm(text: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFC", str(text)).casefold()).split())


def number_readings(token: str) -> set[float]:
    """The values a written number can stand for: "1,234" and "1.234" read both ways, "4,9" as 4.9."""
    readings: set[float] = set()
    if "," in token and "." in token:
        decimal = "," if token.rfind(",") > token.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        candidates = [token.replace(thousands, "").replace(decimal, ".")]
    else:
        candidates = []
        separator = "," if "," in token else "." if "." in token else None
        if separator is None:
            candidates = [token]
        else:
            head, *groups = token.split(separator)
            if len(groups) == 1:
                candidates.append(f"{head}.{groups[0]}")
            if all(len(g) == 3 for g in groups) and head != "0":
                candidates.append(head + "".join(groups))
    for candidate in candidates:
        try:
            readings.add(float(candidate))
        except ValueError:
            continue
    return readings


def numbers_in(text: str) -> set[float]:
    return set().union(*(number_readings(t) for t in _NUMBER_RE.findall(text)), set())


def _decimals(token: str) -> int:
    found = re.search(r"[.,](\d+)$", token)
    return len(found.group(1)) if found else 0


def _supported(token: str, allowed: set[float]) -> bool:
    decimals = _decimals(token)
    for value in number_readings(token):
        for known in allowed:
            if abs(value - known) < 1e-9:
                return True
            # A shorter rounding of a decimal the results state.
            if not float(known).is_integer() and abs(round(known, decimals) - value) < 1e-9:
                return True
    return False


def unsupported_numbers(text: str, allowed: set[float]) -> list[str]:
    bare = _LIST_MARKER_RE.sub("", _BRACKET_RE.sub(" ", text))
    years = set(float(y) for y in range(_CORPUS_YEARS[0], _CORPUS_YEARS[1] + 1))
    return [t for t in dict.fromkeys(_NUMBER_RE.findall(bare)) if not _supported(t, allowed | years)]


def capitalized_names(text: str) -> list[tuple[str, bool]]:
    """(phrase, starts a sentence) for runs of two or more capitalized words, in any alphabet."""
    found: list[tuple[str, bool]] = []
    for line in _BRACKET_RE.sub(". ", text).split("\n"):
        line = _LIST_MARKER_RE.sub("", line)
        run: list[re.Match[str]] = []
        pending: list[re.Match[str]] = []

        def close() -> None:
            if len(run) > 1:
                before = line[: run[0].start()].rstrip(" \t\"'“”‘’(")
                found.append((line[run[0].start(): run[-1].end()], not before or before[-1] in ".!?:"))
            run.clear()
            pending.clear()

        previous_end = None
        for match in _WORD_RE.finditer(line):
            adjacent = previous_end is not None and not line[previous_end:match.start()].strip(" \t")
            if not adjacent:
                close()
            previous_end = match.end()
            word = match.group()
            # "3D" is a capitalized word; a bare number has no letter and ends a name.
            if next((c for c in word if c.isalpha()), "").isupper():
                run.append(match)
                pending.clear()
            elif run and word.lower() in _CONNECTORS and len(pending) < 2:
                pending.append(match)
            else:
                close()
        close()
    return found


def _strip_possessive(text: str) -> str:
    return re.sub(r"(?:'s|’s)\b", "", text)


def unsupported_names(text: str, known: str) -> list[str]:
    corpus = f" {_norm(_strip_possessive(known))} "

    def stated(name: str) -> bool:
        normed = _norm(_strip_possessive(name))
        return f" {normed} " in corpus or f" {normed.removeprefix('the ')} " in corpus

    def multi_word(name: str) -> bool:
        return sum(next((c for c in w if c.isalpha()), "").isupper() for w in name.split()) > 1

    missing: list[str] = []
    for phrase, starts_sentence in capitalized_names(text):
        words = phrase.split()
        candidates = [phrase]
        # The first word of a sentence is capitalized whether or not it belongs to the name.
        if starts_sentence:
            rest = words[1:]
            while rest and rest[0].lower() in _CONNECTORS:
                rest = rest[1:]
            if sum(next((c for c in w if c.isalpha()), "").isupper() for w in rest) < 2:
                continue
            candidates.append(" ".join(rest))
        if any(stated(c) for c in candidates):
            continue
        # "A and B" may be two stated names side by side rather than one unstated name.
        parts = re.split(r"\s+(?:and|&)\s+", candidates[-1])
        if len(parts) > 1:
            missing.extend(p for p in parts if multi_word(p) and not stated(p))
        else:
            missing.append(candidates[-1])
    return list(dict.fromkeys(missing))


def check_step_references(answer: str, step_numbers: set[int]) -> list[str]:
    errors = []
    for found in _STEP_REF_RE.finditer(answer):
        errors += [f"step {n} does not exist" for n in re.findall(r"\d+", found.group(0)) if int(n) not in step_numbers]
    return errors


def check_internal_ids(answer: str, question: str) -> list[str]:
    """A reader cannot tell one graph ID from another, so a swapped ID would look checked."""
    found = {m for m in _INTERNAL_ID_RE.findall(answer) if m not in question}
    return [f"internal identifier {m} written instead of a name" for m in sorted(found)]


def check_row_correspondence(answer: str, trace: dict[str, Any], question: str) -> list[str]:
    """In a list line that names one result row, every number must belong to that row."""
    rows: dict[str, list[dict[str, Any]]] = {}
    shared: list[str] = [question]
    for step in trace.get("steps") or []:
        shared.append(json.dumps({k: v for k, v in step.items() if k != "rows"}, ensure_ascii=False))
        for row in step.get("rows") or []:
            name = next((str(v) for k, v in row.items() if k not in ("cite", "papers") and not str(v).isdigit()), None)
            if name and len(name) > 2:
                rows.setdefault(_norm(name), []).append(row)
    common = numbers_in("\n".join(shared))
    errors: list[str] = []
    for line in answer.split("\n"):
        item = _LIST_LINE_RE.match(line)
        if not item:
            continue
        text = f" {_norm(item.group(1))} "
        named = [n for n in rows if f" {n} " in text]
        named = [n for n in named if not any(n != other and n in other for other in named)]
        if len(named) != 1:
            continue
        own = numbers_in(json.dumps(rows[named[0]], ensure_ascii=False)) | common
        errors += [
            f"number {token} does not belong to the row it is written next to"
            for token in unsupported_numbers(item.group(1), own)
        ]
    return errors


def check_results_used(answer: str, steps: list[dict[str, Any]], trace: dict[str, Any], question: str) -> list[str]:
    """An answer drawn from rows names one of them or gives one of their values."""
    shown = [s for s in trace.get("steps") or [] if "status" not in s and s.get("rows")]
    numbers = {s["step"] for s in shown}
    names = {
        _norm(re.sub(r"\s*\([^)]*\)", "", str(row[key])))
        for step in steps if step["step"] in numbers
        for row in step.get("rows") or [] for key in ("name", "source_name", "target_name") if row.get(key)
    } - {""}
    if not names:
        return []
    said = _norm(answer)
    if any(name in said for name in names):
        return []
    values = [
        value for s in shown for row in s["rows"] for label, value in row.items()
        if label not in ("cite", "papers", "Rank", "Year") and _norm(str(value)) not in names
    ]
    step_counts = [
        s.get(key) for s in shown for key in ("shown", "population_papers", "rows_total") if s.get(key) is not None
    ]
    found = numbers_in(json.dumps([values, step_counts], ensure_ascii=False)) - numbers_in(question)
    if any(number_readings(token) & found for token in re.findall(r"\d+(?:[.,]\d+)*", answer)):
        return []
    return ["the results are not empty, but the answer names none of their rows and gives none of their values"]


def check_citations(answer: str, paper_ids: set[str]) -> list[str]:
    errors = []
    for bracket in _BRACKET_RE.findall(answer):
        tokens = [t.strip() for t in re.split(r"[,;]", bracket) if t.strip()]
        for token in tokens:
            if token.lower().startswith("paper") and token not in paper_ids:
                errors.append(f"citation {token} is not a paper in the results")
    errors += [f"paper {p} is not in the results" for p in _PAPER_ID_RE.findall(answer) if p not in paper_ids]
    return list(dict.fromkeys(errors))


def check_shown_claims(answer: str, trace: dict[str, Any]) -> list[str]:
    """Reject false 'the table has the rest' or invalid 'N of M' claims."""
    errors: list[str] = []
    steps = [s for s in (trace.get("steps") or []) if s.get("rows")]
    if _FALSE_REST_RE.search(answer):
        errors.append("do not claim the table has the rest")
    caveat_pairs: set[tuple[int, int]] = set()
    valid_pairs: set[tuple[int, int]] = set()
    for s in steps:
        for cav in s.get("caveats") or []:
            for m in _N_OF_M_CLAIM_RE.finditer(str(cav)):
                caveat_pairs.add((int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))))
        shown = int(s.get("rows_shown") or len(s.get("rows") or []))
        total = int(s.get("rows_total") or shown)
        if total > shown > 0:
            valid_pairs.add((shown, total))
    bullets = len(_LIST_MARKER_RE.findall(answer))
    for m in _N_OF_M_CLAIM_RE.finditer(answer):
        n_val = int(m.group(1).replace(",", ""))
        m_val = int(m.group(2).replace(",", ""))
        if (n_val, m_val) in caveat_pairs:
            continue
        if n_val >= m_val:
            errors.append(f"'{m.group(0)}' is false because {n_val} >= {m_val}")
        elif (n_val, m_val) not in valid_pairs and not (
            bullets == n_val and any(int(s.get("rows_total") or 0) == m_val for s in steps)
        ):
            errors.append(f"'{m.group(0)}' does not match rows_shown/rows_total")
    return errors


def verify_answer(answer: str, trace: dict[str, Any], question: str, paper_ids: Iterable[str] = ()) -> list[str]:
    """Why the prose answer is not supported by ``trace``; empty when it is."""
    if not answer.strip():
        return ["the answer is empty"]
    stated = json.dumps(trace, ensure_ascii=False)
    facts = re.sub(r'"step": \d+', "", stated)
    allowed = numbers_in(facts) | numbers_in(question)
    allowed |= {float(len(s.get("rows") or [])) for s in trace.get("steps") or []}
    known_papers = set(paper_ids) | set(_PAPER_ID_RE.findall(stated))
    errors = [f"number {n} is not in the results" for n in unsupported_numbers(answer, allowed)]
    errors += [
        f"name '{n}' is not in the results"
        for n in unsupported_names(answer, "\n".join([stated, question, _ALWAYS_KNOWN]))
    ]
    errors += check_row_correspondence(answer, trace, question)
    errors += check_citations(answer, known_papers)
    errors += check_step_references(answer, {s["step"] for s in trace.get("steps") or []})
    errors += check_internal_ids(answer, question)
    errors += check_shown_claims(answer, trace)
    return errors


# ── reference-filled structured rendering (W4.2, W4.3) ──────────────────────

def _resolve_ref(
    ref: Any,
    by_step: dict[int, dict[str, Any]],
) -> tuple[int, str, str | None]:
    """Resolve ``[step, row, field]`` against ``by_step``. Returns ``(step_num, formatted_value, paper_cite)``."""
    if not isinstance(ref, (list, tuple)) or len(ref) != 3:
        raise ValueError(f"invalid ref {ref!r}")
    step_num, row_idx, field = ref
    if type(step_num) is not int or step_num not in by_step:
        raise ValueError(f"ref step {step_num!r} is not an answer step")
    if not isinstance(field, str) or not field:
        raise ValueError(f"ref field {field!r} is invalid")
    step = by_step[step_num]
    table_shown, table_total = _table_counts(step)

    if row_idx is None:
        if field == "population_papers":
            val = step.get("population_papers")
            if val is None:
                raise ValueError(f"step {step_num} has no population_papers")
            return step_num, format_value(val, "int") or "", None
        if field == "rows_shown":
            return step_num, format_value(table_shown, "int") or "", None
        if field in ("rows_total", "total_count"):
            return step_num, format_value(table_total, "int") or "", None
        raise ValueError(f"step-level field {field!r} is not supported")

    if type(row_idx) is not int or not 0 <= row_idx < len(step.get("rows") or []):
        raise ValueError(f"ref row {row_idx!r} out of range for step {step_num}")
    row = step["rows"][row_idx]
    cols = {c.get("key"): c for c in (step.get("columns") or []) if c.get("key")}

    if "." in field and field.split(".", 1)[0] in ("papers_by_year", "share_by_year"):
        prefix, year = field.split(".", 1)
        mapping = row.get(prefix)
        if not isinstance(mapping, dict) or year not in mapping:
            raise ValueError(f"ref {ref!r}: missing {field}")
        fmt = "int" if prefix == "papers_by_year" else "share"
        text = format_value(mapping[year], fmt)
        if not text:
            raise ValueError(f"ref {ref!r}: empty value")
        return step_num, text, None

    if field == "cite":
        pid = row.get("id")
        if row.get("type") == "Paper" and isinstance(pid, str) and _PAPER_ID_RE.fullmatch(pid):
            return step_num, pid, pid
        raise ValueError(f"ref {ref!r}: row is not a paper")

    if field not in row:
        # Forgive row_idx==0 for step-level fields if the model passed 0 instead of null.
        if row_idx == 0 and field in _STEP_FIELDS:
            return _resolve_ref([step_num, None, field], by_step)
        raise ValueError(f"ref {ref!r}: field not in row")

    if field == "id" and not (row.get("type") == "Paper" and _PAPER_ID_RE.fullmatch(str(row.get("id")))):
        raise ValueError(f"ref {ref!r}: internal ID cannot be printed as text")

    fmt = (cols.get(field) or {}).get("format", "text")
    raw_val = row[field]
    if field == "relation" and isinstance(raw_val, str):
        return step_num, raw_val.replace("_", " ").lower(), None
    text = format_value(raw_val, fmt)
    if text in (None, ""):
        raise ValueError(f"ref {ref!r}: empty value")
    cite = row["id"] if row.get("type") == "Paper" and _PAPER_ID_RE.fullmatch(str(row.get("id"))) else None
    return step_num, text, cite


def _attach_ref(text: str, tag: str) -> str:
    stripped = text.strip()
    if not stripped or not tag:
        return stripped
    if stripped[-1] in ".!?":
        return f"{stripped[:-1]} {tag}{stripped[-1]}"
    return f"{stripped} {tag}"


def _format_step_ref_tag(step_nums: list[int]) -> str:
    if not step_nums:
        return ""
    return f"[step {', '.join(str(n) for n in sorted(set(step_nums)))}]"


def _strip_placeholders_for_check(text: str) -> tuple[str, list[str]]:
    """Check balanced braces and return unreferenced text (placeholders replaced by '. ')."""
    cleaned = _PLACEHOLDER_RE.sub(". ", text)
    if "{" in cleaned or "}" in cleaned:
        return cleaned, ["malformed or unclosed placeholder brace"]
    return cleaned, []


def _substitute_text(
    template: str,
    primary_refs: dict[str, Any],
    fallback_refs: dict[str, Any],
    by_step: dict[int, dict[str, Any]],
) -> tuple[str, list[int], list[str], list[tuple[int, int]], bool, bool, list[str]]:
    """Fill ``{placeholders}`` in ``template`` using refs."""
    errors: list[str] = []
    steps_used: list[int] = []
    paper_cites: list[str] = []
    row_coords: list[tuple[int, int]] = []
    used_population = False
    used_row_metric = False

    def replace(match: re.Match[str]) -> str:
        nonlocal used_population, used_row_metric
        key = match.group(1)
        ref = primary_refs.get(key) if key in primary_refs else fallback_refs.get(key)
        if ref is None:
            errors.append(f"placeholder '{{{key}}}' has no ref")
            return match.group(0)
        try:
            sno, val, cite = _resolve_ref(ref, by_step)
        except ValueError as exc:
            errors.append(str(exc))
            return match.group(0)
        steps_used.append(sno)
        if isinstance(ref, (list, tuple)) and len(ref) == 3:
            if type(ref[1]) is int:
                row_coords.append((sno, ref[1]))
                if ref[2] not in ("name", "source_name", "target_name", "type", "rank", "year", "cite"):
                    used_row_metric = True
            elif ref[2] == "population_papers":
                used_population = True
        if cite and cite not in paper_cites:
            paper_cites.append(cite)
        return val

    rendered = _PLACEHOLDER_RE.sub(replace, template)
    return rendered, steps_used, paper_cites, row_coords, used_population, used_row_metric, errors


def _item_row_mismatch_errors(coords: list[tuple[int, int]], by_step: dict[int, dict[str, Any]]) -> list[str]:
    """Ensure all row refs inside a single bullet item refer to the same row/entity."""
    unique = list(dict.fromkeys(coords))
    if len(unique) <= 1:
        return []
    by_s: dict[int, set[int]] = {}
    for sno, ridx in unique:
        by_s.setdefault(sno, set()).add(ridx)
    for sno, ridxs in by_s.items():
        if len(ridxs) > 1 and by_step[sno].get("result_kind") not in ("path", "series"):
            return [f"bullet item mixes fields from different rows of step {sno}"]
    entities: set[str] = set()
    for sno, ridx in unique:
        row = (by_step[sno].get("rows") or [])[ridx]
        ident = row.get("id") or row.get("name")
        if ident and by_step[sno].get("result_kind") not in ("path", "series"):
            entities.add(str(ident))
    if len(entities) > 1:
        return ["bullet item mixes values from different entities across steps"]
    return []


def render_referenced_answer(
    parsed: dict[str, Any],
    steps: list[dict[str, Any]],
    question: str,
    *,
    language: str = "en",
) -> tuple[str, list[str]]:
    """Validate and render ``ask-answer-v2`` JSON into final answer text."""
    by_step = {
        s["step"]: s for s in steps
        if s.get("status", "ok") == "ok" and not s.get("empty") and s.get("rows")
    }
    if not by_step:
        return "", ["no non-empty answer steps"]

    lead_tmpl = " ".join(str(parsed.get("lead") or "").split())
    if not lead_tmpl:
        return "", ["lead is empty"]
    top_refs = parsed.get("refs") if isinstance(parsed.get("refs"), dict) else {}
    items = parsed.get("items") if isinstance(parsed.get("items"), list) else []
    notes = parsed.get("notes") if isinstance(parsed.get("notes"), list) else []
    papers = parsed.get("papers") if isinstance(parsed.get("papers"), list) else []

    errors: list[str] = []
    known_papers = set(_direct_paper_ids(by_step.values()))
    for pid in papers:
        if pid not in known_papers:
            errors.append(f"paper {pid} is not in answer-step rows")

    # Check unreferenced text ONLY (literal numbers and capitalized names outside placeholders).
    unreferenced_chunks: list[str] = []
    for raw_text in [lead_tmpl, *(str(it.get("text") or "") for it in items if isinstance(it, dict)), *(str(n) for n in notes)]:
        unreferenced, brace_errs = _strip_placeholders_for_check(raw_text)
        errors.extend(brace_errs)
        unreferenced_chunks.append(unreferenced)
    unreferenced_all = "\n".join(unreferenced_chunks)

    q_nums = numbers_in(question)
    for bad_num in unsupported_numbers(unreferenced_all, q_nums):
        errors.append(f"literal number {bad_num} must come from a placeholder ref")

    known_text = "\n".join([
        json.dumps([
            {
                "title": s.get("title"),
                "note": s.get("note"),
                "caveats": s.get("caveats"),
                "rows": [display_row(r, s.get("columns") or []) for r in (s.get("rows") or [])[:_MAX_ROWS_FINAL]],
            }
            for s in by_step.values()
        ], ensure_ascii=False),
        question,
        _ALWAYS_KNOWN,
    ])
    for bad_name in unsupported_names(unreferenced_all, known_text):
        errors.append(f"unreferenced name '{bad_name}' is not in the results")

    # Strip any accidental [step N] brackets only after verifying they don't cite invalid steps.
    errors.extend(check_step_references(unreferenced_all, set(by_step)))
    errors.extend(check_shown_claims(unreferenced_all, {"steps": []}))

    lead_clean = _STEP_REF_RE.sub("", lead_tmpl).strip()
    lead_text, lead_steps, lead_cites, lead_coords, lead_used_pop, lead_used_metric, lead_errs = _substitute_text(
        lead_clean, top_refs, top_refs, by_step
    )
    errors.extend(lead_errs)
    norm_lead = f" {_norm(lead_text)} "
    mentions_entity = any(
        len(_norm(str(row.get("name") or ""))) > 2 and f" {_norm(str(row.get('name')))} " in norm_lead
        for s in by_step.values()
        for row in (s.get("rows") or [])[:_MAX_ROWS_FINAL]
    )
    if lead_used_pop and not lead_used_metric and (lead_coords or mentions_entity):
        errors.append("lead cannot use population_papers as an entity's count; use the row's paper_count")

    total_refs_used = len(lead_steps)
    rendered_items: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_tmpl = " ".join(str(item.get("text") or "").split())
        item_tmpl = _STEP_REF_RE.sub("", item_tmpl).strip()
        if not item_tmpl:
            continue
        item_refs = item.get("refs") if isinstance(item.get("refs"), dict) else {}
        item_text, item_steps, item_cites, item_coords, item_used_pop, _, item_errs = _substitute_text(
            item_tmpl, item_refs, top_refs, by_step
        )
        errors.extend(item_errs)
        errors.extend(_item_row_mismatch_errors(item_coords, by_step))
        if item_used_pop and item_coords:
            errors.append("bullet item cannot use population_papers as an entity's count; use the row's paper_count")
        total_refs_used += len(item_steps)
        tag = " ".join(
            part for part in (
                *(f"[{p}]" for p in item_cites),
                _format_step_ref_tag(item_steps) if not item_cites else "",
            )
            if part
        )
        rendered_items.append(f"- {_attach_ref(item_text, tag)}" if tag else f"- {item_text}")

    rendered_notes: list[str] = []
    for raw_note in notes:
        note_clean = _STEP_REF_RE.sub("", " ".join(str(raw_note).split())).strip()
        if not note_clean:
            continue
        note_text, note_steps, _, _, _, _, note_errs = _substitute_text(note_clean, top_refs, top_refs, by_step)
        errors.extend(note_errs)
        total_refs_used += len(note_steps)
        tag = _format_step_ref_tag(note_steps)
        rendered_notes.append(_attach_ref(note_text, tag) if tag else note_text)

    if total_refs_used == 0:
        errors.append("answer must resolve at least one ref to the results")

    lead_tag = " ".join(
        part for part in (
            _format_step_ref_tag(lead_steps),
            *(f"[{p}]" for p in lead_cites if p not in [c for c in lead_cites[:0]]),
        )
        if part
    )
    lines = [_attach_ref(lead_text, lead_tag) if lead_tag else lead_text]
    lines.extend(rendered_items)

    # Code adds "N of M shown" only when rows_total > rows_shown.
    for step in by_step.values():
        table_shown, table_total = _table_counts(step)
        if table_total > table_shown > 0:
            if language == "vi":
                lines.append(f"Hiển thị {table_shown:,} trên {table_total:,} [step {step['step']}].")
            else:
                lines.append(f"{table_shown:,} of {table_total:,} shown [step {step['step']}].")

    lines.extend(rendered_notes)
    assembled = "\n".join(lines)
    assembled = re.sub(r"\b(points|times)\s+\1\b", r"\1", assembled, flags=re.I).replace("%%", "%")
    errors.extend(check_internal_ids(assembled, question))
    errors.extend(check_citations(assembled, known_papers))
    return assembled, list(dict.fromkeys(errors))


# ── writing ─────────────────────────────────────────────────────────────────

def write_answer(
    question: str,
    steps: list[dict[str, Any]],
    llm: Any,
    *,
    final_numbers: set[int],
    language: str = "en",
    standalone: str | None = None,
    assumptions: list[str] | None = None,
) -> dict[str, Any]:
    """The model's answer if it passes the checks (one retry), else a per-kind summary."""
    asked = f"{question}\n{standalone}" if standalone and standalone != question else question
    if _is_text_mode(steps, final_numbers):
        trace = writer_trace(steps, final_numbers, assumptions=assumptions)
        paper_ids = {p for s in steps for p in s.get("paper_ids") or []}
        user = f"Question: {question}\n"
        if asked != question:
            user += f"It means: {standalone}\n"
        user += f"Results:\n{json.dumps(trace, ensure_ascii=False, separators=(',', ':'))}"
        prompt_ver = f"{ANSWER_PROMPT_VERSION}-text"
        errors: list[str] = []
        for attempt in (0, 1):
            retry = "" if attempt == 0 else (
                f"\n\nYour previous answer was rejected: {'; '.join(errors[:6])}. Write it again using only numbers "
                "and names exactly as the results write them."
            )
            try:
                result = llm.complete(
                    prompt_version=prompt_ver if attempt == 0 else f"{prompt_ver}-retry",
                    system=_ANSWER_TEXT_SYSTEM, user=user + retry, max_tokens=700,
                )
            except LLMError as exc:
                errors = [str(exc)]
                continue
            text = result.content.strip()
            errors = verify_answer(text, trace, asked, paper_ids) + check_results_used(text, steps, trace, asked)
            if not errors:
                return {
                    "answer": text,
                    "source": "model",
                    "errors": [],
                    "attempts": attempt + 1,
                    "prompt_version": prompt_ver,
                }
        return {
            "answer": render_results(steps, final_numbers, language),
            "source": "fallback",
            "errors": errors,
            "attempts": 2,
            "prompt_version": prompt_ver,
        }

    trace = writer_trace_v2(steps, final_numbers, assumptions=assumptions)
    schema = answer_v2_schema(steps, trace)
    user = f"Question: {question}\n"
    if asked != question:
        user += f"It means: {standalone}\n"
    user += f"Results:\n{json.dumps(trace, ensure_ascii=False, separators=(',', ':'))}"
    errors = []
    for attempt in (0, 1):
        retry = "" if attempt == 0 else (
            f"\n\nYour previous JSON was rejected: {'; '.join(errors[:6])}. "
            "Fix those issues: put every result number/name in {placeholders} mapped to valid [step, row, field] refs "
            "and write no unreferenced numbers or brackets."
        )
        try:
            result = llm.complete(
                prompt_version=ANSWER_PROMPT_VERSION if attempt == 0 else f"{ANSWER_PROMPT_VERSION}-retry",
                system=_ANSWER_V2_SYSTEM, user=user + retry,
                schema=schema, schema_name="answer_v2", max_tokens=900,
            )
        except LLMError as exc:
            errors = [str(exc)]
            continue
        parsed = result.parsed if isinstance(result.parsed, dict) else None
        if parsed is None:
            try:
                loaded = json.loads(result.content)
                parsed = loaded if isinstance(loaded, dict) else None
            except json.JSONDecodeError:
                parsed = None
        if parsed is None:
            errors = ["reply was not a JSON object"]
            continue
        rendered, errors = render_referenced_answer(parsed, steps, asked, language=language)
        if not errors:
            return {
                "answer": rendered,
                "source": "model",
                "errors": [],
                "attempts": attempt + 1,
                "prompt_version": ANSWER_PROMPT_VERSION,
            }
    return {
        "answer": render_results(steps, final_numbers, language),
        "source": "fallback",
        "errors": errors,
        "attempts": 2,
        "prompt_version": ANSWER_PROMPT_VERSION,
    }


def _step_metric_value(row: dict[str, Any], step: dict[str, Any]) -> str | None:
    metric = step.get("metric")
    cols = {c["key"]: c for c in (step.get("columns") or []) if "key" in c}
    if metric and metric in row:
        fmt = (cols.get(metric) or {}).get("format", "text")
        return format_value(row[metric], fmt)
    for col in step.get("columns") or []:
        key = col.get("key", "")
        if key not in ("rank", "name", "type", "year", "venue", "excerpt") and key in row:
            val = format_value(row[key], col.get("format", "text"))
            if val is not None:
                return val
    return None


def _shown_suffix(step: dict[str, Any], language: str) -> str:
    shown, total = _table_counts(step)
    if total <= shown or shown <= 0:
        return ""
    if language == "vi":
        return f" (Hiển thị {shown:,} trên {total:,}.)"
    return f" ({shown:,} of {total:,} shown.)"


def _sentence_for_step(step: dict[str, Any], language: str) -> str:
    """One concise sentence for a selected step based on its result_kind (W4.4)."""
    n = step["step"]
    kind = step.get("result_kind") or ""
    rows = step.get("rows") or []
    vi = language == "vi"
    ref = f"[step {n}]"
    tail = _shown_suffix(step, language)

    def item_label(row: dict[str, Any]) -> str:
        return str(row.get("name") or row.get("id") or "")

    if kind == "ranking":
        parts = []
        for row in rows[:3]:
            val = _step_metric_value(row, step)
            parts.append(f"{item_label(row)} ({val})" if val else item_label(row))
        first = item_label(rows[0])
        v0 = _step_metric_value(rows[0], step)
        if len(rows) == 1:
            sent = (
                f"{first} đứng đầu với {v0} {ref}." if vi and v0 else
                f"{first} leads with {v0} {ref}." if v0 else
                f"{first} {ref}."
            )
        else:
            others = ", ".join(parts[1:])
            if vi:
                sent = (
                    f"{first} dẫn đầu với {v0}, tiếp theo là {others} {ref}." if v0
                    else f"{first} đứng đầu, tiếp theo là {others} {ref}."
                )
            else:
                sent = (
                    f"{first} leads with {v0}, followed by {others} {ref}." if v0
                    else f"{first} leads, followed by {others} {ref}."
                )
        return f"{sent}{tail}"

    if kind == "comparison":
        parts = []
        for row in rows[:5]:
            val = _step_metric_value(row, step)
            parts.append(f"{item_label(row)} ({val})" if val else item_label(row))
        if vi:
            return f"So sánh: {', '.join(parts)} {ref}.{tail}"
        return f"Comparison: {', '.join(parts)} {ref}.{tail}"

    if kind == "series":
        by_entity: dict[str, list[tuple[Any, str | None]]] = {}
        for row in rows:
            eid = item_label(row)
            yr = row.get("year") or row.get("id")
            val = _step_metric_value(row, step)
            by_entity.setdefault(eid, []).append((yr, val))
        if all(r.get("type") == "Year" for r in rows):
            pairs = [f"{r.get('year') or r.get('name')}: {_step_metric_value(r, step)}" for r in rows[:5]]
            return f"{step.get('title') or 'Series'}: {', '.join(pairs)} {ref}.{tail}"
        summaries = []
        for eid, pts in list(by_entity.items())[:3]:
            pts_str = ", ".join(f"{yr}: {val}" for yr, val in pts[:5])
            summaries.append(f"{eid} ({pts_str})")
        return f"{'; '.join(summaries)} {ref}.{tail}"

    if kind == "trend":
        parts = []
        for row in rows[:3]:
            name = item_label(row)
            tot = format_value(row.get("total_papers"), "int") if row.get("total_papers") is not None else None
            cls = row.get("class")
            desc = f"{tot} papers" if tot and not vi else (f"{tot} bài" if tot else "")
            if cls:
                desc = f"{desc}, {cls}" if desc else str(cls)
            parts.append(f"{name} ({desc})" if desc else name)
        return f"{'; '.join(parts)} {ref}.{tail}"

    if kind == "growth":
        parts = []
        for row in rows[:3]:
            val = _step_metric_value(row, step)
            parts.append(f"{item_label(row)} ({val})" if val else item_label(row))
        return f"{'; '.join(parts)} {ref}.{tail}"

    if kind == "neighborhood":
        parts = []
        for row in rows[:4]:
            val = _step_metric_value(row, step)
            parts.append(f"{item_label(row)} ({val})" if val else item_label(row))
        total = int(step.get("total_count") or len(rows))
        if vi:
            return f"Các liên kết hàng đầu gồm {', '.join(parts)} (tổng {total}) {ref}.{tail}"
        return f"Top neighbors include {', '.join(parts)} ({total} total) {ref}.{tail}"

    if kind == "path":
        hops = [f"{r.get('source_name')} → {r.get('target_name')}" for r in rows[:4] if r.get("source_name")]
        return f"Connected via {'; '.join(hops)} {ref}." if hops else f"{step.get('title') or 'Path'} {ref}."

    if kind == "paper_list":
        top = rows[0]
        total = int(step.get("population_papers") or step.get("total_count") or len(rows))
        title = top.get("name") or top.get("title") or top.get("id")
        pid = top.get("id")
        cite = f" [{pid}]" if isinstance(pid, str) and _PAPER_ID_RE.fullmatch(pid) else ""
        if vi:
            return f"Có {total:,} bài báo khớp; đứng đầu là \"{title}\"{cite} {ref}.{tail}"
        return f"{total:,} matching papers; top paper is \"{title}\"{cite} {ref}.{tail}"

    if kind == "profile":
        row = rows[0]
        cnt = format_value(row.get("paper_count"), "int") if row.get("paper_count") is not None else "0"
        if vi:
            return f"{item_label(row)} có {cnt} bài báo {ref}."
        return f"{item_label(row)} has {cnt} papers {ref}."

    if kind == "community":
        row = rows[0]
        total = int(step.get("total_count") or len(rows))
        rep = row.get("community_report") or step.get("title") or "community"
        return f"{item_label(row)}: {rep} ({total:,} members) {ref}."

    if kind in ("context", "findings", "report"):
        top = rows[0]
        if "claim" in top:
            return f"{top['claim']} {ref}."
        pid = top.get("id")
        cite = f" [{pid}]" if isinstance(pid, str) and _PAPER_ID_RE.fullmatch(pid) else ""
        return f"{item_label(top)}{cite}: {str(top.get('excerpt') or '')[:180]} {ref}."

    val = _step_metric_value(rows[0], step)
    head = f"{item_label(rows[0])} ({val})" if val else item_label(rows[0])
    return f"{head} {ref}.{tail}"


def render_results(steps: list[dict[str, Any]], final_numbers: set[int], language: str) -> str:
    """One sentence per selected step from the rows (W4.4), or a missing-rows message when none exist."""
    selected = [
        step for step in steps
        if (not final_numbers or step["step"] in final_numbers)
        and step.get("status", "ok") == "ok" and not step.get("empty") and step.get("rows")
    ]
    if selected:
        return "\n".join(_sentence_for_step(step, language) for step in selected)
    notes = [f"- {s['note']} [step {s['step']}]" for s in steps if s.get("note") and s.get("tool") != "find"]
    notes = notes or [f"- {s['note']} [step {s['step']}]" for s in steps if s.get("note")]
    if notes:
        return "\n".join([message(language, "nothing"), *notes])
    return message(language, "no_summary")


# ── evidence labels ─────────────────────────────────────────────────────────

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


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for m in re.finditer(r"(?<=[.!?])\s+|\n+", text):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def label_answer_evidence(answer: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Separate citations from papers in the result (2026-11-26 product change)."""
    direct_by_step: dict[int, set[str]] = {}
    step_of_pid: dict[str, int] = {}
    result_papers: list[dict[str, Any]] = []
    for idx, st in enumerate(steps or [], start=1):
        try:
            sno = int(st.get("step", idx))
        except (TypeError, ValueError):
            sno = idx
        direct = _direct_paper_ids_for_step(st)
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
