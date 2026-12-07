"""One grounded answer writer for every question, its checks, and what is shown when they fail.

The model sees the results as a person would read them: the columns each tool declared,
with values already formatted (a share as "4.9%"), so every number it writes can be
looked up as written. The checks are the same for every question:

* each number appears in the results or the question (a comma or a point may mark decimals);
* each name of two or more capitalized words appears there, in any alphabet;
* a number in a list line about one row belongs to that row;
* paper citations and ``[step N]`` references exist, and no internal ID stands for a name.

A failed answer is rewritten once with the reasons. If it fails again, the rows are shown
as they are, laid out from the same column definitions.
"""

from __future__ import annotations

from collections import defaultdict
import json
import re
from typing import Any, Iterable
import unicodedata

from scientific_network.rag.grounding import (
    check_sentence_entity_numbers, entity_numbers_for_steps, find_raw_field_labels,
    period_bounds_for_step, step_allowed_numbers, step_row_blobs, step_totals_numbers,
)
from scientific_network.rag.llm import InvalidJSONError, LLMError

ANSWER_PROMPT_VERSION = "ask-answer-v1.1"
CURRENT_ANSWER_PROMPT = "ask-answer-hybrid-v2.1"

_ANSWER_SYSTEM = (
    "You write the answer to a question about AAAI and IJCAI main-track papers from 2021 to 2025, using ONLY the "
    "query results you are given.\n"
    "Write plain prose that answers the question. For a profile or a single yearly trend, include relevant yearly values. "
    "For a path, describe its links. Avoid field labels, headings and markdown lists.\n"
    "Rules:\n"
    "- Never state how many rows are shown or displayed, never count rows yourself, and never write 'the table has the "
    "rest' or 'N of M shown'.\n"
    "- In the results, an organization may be a university, company, institute or lab.\n"
    "- Copy the names of organizations, people, papers and methods exactly as the results spell them. Never "
    "translate a name, in any language.\n"
    "- Write in the same language as the question. Keep names of organizations, people, methods, tasks, datasets, "
    "topics and paper titles exactly as the results write them; do not translate them.\n"
    "- Copy only values that directly answer the question. Keep percentages and points as written. "
    "Write year endpoints rather than calculating durations. Never calculate totals or ratios.\n"
    "- End each sentence that states a result with [step N], and put [step N] after the sentence introducing a list. "
    "Use the column meanings to say what each value measures in plain words.\n"
    "- When the question asks how many papers match and a step gives population_papers, state population_papers "
    "directly as the matching paper count.\n"
    "- Cite a paper as [paper:...] with its full 'cite' value, only in a sentence about that one paper.\n"
    "- State any assumption that changes the answer. The application appends scope and caveats. Do not repeat them.\n"
    "- Rows that are tied, few or partial are still the answer: report them and say so. Only when the steps that "
    "should answer have no rows, or did not run, say plainly what is missing.\n"
    "- Never answer from your own knowledge and never guess."
)

_TEXT_ANSWER_SYSTEM = (
    "You write the answer to a question about AAAI and IJCAI main-track papers from 2021 to 2025, using ONLY the "
    "query results you are given.\n"
    "Format: start with ONE plain sentence that answers the question. For a ranking or list, then give at most five "
    "items. Otherwise write two to four short "
    "sentences. No headings, no bold, no closing summary.\n"
    "Rules:\n- Use prose without field labels or table-size claims.\n"
    "- In the results, an organization may be a university, company, institute or lab.\n"
    "- Copy the names of organizations, people, papers and methods exactly as the results spell them. Never "
    "translate a name, in any language.\n"
    "- Write in the same language as the question. Keep names of organizations, people, methods, tasks, datasets, "
    "topics and paper titles exactly as the results write them; do not translate them.\n"
    "- Copy numbers exactly as the results write them. Never calculate new ones (no sums, differences or ratios).\n"
    "- End each sentence that states a result with [step N], and put [step N] after the sentence introducing a list. "
    "Say what a value measures in plain words.\n"
    "- Cite a paper as [paper:...] with its full 'cite' value, only in a sentence about that one paper.\n"
    "- Summarize evidence at its own scope. Findings from different communities do not establish an overall ranking.\n"
    "- Rows that are tied, few or partial are still the answer: report them and say so. Only when the steps that "
    "should answer have no rows, or did not run, say plainly what is missing.\n"
    "- Never answer from your own knowledge and never guess."
)

_PAPER_ID_RE = re.compile(r"paper:(?:aaai|ijcai):\d{4}:[A-Za-z0-9_.-]*[A-Za-z0-9_-]")
_BRACKET_RE = re.compile(r"\[([^\[\]\n]+)\]")
_STEP_REF_RE = re.compile(r"\[\s*(?:steps?|bước)\s+(\d+)(?:\s*(?:,|and|và|&|-|–)\s*(\d+))*\s*\]", re.I)
_INTERNAL_ID_RE = re.compile(r"\b(?:method|task|dataset|organization|researcher|topic|venue):[\w.-]*\w")
_LIST_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)$")
_LIST_MARKER_RE = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+")
# Digits that are part of a name ("GPT-4", "3D", "N2") or an ordinal ("2nd") are not quantities.
_NUMBER_RE = re.compile(r"(?<![^\W_])(?<![^\W\d_]-)\d+(?:[.,]\d+)*(?![^\W\d_])")
_WORD_RE = re.compile(r"[^\W_][\w'’]*(?:[.\-][\w'’]+)*")
_CONNECTORS = frozenset({"of", "the", "and", "for", "de", "di", "la", "&"})
_FALSE_REST_RE = re.compile(
    r"\b(?:table\s+has\s+the\s+rest|table\s+containing\s+the\s+rest|"
    r"more\s+in\s+the\s+table|rest\s+(?:are|is)\s+in\s+the\s+table|table\s+has\s+no\s+more)\b",
    re.I,
)
_DISPLAYED_SIZE_RE = re.compile(
    r"\b(?:only|just)\s+\d[\d,]*\s+(?:rows?|items?|results?|entries|papers?|organizations?|researchers?|methods?|tasks?|datasets?|topics?)\s+"
    r"(?:are|is|were)?\s*(?:shown|displayed|listed|returned|included)\b"
    r"|\b(?:shows?|showing|display(?:s|ed|ing)?|lists?|listed)\s+(?:only\s+|just\s+|first\s+|top\s+)?\d[\d,]*\s+"
    r"(?:rows?|items?|results?|entries)\b"
    r"|\b\d[\d,]*\s+(?:rows?|items?|results?|entries)\s+(?:are|is|were)\s+(?:shown|displayed|listed|returned)\b",
    re.I,
)
_N_OF_M_CLAIM_RE = re.compile(
    r"\b(?:showing|shows?|show|displayed|display|listed|list|top|first|only)?\s*"
    r"(\d[\d,]*)\s+(?:out\s+)?of\s+(?:the\s+)?(\d[\d,]*)\b",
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


def writer_trace(
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    assumptions: list[str] | None = None,
    *,
    text_only: bool = False,
) -> dict[str, Any]:
    """The results as the writer reads them: only selected ``answer_steps`` plus assumptions."""
    selected = [s for s in steps if s.get("step") in final_numbers] if final_numbers else []
    if not selected:
        selected = [s for s in steps if s.get("tool") != "find" or s.get("status", "ok") != "ok" or s.get("empty")]
    shown = selected or steps

    def build(final_rows: int, earlier_rows: int) -> dict[str, Any]:
        out = []
        for step in shown:
            cap = final_rows if (not final_numbers or step["step"] in final_numbers) else earlier_rows
            cols = step.get("columns") or []
            table_rows = step.get("rows") or []
            rows_shown = len(table_rows)
            raw_total = step.get("total_count") if step.get("total_count") is not None else step.get("row_count")
            rows_total = max(int(raw_total or 0), rows_shown)
            rows = [display_row(r, cols) for r in table_rows[:cap]]
            entry: dict[str, Any] = {"step": step["step"], "result": step.get("title") or step.get("tool")}
            if not text_only:
                entry["result_kind"] = step.get("result_kind") or ""
                if step.get("metric"):
                    entry["metric"] = step["metric"]
                alternatives = _paper_alternatives(step)
                if alternatives:
                    entry["subject_match"] = "Each paper matches at least one selected subject. Joint matches were not measured."
            if step.get("status", "ok") != "ok" or step.get("empty"):
                entry["status"] = step.get("status") if step.get("status", "ok") != "ok" else "found nothing"
            if cols and not text_only:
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
            if not text_only and step.get("population_papers") is not None and step.get("result_kind") != "profile":
                entry["population_papers"] = step["population_papers"]
                entry["population_meaning"] = (
                    "distinct papers matching the query filters (state this when asked how many papers match)"
                )
            entry["rows_shown"] = rows_shown
            entry["rows_total"] = rows_total
            if rows:
                if len(rows) < rows_shown:
                    entry["rows_in_prompt"] = len(rows)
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
        subparts = re.split(r"\s+(?:in|at|on)\s+", phrase)
        for idx, sub in enumerate(subparts):
            if not multi_word(sub):
                continue
            words = sub.split()
            candidates = [sub]
            # The first word of a sentence is capitalized whether or not it belongs to the name.
            if starts_sentence and idx == 0:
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
    """In a list line that names one result row, every number must belong to that row.

    The number check alone passes a value copied from another row. Totals and thresholds a
    step states are allowed on any line.
    """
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
        # A name contained in a longer matched name is not a second mention.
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
    """An answer drawn from rows names one of them or gives one of their values. One that does
    neither says nothing about what was found, such as a claim that nothing was."""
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
    found = numbers_in(
        json.dumps([values, [s.get("shown") or s.get("population_papers") for s in shown]], ensure_ascii=False)
    ) - numbers_in(question)
    if any(number_readings(token) & found for token in re.findall(r"\d+(?:[.,]\d+)*", answer)):
        return []
    return ["the results are not empty, but the answer names none of their rows and gives none of their values"]


def check_table_size_claims(answer: str, trace: dict[str, Any]) -> list[str]:
    """Reject any sentence where the writer states a table size, 'N of M', or 'the table has the rest'."""
    errors: list[str] = []
    if _FALSE_REST_RE.search(answer):
        errors.append("do not claim the table has the rest")
    if _DISPLAYED_SIZE_RE.search(answer):
        errors.append("do not state how many rows are shown or displayed")
    caveat_pairs: set[tuple[int, int]] = set()
    for step in trace.get("steps") or []:
        for cav in step.get("caveats") or []:
            for m in _N_OF_M_CLAIM_RE.finditer(str(cav)):
                caveat_pairs.add((int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))))
    for m in _N_OF_M_CLAIM_RE.finditer(answer):
        n_val = int(m.group(1).replace(",", ""))
        m_val = int(m.group(2).replace(",", ""))
        if (n_val, m_val) not in caveat_pairs:
            errors.append(f"do not state table-size ratio '{m.group(0)}' (code adds truncation note when needed)")
    return list(dict.fromkeys(errors))


check_shown_claims = check_table_size_claims


def check_citations(answer: str, paper_ids: set[str]) -> list[str]:
    errors = []
    for bracket in _BRACKET_RE.findall(answer):
        tokens = [t.strip() for t in re.split(r"[,;]", bracket) if t.strip()]
        for token in tokens:
            if token.lower().startswith("paper") and token not in paper_ids:
                errors.append(f"citation {token} is not a paper in the results")
    errors += [f"paper {p} is not in the results" for p in _PAPER_ID_RE.findall(answer) if p not in paper_ids]
    return list(dict.fromkeys(errors))


def verify_answer(answer: str, trace: dict[str, Any], question: str, paper_ids: Iterable[str] = ()) -> list[str]:
    """Why the answer is not supported by ``trace``; empty when it is."""
    if not answer.strip():
        return ["the answer is empty"]
    stated = json.dumps(trace, ensure_ascii=False)
    # Step numbers, prompt truncation caps, and table counts are not facts to invent or copy as table sizes.
    facts = re.sub(r'"(?:step|rows_in_prompt|rows_shown)"\s*:\s*\d+', "", stated)
    allowed = numbers_in(facts) | numbers_in(question)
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
    errors += check_table_size_claims(answer, trace)
    return errors


_PLURAL_NOUNS = {
    "Organization": ("organizations", "tổ chức"),
    "Researcher": ("researchers", "nhà nghiên cứu"),
    "Paper": ("papers", "bài báo"),
    "Method": ("methods", "phương pháp"),
    "Task": ("tasks", "nhiệm vụ"),
    "Dataset": ("datasets", "bộ dữ liệu"),
    "Topic": ("topics", "chủ đề"),
    "Venue": ("venues", "hội nghị"),
    "Sector": ("sectors", "lĩnh vực"),
    "Year": ("years", "năm"),
}


def _step_row_noun(step: dict[str, Any], language: str) -> str:
    vi = language == "vi"
    kind = step.get("result_kind") or ""
    if kind == "paper_list" or step.get("tool") == "papers":
        return "bài báo" if vi else "papers"
    if kind == "neighborhood":
        return "liên kết" if vi else "neighbors"
    if kind == "community":
        return "thành viên" if vi else "members"
    if kind == "series":
        return "hàng" if vi else "rows"
    if kind in ("context", "findings", "report"):
        return "đoạn trích" if vi else "excerpts"
    rows = step.get("rows") or []
    first_type = rows[0].get("type") if rows and isinstance(rows[0], dict) else None
    if isinstance(first_type, str) and first_type in _PLURAL_NOUNS:
        return _PLURAL_NOUNS[first_type][1 if vi else 0]
    cols = step.get("columns") or []
    for col in cols:
        lbl = str(col.get("label") or "")
        if lbl in _PLURAL_NOUNS:
            return _PLURAL_NOUNS[lbl][1 if vi else 0]
    return "kết quả" if vi else "rows"


def truncation_footer(
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    language: str = "en",
) -> list[str]:
    """Emit 'N of M <row noun> shown [step k]' ONLY when rows_total > rows_shown."""
    lines: list[str] = []
    for step in steps:
        if final_numbers and step["step"] not in final_numbers:
            continue
        if step.get("status", "ok") != "ok" or step.get("empty"):
            continue
        rows = step.get("rows") or []
        rows_shown = len(rows)
        if rows_shown <= 0:
            continue
        raw_total = step.get("total_count") if step.get("total_count") is not None else step.get("row_count")
        rows_total = max(int(raw_total or 0), rows_shown)
        if rows_total <= rows_shown:
            continue
        noun = _step_row_noun(step, language)
        if language == "vi":
            lines.append(f"Hiển thị {rows_shown:,} trên {rows_total:,} {noun} [step {step['step']}].")
        else:
            lines.append(f"{rows_shown:,} of {rows_total:,} {noun} shown [step {step['step']}].")
    return lines


def _meter_call_tokens(llm: Any, base_tokens: int) -> int | None:
    if hasattr(llm, "tokens") and isinstance(llm.tokens, int):
        return int(llm.tokens) - base_tokens
    return None


# ── writing ─────────────────────────────────────────────────────────────────

_LIST_KINDS = {"ranking", "trend", "growth", "comparison", "series", "neighborhood", "paper_list", "community"}
_TEXT_TOOLS = {"search_text", "search_communities"}
_CITATION_KEYS = {"citations", "in_citations", "in_corpus_citations"}
_SUBJECT_FILTERS = {"topic_id": ("topics", "chủ đề"), "method_id": ("methods", "phương pháp"),
                    "task_id": ("tasks", "nhiệm vụ"), "dataset_id": ("datasets", "bộ dữ liệu")}
_ABSENCE_RE = re.compile(
    r"\b(?:no|zero|0|not a single|not any)\s+(?:(?:qualifying|matching|relevant|published|indexed|"
    r"retrieved|returned|recorded|coauthored)\s+){0,2}(?:papers?|publications?|studies|matches|results)\b"
    r"|\b(?:none of (?:the |these )?(?:papers?|publications?|studies|rows|matches|results)|none (?:were|are|use|match))\b"
    r"|\b(?:papers?|studies|publications?)\s+(?:were |are )?not\s+(?:found|published|returned)\b"
    r"|\b(?:did|does|do) not (?:contain|include|find|return)(?:\s+\w+){0,4}\s+"
    r"(?:papers?|studies|publications?|matches)\b"
    r"|\b(?:không có|không tìm thấy|0)\s+(?:\w+\s+){0,3}(?:bài báo|công bố|kết quả)\b",
    re.I,
)
_JOINT_MATCH_RE = re.compile(r"\b(?:together|jointly|simultaneously|both|đồng thời|cả hai)\b", re.I)
_EVIDENCE_LIMIT_RE = re.compile(
    r"\b(?:cannot|can't|do(?:es)? not)\s+(?:establish|determine|show|test|distinguish|tell)"
    r"|\b(?:không thể|không xác định)\b", re.I,
)


def is_list_step(step: dict[str, Any]) -> bool:
    return (step.get("status", "ok") == "ok" and not step.get("empty")
            and step.get("result_kind") in _LIST_KINDS and len(step.get("rows") or []) > 1)


def compact_trace(trace: dict[str, Any], listed: set[int] | None = None) -> dict[str, Any]:
    """Use positional cells plus one column header, rather than field labels on each row."""
    steps = []
    for step in trace["steps"]:
        cols = [c for c in step.get("columns", []) if c["key"] != "rank"]
        is_listed = step["step"] in (listed or ())
        if is_listed and step.get("result_kind") != "series":
            cols = [c for c in cols if c["key"] in {"name", "type", step.get("metric")}]
        labels = [c["label"] for c in cols]
        if any("cite" in row for row in step.get("rows", [])):
            labels.append("cite")
        entry = {k: v for k, v in step.items() if k not in {"columns", "rows", "population_meaning"}}
        if is_listed:
            entry["rows_rendered_below"] = True
        if step.get("rows") and not step.get("status"):
            # The tool note describes query execution and can contain counts that are not answer values.
            entry.pop("note", None)
        if labels:
            # A numeric descriptor is a column definition, not another result value.
            entry["columns"] = [
                c["label"] if re.search(r"\d", c["meaning"]) else c["meaning"] for c in cols
            ] + labels[len(cols):]
            rows = step.get("rows") or []
            cap = 5
            if is_listed and step.get("result_kind") not in {"comparison", "series"}:
                metric_label = next((c["label"] for c in cols if c["key"] == step.get("metric")), None)
                tied_first = len(rows) > 1 and metric_label and rows[0].get(metric_label) == rows[1].get(metric_label)
                cap = 2 if tied_first else 1
            if step.get("result_kind") in _LIST_KINDS and len(rows) > cap:
                rows = rows[:cap]
                entry["rows_in_prompt"] = len(rows)
            entry["rows"] = [" | ".join(str(row.get(key) or "–") for key in labels) for row in rows]
        elif step.get("rows"):
            entry["rows"] = step["rows"]
        steps.append(entry)
    return {**trace, "steps": steps}


def _series_items(step: dict[str, Any], language: str) -> list[str]:
    rows = step["rows"]
    first, last = period_bounds_for_step(step)
    args = step.get("args") or {}
    # The aggregate counts all matching papers by year before rendering or limiting groups.
    grouped_count = (step.get("tool") == "aggregate" and args.get("by") in {"year", "organization_year", "sector_year"}
                     and step.get("metric") == "paper_count" and step.get("row_count", len(rows)) == len(rows))
    points = defaultdict(dict)
    for row in rows:
        if type(row.get("year")) is int:
            name = step.get("title", "Publications") if args.get("by") == "year" else row.get("name", "")
            points[name][row["year"]] = _step_metric_value(row, step)
    output = []
    ref = f"[step {step['step']}]"
    omitted = False
    for name, series in list(points.items())[:5]:
        values = []
        for year in range(first, last + 1):
            value = series.get(year)
            if year not in series and grouped_count:
                value = "0 bài báo" if language == "vi" else "0 papers"
            if value is None:
                omitted = True
                continue
            values.append(f"{year}: {value}")
        if values:
            output.append(f"- {name} — {', '.join(values)} {ref}")
    if omitted:
        note = "Chỉ liệt kê các năm có dữ liệu." if language == "vi" else "Only years with reported values are listed."
        output.append(f"{note} {ref}")
    return output


def _item_cut(step: dict[str, Any]) -> tuple[int, int]:
    rows = step["rows"]
    cut = min(5, len(rows))
    metric = step.get("metric")
    value = rows[cut - 1].get(metric) if cut else None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return cut, 0
    end = cut
    while end < len(rows) and rows[end].get(metric) == value:
        end += 1
    cut = min(end, 10)
    return cut, end - cut


def render_step_items(step: dict[str, Any], language: str) -> list[str]:
    if step.get("result_kind") == "series":
        return _series_items(step, language)
    lines = []
    cut, tied = _item_cut(step)
    for row in step["rows"][:cut]:
        name = row.get("name") or row.get("title")
        if not name:
            continue
        value = _step_metric_value(row, step, language)
        pid = str(row.get("id", ""))
        ref = f"[{pid}]" if _PAPER_ID_RE.fullmatch(pid) else f"[step {step['step']}]"
        lines.append(f"- {name}{f' — {value}' if value else ''} {ref}")
    if tied:
        value = _step_metric_value(step["rows"][cut - 1], step, language)
        tie = (f"Còn {tied} kết quả cùng mức {value}" if language == "vi"
               else f"And {tied} more returned entries tied at {value}")
        lines.append(f"{tie} [step {step['step']}].")
    context = step.get("context_rows") or []
    metric = step.get("metric")
    if cut and cut + tied == len(step["rows"]) and metric:
        value = step["rows"][-1].get(metric)
        if (value is not None and context and context[0].get(metric) == value
                or "Entries tied with the last row are not shown." in (step.get("note") or "")):
            note = "Còn kết quả đồng hạng ngoài bảng." if language == "vi" else "The tie continues beyond the returned rows."
            lines.append(f"{note} [step {step['step']}].")
    return lines


def _absence_evidence(steps: list[dict[str, Any]]) -> set[tuple[str, int]]:
    """Only the exact scope sentence supplied by a zero-result execution."""
    return {
        (note.split(". ", 1)[0].rstrip("."), step["step"])
        for step in steps
        if step.get("tool") in {"aggregate", "papers"}
        and step.get("status") in {"empty", "ok"}
        and step.get("population_papers") == 0
        and not step.get("rows")
        and (note := str(step.get("note") or "")).startswith("No papers match ")
    }


def check_absence_claims(text: str, steps: list[dict[str, Any]]) -> list[str]:
    evidence = _absence_evidence(steps)
    for start, end in _sentence_spans(text):
        sentence = text[start:end].strip()
        if _ABSENCE_RE.search(sentence) and not any(
            sentence.rstrip(".") == f"{claim} [step {number}]" for claim, number in evidence
        ):
            return ["absence needs the exact measured scope and a zero-result step; otherwise state what the results establish"]
    return []


def _paper_alternatives(step: dict[str, Any]) -> list[tuple[str, str]]:
    if step.get("tool") != "papers":
        return []
    filters = (step.get("args") or {}).get("filters") or {}
    return [nouns for key, nouns in _SUBJECT_FILTERS.items()
            if isinstance(filters.get(key), list) and len(filters[key]) > 1 and not filters.get(f"{key[:-3]}_all")]


def check_paper_scope(text: str, steps: list[dict[str, Any]]) -> list[str]:
    if steps and all(_paper_alternatives(step) for step in steps):
        for start, end in _sentence_spans(text):
            sentence = text[start:end]
            if _JOINT_MATCH_RE.search(sentence) and not _EVIDENCE_LIMIT_RE.search(sentence):
                return ["the paper query matched alternatives and did not measure their intersection"]
    return []


def _annotation_lines(steps: list[dict[str, Any]], language: str) -> list[str]:
    has_citations = any(s.get("metric") in _CITATION_KEYS and s.get("rows") for s in steps)
    if has_citations:
        scope = ("Lượt trích dẫn chỉ tính các bài trích dẫn trong bộ sưu tập AAAI và IJCAI (2021–2025)." if language == "vi"
                 else "Citation counts include only citing papers in the AAAI and IJCAI collection (2021–2025).")
    else:
        scope = ("Bộ sưu tập gồm các bài báo AAAI và IJCAI từ 2021 đến 2025." if language == "vi"
                 else "The collection covers AAAI and IJCAI proceedings from 2021 to 2025.")
    caveats = dict.fromkeys(
        "Sub-units were excluded from the collaborator results."
        if c.startswith("Excluded PART_OF sub-units from collaborator results:") else c
        for step in steps for c in step.get("caveats") or []
    )
    for step in steps:
        if not step.get("rows"):
            continue
        for en, vi in _paper_alternatives(step):
            note = (f"Truy vấn chỉ yêu cầu khớp một trong các {vi} được chọn" if language == "vi"
                    else f"This query matches any of the selected {en} and does not test whether a paper matches them all")
            caveats[f"{note} [step {step['step']}]."] = None
    return ([scope] if any(s.get("rows") and s.get("tool") not in _TEXT_TOOLS for s in steps) else []) + list(caveats)


def _list_context(step: dict[str, Any], language: str) -> str:
    if step.get("result_kind") == "neighborhood":
        labels = (step.get("args") or {}).get("target_labels")
        if isinstance(labels, list) and len(labels) == 1 and labels[0] in _PLURAL_NOUNS:
            noun = _PLURAL_NOUNS[labels[0]][1 if language == "vi" else 0]
            return f"{'Liên kết đến' if language == 'vi' else 'Linked'} {noun} [step {step['step']}]."
    return ""


def check_hybrid_prose(text: str, steps: list[dict[str, Any]], question: str) -> list[str]:
    question_values = numbers_in(question)
    allowed = question_values.union(*(step_allowed_numbers(s) for s in steps))
    shared = question_values.union(*(step_totals_numbers(s) for s in steps))
    shared |= numbers_in(json.dumps([s.get("caveats") or [] for s in steps], ensure_ascii=False))
    errors = [f"number {n} is not in the selected rows or totals" for n in unsupported_numbers(text, allowed)]
    for mismatch in check_sentence_entity_numbers(text, entity_numbers_for_steps(steps), shared):
        errors.append(f"use the row's own values: {mismatch}")
    for start, end in _sentence_spans(text):
        sentence = text[start:end]
        refs = {int(n) for match in _STEP_REF_RE.finditer(sentence) for n in re.findall(r"\d+", match[0])}
        values = {float(row[key]) for step in steps if not refs or step["step"] in refs
                  for row in step.get("rows", []) for key in _CITATION_KEYS
                  if isinstance(row.get(key), (int, float)) and not isinstance(row[key], bool)}
        if values:
            errors.extend(f"{n} is not a citation count in the cited rows"
                          for n in re.findall(r"\b(\d+(?:[.,]\d+)*)\s+(?:in-corpus\s+)?citations?\b", sentence, re.I)
                          if not _supported(n, values | question_values))
    known = [question, _ALWAYS_KNOWN, *(str(s.get("title") or "") for s in steps)]
    for step in steps:
        known.extend(step_row_blobs(step))
    errors.extend(f"name {name!r} is not in the selected results" for name in unsupported_names(text, "\n".join(known)))
    errors.extend(f"do not copy field label {label}" for label in find_raw_field_labels(text))
    return errors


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
    steps = [s for s in steps if not final_numbers or s["step"] in final_numbers]
    text_only = bool(steps) and all(s.get("tool") in _TEXT_TOOLS for s in steps)
    listed = [s for s in steps if is_list_step(s)]
    trace = writer_trace(steps, final_numbers, assumptions=assumptions, text_only=text_only)
    for entry in trace["steps"]:
        entry.pop("caveats", None)
    paper_ids = {p for s in steps for p in s.get("paper_ids") or []}
    system = _TEXT_ANSWER_SYSTEM if text_only else _ANSWER_SYSTEM
    if text_only and all(s.get("tool") == "search_communities" for s in steps):
        system += ("\nDescribe themes as findings from the retrieved community reports. "
                   "Do not compare counts across reports or infer a collection-wide rank.")
    system += (
        "\nIf a query measured a different scope, say what is missing. Claim absence only by copying a "
        "zero-result query's exact 'No papers match …' sentence with its step reference before the period."
    )
    if listed:
        system += ("\nFor results marked rows_rendered_below, give the leading finding, at most one "
                   "comparison or pattern, and any evidence limit. The application lists the rows. "
                   "Do not repeat the ranking or name runners-up. Leave the ordering and ties to the items "
                   "below. Answer directly from any other relevant results.")
    version = CURRENT_ANSWER_PROMPT + ("-text" if text_only else "")
    additions = [line for step in listed for line in [_list_context(step, language), *render_step_items(step, language)] if line]
    annotations = _annotation_lines(steps, language)
    additions.extend(annotations)
    additions.extend(truncation_footer(listed, final_numbers, language))
    annotations_normalized = {_norm(line) for line in annotations}
    asked = f"{question}\n{standalone}" if standalone and standalone != question else question
    user = f"Question: {question}\n"
    if asked != question:
        user += f"It means: {standalone}\n"
    listed_ids = {s["step"] for s in listed}
    prompt_trace = trace if text_only else compact_trace(trace, listed_ids)
    user += f"Results:\n{json.dumps(prompt_trace, ensure_ascii=False, separators=(',', ':'))}"
    zero_claims = sorted(_absence_evidence(steps), key=lambda item: item[1])
    if zero_claims:
        statements = "\n".join(f"{claim} [step {number}]." for claim, number in zero_claims)
        user += f"\nFor a zero-result query, use this exact scope statement when relevant:\n{statements}"
    base_tokens = int(llm.tokens) if hasattr(llm, "tokens") and isinstance(llm.tokens, int) else 0
    fallback_tokens = 0
    errors: list[str] = []
    for attempt in (0, 1):
        retry = "" if attempt == 0 else (
            f"\n\nYour previous answer was rejected: {'; '.join(errors[:6])}. Write it again using only numbers and "
            "names exactly as the results write them, and do not state how many rows are shown."
        )
        try:
            result = llm.complete(
                prompt_version=version if attempt == 0 else f"{version}-retry",
                system=system, user=user + retry, max_tokens=700,
            )
            if not getattr(result, "cache_hit", False):
                fallback_tokens += int(getattr(result, "prompt_tokens", 0) or 0) + int(
                    getattr(result, "completion_tokens", 0) or 0
                )
        except InvalidJSONError as exc:
            fallback_tokens += int(getattr(exc, "prompt_tokens", 0) or 0) + int(
                getattr(exc, "completion_tokens", 0) or 0
            )
            errors = [str(exc)]
            continue
        except LLMError as exc:
            errors = [str(exc)]
            continue
        text = result.content.strip()
        if listed:
            text = "\n".join(line for line in text.splitlines() if not _LIST_LINE_RE.match(line)).strip()
        for start, end in reversed(_sentence_spans(text)):
            if _norm(_STEP_REF_RE.sub("", text[start:end])) in annotations_normalized:
                text = text[:start] + text[end:]
        text = text.strip()
        errors = (
            verify_answer(text, trace, asked, paper_ids)
            + check_hybrid_prose(text, steps, asked)
            + check_absence_claims(text, steps)
            + check_paper_scope(text, steps)
            + check_results_used(text, steps, trace, asked)
        )
        if not errors:
            final_text = "\n".join([text, *additions])
            w_tok = _meter_call_tokens(llm, base_tokens)
            return {
                "answer": final_text,
                "source": "model",
                "errors": [],
                "attempts": attempt + 1,
                "writer_tokens": fallback_tokens if w_tok is None else w_tok,
                "prompt_version": version,
            }
    w_tok = _meter_call_tokens(llm, base_tokens)
    fallback_steps = [s for s in steps if s["step"] not in listed_ids]
    fallback = (render_results(fallback_steps, final_numbers, language, with_footer=False)
                if not listed or any(s.get("rows") for s in fallback_steps) else "")
    return {
        "answer": "\n".join([line for line in [fallback, *additions] if line]),
        "source": "fallback",
        "errors": errors,
        "attempts": 2,
        "writer_tokens": fallback_tokens if w_tok is None else w_tok,
        "prompt_version": version,
    }


def _step_metric_value(row: dict[str, Any], step: dict[str, Any], language: str = "en") -> str | None:
    metric = step.get("metric")
    cols = step.get("columns") or []
    col_by_key = {c["key"]: c for c in cols if "key" in c}
    keys = [metric] if metric else []
    keys += [k for k in col_by_key if k not in ("name", "rank", "type", "excerpt", "year", metric)]
    for key in keys:
        if key and key in row and row[key] is not None:
            fmt = col_by_key.get(key, {}).get("format", "text")
            val = format_value(row[key], fmt)
            if val:
                if key in ("paper_count", "total_papers") and "papers" not in val:
                    return f"{val} {'bài báo' if language == 'vi' else 'paper' if row[key] == 1 else 'papers'}"
                if key in ("citations", "in_citations", "in_corpus_citations"):
                    return f"{val} {'citation' if row[key] == 1 else 'citations'}"
                if key == "support_count":
                    return f"{val} {'bài báo chung' if language == 'vi' else 'shared paper' if row[key] == 1 else 'shared papers'}"
                if key == "community_report":
                    return re.sub(r"^Community report\s*:\s*", "", val, flags=re.I)
                return val
    return None


def _sentence_for_step(step: dict[str, Any], language: str) -> str:
    """One concise sentence for a selected step based on its result_kind (W4.4)."""
    n = step["step"]
    kind = step.get("result_kind") or ""
    rows = step.get("rows") or []
    vi = language == "vi"
    ref = f"[step {n}]"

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
            return (
                f"{first} đứng đầu với {v0} {ref}." if vi and v0 else
                f"{first} leads with {v0} {ref}." if v0 else
                f"{first} {ref}."
            )
        others = ", ".join(parts[1:])
        if vi:
            return (
                f"{first} dẫn đầu với {v0}, tiếp theo là {others} {ref}." if v0
                else f"{first} đứng đầu, tiếp theo là {others} {ref}."
            )
        return (
            f"{first} leads with {v0}, followed by {others} {ref}." if v0
            else f"{first} leads, followed by {others} {ref}."
        )

    if kind == "comparison":
        parts = []
        for row in rows[:5]:
            val = _step_metric_value(row, step)
            parts.append(f"{item_label(row)} ({val})" if val else item_label(row))
        return f"So sánh: {', '.join(parts)} {ref}." if vi else f"Comparison: {', '.join(parts)} {ref}."

    if kind == "series":
        if all(r.get("type") == "Year" for r in rows):
            pairs = [f"{r.get('year') or r.get('name')}: {_step_metric_value(r, step)}" for r in rows[:5]]
            return f"{step.get('title') or 'Series'}: {', '.join(pairs)} {ref}."
        by_entity: dict[str, list[tuple[Any, str | None]]] = {}
        for row in rows:
            eid = item_label(row)
            yr = row.get("year") or row.get("id")
            val = _step_metric_value(row, step)
            by_entity.setdefault(eid, []).append((yr, val))
        summaries = []
        for eid, pts in list(by_entity.items())[:3]:
            pts_str = ", ".join(f"{yr}: {val}" for yr, val in pts[:5])
            summaries.append(f"{eid} ({pts_str})")
        return f"{'; '.join(summaries)} {ref}."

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
        return f"{'; '.join(parts)} {ref}."

    if kind == "growth":
        parts = []
        for row in rows[:3]:
            val = _step_metric_value(row, step)
            parts.append(f"{item_label(row)} ({val})" if val else item_label(row))
        return f"{'; '.join(parts)} {ref}."

    if kind == "neighborhood":
        parts = []
        for row in rows[:4]:
            val = _step_metric_value(row, step)
            parts.append(f"{item_label(row)} ({val})" if val else item_label(row))
        total = int(step.get("total_count") or len(rows))
        if vi:
            return f"Các liên kết hàng đầu gồm {', '.join(parts)} (tổng {total}) {ref}."
        return f"Top neighbors include {', '.join(parts)} ({total} total) {ref}."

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
            return f"Có {total:,} bài báo khớp; đứng đầu là \"{title}\"{cite} {ref}."
        return f"{total:,} matching papers; top paper is \"{title}\"{cite} {ref}."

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
    return f"{head} {ref}."


def render_results(steps: list[dict[str, Any]], final_numbers: set[int], language: str, *, with_footer: bool = True) -> str:
    """One sentence per selected step from the rows (W4.4), or a missing-rows message when none exist."""
    selected = [
        step for step in steps
        if (not final_numbers or step["step"] in final_numbers)
        and step.get("status", "ok") == "ok" and not step.get("empty") and step.get("rows")
    ]
    if selected:
        sentences = [_sentence_for_step(step, language) for step in selected]
        footer = truncation_footer([s for s in selected if is_list_step(s)], final_numbers, language) if with_footer else []
        return "\n".join([*sentences, *footer])
    notes = [f"- {s['note']} [step {s['step']}]" for s in steps if s.get("note") and s.get("tool") != "find"]
    notes = notes or [f"- {s['note']} [step {s['step']}]" for s in steps if s.get("note")]
    if notes:
        return "\n".join([message(language, "no_summary"), *notes])
    return message(language, "nothing")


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
    """Separate citations from papers in the result (2026-11-26 product change).

    - ``citations``: a paper ID written next to a sentence, where a step returns that paper as
      its own row (a paper list or an abstract excerpt). Only these are shown as citations.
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
