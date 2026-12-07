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

import json
import re
from typing import Any, Iterable
import unicodedata

from scientific_network.rag.llm import LLMError

ANSWER_PROMPT_VERSION = "ask-answer-v1"
CURRENT_ANSWER_PROMPT = ANSWER_PROMPT_VERSION

_ANSWER_SYSTEM = (
    "You write the answer to a question about AAAI and IJCAI main-track papers from 2021 to 2025, using ONLY the "
    "query results you are given.\n"
    "Format: start with ONE plain sentence that answers the question. For a ranking or list, then give at most five "
    "items as '- Name: values', and say the table has the rest when there are more. Otherwise write two to four short "
    "sentences. No headings, no bold, no closing summary.\n"
    "Rules:\n"
    "- In the results, an organization may be a university, company, institute or lab.\n"
    "- Copy the names of organizations, people, papers and methods exactly as the results spell them. Never "
    "translate a name, in any language.\n"
    "- Write in the same language as the question. Keep names of organizations, people, methods, tasks, datasets, "
    "topics and paper titles exactly as the results write them; do not translate them.\n"
    "- Copy numbers exactly as the results write them. Never calculate new ones (no sums, differences or ratios).\n"
    "- End each sentence that states a result with [step N], and put [step N] after the sentence introducing a list. "
    "Say what a value measures in plain words.\n"
    "- Cite a paper as [paper:...] with its full 'cite' value, only in a sentence about that one paper.\n"
    "- Mention a note or caveat when it changes how to read a number (a restriction, a minimum, an incomplete set).\n"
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
_CONNECTORS = frozenset({"of", "the", "and", "for", "in", "on", "at", "de", "di", "la", "&"})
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
        "coverage": "I could only answer part of the request.",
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
        "coverage": "Tôi chỉ trả lời được một phần yêu cầu.",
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


def writer_trace(steps: list[dict[str, Any]], final_numbers: set[int]) -> dict[str, Any]:
    """The results as the writer reads them, within the prompt budget.

    Lookups of names are left out once a query ran on what they found.
    """
    searched = [s for s in steps if s.get("tool") != "find" or s.get("status", "ok") != "ok" or s.get("empty")]
    shown = searched or steps

    def build(final_rows: int, earlier_rows: int) -> dict[str, Any]:
        out = []
        for step in shown:
            cap = final_rows if step["step"] in final_numbers else earlier_rows
            rows = [display_row(r, step.get("columns") or []) for r in (step.get("rows") or [])[:cap]]
            entry: dict[str, Any] = {"step": step["step"], "result": step.get("title") or step.get("tool")}
            if step.get("status", "ok") != "ok" or step.get("empty"):
                entry["status"] = step.get("status") if step.get("status", "ok") != "ok" else "found nothing"
            for key in ("note", "caveats"):
                if step.get(key):
                    entry[key] = step[key]
            if step.get("details", {}).get("summary"):
                entry["summary"] = step["details"]["summary"]
            if rows:
                total = step.get("total_count") or step.get("row_count")
                if total and total > len(rows):
                    entry["shown"] = f"{len(rows)} of {total}"
                entry["rows"] = rows
            out.append(entry)
        return {"steps": out}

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


def unsupported_names(text: str, known: str) -> list[str]:
    corpus = f" {_norm(known)} "

    def stated(name: str) -> bool:
        normed = _norm(name)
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
    found = numbers_in(json.dumps([values, [s.get("shown") for s in shown]], ensure_ascii=False)) - numbers_in(question)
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


def verify_answer(answer: str, trace: dict[str, Any], question: str, paper_ids: Iterable[str] = ()) -> list[str]:
    """Why the answer is not supported by ``trace``; empty when it is."""
    if not answer.strip():
        return ["the answer is empty"]
    stated = json.dumps(trace, ensure_ascii=False)
    # Step numbers and positions are not facts about the results.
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
    return errors


# ── writing ─────────────────────────────────────────────────────────────────

def write_answer(
    question: str,
    steps: list[dict[str, Any]],
    llm: Any,
    *,
    final_numbers: set[int],
    language: str = "en",
    standalone: str | None = None,
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    """The model's answer if it passes the checks (one retry), else the retrieved rows."""
    if limitations:
        intro = " ".join([message(language, "coverage"), *limitations])
        return {"answer": render_results(steps, final_numbers, language, intro=intro),
                "source": "fallback", "errors": [], "attempts": 0}
    trace = writer_trace(steps, final_numbers)
    paper_ids = {p for s in steps for p in s.get("paper_ids") or []}
    asked = f"{question}\n{standalone}" if standalone and standalone != question else question
    user = f"Question: {question}\n"
    if asked != question:
        user += f"It means: {standalone}\n"
    user += f"Results:\n{json.dumps(trace, ensure_ascii=False, separators=(',', ':'))}"
    errors: list[str] = []
    for attempt in (0, 1):
        retry = "" if attempt == 0 else (
            f"\n\nYour previous answer was rejected: {'; '.join(errors[:6])}. Write it again using only numbers and "
            "names exactly as the results write them."
        )
        try:
            result = llm.complete(
                prompt_version=ANSWER_PROMPT_VERSION if attempt == 0 else f"{ANSWER_PROMPT_VERSION}-retry",
                system=_ANSWER_SYSTEM, user=user + retry, max_tokens=700,
            )
        except LLMError as exc:
            errors = [str(exc)]
            continue
        text = result.content.strip()
        errors = verify_answer(text, trace, asked, paper_ids) + check_results_used(text, steps, trace, asked)
        if not errors:
            return {"answer": text, "source": "model", "errors": [], "attempts": attempt + 1}
    return {"answer": render_results(steps, final_numbers, language), "source": "fallback", "errors": errors,
            "attempts": 2}


def render_results(steps: list[dict[str, Any]], final_numbers: set[int], language: str, *, intro: str = "") -> str:
    """The retrieved rows laid out from their column definitions, for when prose cannot be checked."""
    lines: list[str] = []
    for step in steps:
        if step["step"] not in final_numbers or step.get("status", "ok") != "ok" or step.get("empty"):
            continue
        lines.append(f"{step.get('title') or step.get('tool')} [step {step['step']}]:")
        columns = step.get("columns") or []
        for row in (step.get("rows") or [])[:5]:
            if "claim" in row:
                lines.append(f"- {row['claim']}")
                continue
            if "source_name" in row:
                lines.append(f"- {row['source_name']} — {str(row['relation']).replace('_', ' ').lower()} → {row['target_name']}")
                continue
            values = []
            for item in columns:
                if item["key"] in ("name", "rank", "type", "excerpt") or item["key"] not in row:
                    continue
                text = format_value(row[item["key"]], item.get("format", "text"))
                if text:
                    values.append(f"{item['label']}: {text}")
            name = row.get("name") or row.get("id")
            lines.append(f"- {name}" + (f" ({'; '.join(values[:4])})" if values else ""))
    if lines:
        return "\n".join([intro or message(language, "no_summary"), *lines])
    notes = [f"- {s['note']} [step {s['step']}]" for s in steps if s.get("note") and s.get("tool") != "find"]
    notes = notes or [f"- {s['note']} [step {s['step']}]" for s in steps if s.get("note")]
    return "\n".join([message(language, "nothing"), *notes])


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
