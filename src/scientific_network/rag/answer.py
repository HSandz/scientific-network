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

from scientific_network.rag.llm import InvalidJSONError, LLMError

ANSWER_PROMPT_VERSION = "ask-answer-v2"
CURRENT_ANSWER_PROMPT = ANSWER_PROMPT_VERSION
_TEXT_PROMPT_VERSION = "ask-answer-v1.1"
_TEXT_TOOLS = frozenset({"search_text", "search_communities"})
_TEXT_KINDS = frozenset({"context", "findings", "report"})
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z0-9_.-]+)\}")
_MAX_ROWS_V2 = 5

_ANSWER_V2_SYSTEM = (
    "You write ONLY the short 1-2 sentence lead for an answer about AAAI and IJCAI main-track papers (2021-2025).\n"
    "Code renders the item list and row counts below your lead, so do NOT list all items or state table size.\n"
    "Reply with ONE JSON object matching the schema:\n"
    '{"lead": "1-2 short sentences in the user\'s language using {a}, {n}, etc.", '
    '"refs": {"a": [step, row_or_null, "field"]}, "notes": []}\n'
    "Rules:\n"
    "- NEVER write literal result entity names or numbers inside 'lead' — put {placeholders} in 'lead' AND map every "
    'placeholder in \'refs\' to [step, 0-based row, "field"]. Every key in \'refs\' MUST appear as {key} inside \'lead\'.\n'
    "- Use 0-based integer row index (0, 1, ...) for every row field; use null ONLY with field \"population_papers\".\n"
    "- Cite each step's main metric (e.g. citations, betweenness, share, paper_count) with valid fields from that step.\n"
    "- Use short lowercase placeholder keys like {a}, {b}, {n}, {m}.\n"
    "- Check that step and field match the same step's columns in Results (never mix fields across steps).\n"
    "- In 'lead', only corpus years (2021-2025) and numbers from the question may appear outside {}; every other number "
    "and every result name MUST be a {placeholder}. Do not add '%' after a share placeholder.\n"
    "- Write NO [step N] brackets and NO bullet lists; code adds items and [step N] footnotes.\n"
    "- Keep names inside {} (never translate entity names, even in Vietnamese).\n"
    "- Leave 'notes' as [] unless 'assumptions' is present; do NOT copy caveats or raw numbers into 'notes'.\n"
    "Examples:\n"
    '1) {"lead": "{a} leads with {n} papers.", "refs": {"a": [1, 0, "name"], "n": [1, 0, "paper_count"]}, "notes": []}\n'
    '2) {"lead": "AAAI published {n} papers in 2023.", "refs": {"n": [2, null, "population_papers"]}, "notes": []}'
)


def _selected_steps(steps: list[dict[str, Any]], final_numbers: set[int]) -> list[dict[str, Any]]:
    selected = [s for s in steps if s.get("step") in final_numbers] if final_numbers else []
    if not selected:
        selected = [s for s in steps if s.get("tool") != "find" or s.get("status", "ok") != "ok" or s.get("empty")]
    return selected or steps


def _is_text_turn(steps: list[dict[str, Any]], final_numbers: set[int]) -> bool:
    selected = [
        s for s in _selected_steps(steps, final_numbers)
        if s.get("status", "ok") == "ok" and not s.get("empty") and s.get("rows")
    ]
    if not selected:
        return True
    return all(s.get("tool") in _TEXT_TOOLS or s.get("result_kind") in _TEXT_KINDS for s in selected)


def _table_counts(step: dict[str, Any]) -> tuple[int, int]:
    rows = step.get("rows") or []
    rows_shown = len(rows)
    raw_total = step.get("total_count") if step.get("total_count") is not None else step.get("row_count")
    rows_total = max(int(raw_total or 0), rows_shown)
    return rows_shown, rows_total


def _col_unit(key: str, val: Any, col: dict[str, str], language: str) -> str:
    vi = language == "vi"
    is_one = isinstance(val, (int, float)) and not isinstance(val, bool) and abs(float(val) - 1.0) < 1e-9
    units_en = {
        "paper_count": "paper" if is_one else "papers",
        "total_papers": "paper" if is_one else "papers",
        "recent_window_papers": "recent paper" if is_one else "recent papers",
        "citations": "citation inside the corpus" if is_one else "citations inside the corpus",
        "in_citations": "citation inside the corpus" if is_one else "citations inside the corpus",
        "in_corpus_citations": "citation inside the corpus" if is_one else "citations inside the corpus",
        "support_count": "shared paper" if is_one else "shared papers",
        "degree": "neighbor" if is_one else "neighbors",
        "betweenness": "betweenness centrality",
        "pagerank": "PageRank centrality",
        "eigenvector": "eigenvector centrality",
        "strength": "weighted degree",
        "share": "of papers",
        "share_change": "of share",
        "share_delta": "of share",
        "count_change": "paper change",
        "cagr_of_share": "compound yearly growth of share",
        "slope_of_share": "yearly share slope",
        "lift": "specialization lift",
        "rca": "RCA",
        "ppr_score": "PPR score",
    }
    units_vi = {
        "paper_count": "bài báo",
        "total_papers": "bài báo",
        "recent_window_papers": "bài báo gần đây",
        "citations": "trích dẫn trong tập dữ liệu",
        "in_citations": "trích dẫn trong tập dữ liệu",
        "in_corpus_citations": "trích dẫn trong tập dữ liệu",
        "support_count": "bài báo chung",
        "degree": "liên kết",
        "betweenness": "độ trung tâm betweenness",
        "pagerank": "độ trung tâm PageRank",
        "eigenvector": "độ trung tâm eigenvector",
        "strength": "bậc có trọng số",
        "share": "tỷ lệ bài báo",
        "share_change": "thay đổi tỷ lệ",
        "share_delta": "thay đổi tỷ lệ",
        "count_change": "thay đổi số bài",
        "cagr_of_share": "tăng trưởng kép hàng năm",
        "slope_of_share": "độ dốc tỷ lệ hàng năm",
        "lift": "mức chuyên biệt",
        "rca": "RCA",
        "ppr_score": "điểm PPR",
    }
    table = units_vi if vi else units_en
    if key in table:
        return table[key]
    return str(col.get("meaning") or col.get("label") or key)


def _format_measure_with_unit(
    key: str,
    raw_val: Any,
    col: dict[str, str],
    language: str,
    *,
    signed: bool = False,
) -> str | None:
    fmt = col.get("format", "text")
    text = format_value(raw_val, fmt)
    if text in (None, "", "undefined"):
        return None
    if language == "vi" and fmt == "share_change" and text.endswith(" points"):
        text = text.removesuffix(" points") + " điểm"
    if signed and isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool) and raw_val > 0 and not text.startswith("+"):
        text = f"+{text}"
    unit = _col_unit(key, raw_val, col, language)
    if language == "vi" and key in ("share_change", "share_delta"):
        unit = "tỷ lệ"
    if fmt == "times" and key == "lift":
        return text
    return f"{text} {unit}".strip() if unit else text


def _series_step_label(step: dict[str, Any]) -> str:
    title = str(step.get("title") or step.get("tool") or f"Step {step['step']}")
    if ": " in title:
        title = title.split(": ", 1)[1]
    title = re.sub(r",?\s*years?\s+\d{4}\s+to\s+\d{4}\s*$", "", title, flags=re.I).strip()
    return title or f"Step {step['step']}"


def _render_series_group(
    series_steps: list[dict[str, Any]],
    language: str,
) -> list[str]:
    vi = language == "vi"
    missing_lbl = "thiếu" if vi else "missing"
    all_years = sorted(
        {
            int(r["year"])
            for s in series_steps
            for r in (s.get("rows") or [])
            if isinstance(r, dict) and r.get("year") is not None
        }
    )

    def fmt_year_point(row: dict[str, Any], measure: str, col: dict[str, str], *, short_unit: bool) -> str:
        val = row.get(measure)
        fmt = col.get("format", "text")
        text = format_value(val, fmt)
        if text in (None, "", "undefined"):
            return missing_lbl
        if short_unit and measure == "paper_count":
            return f"{text} {'bài' if vi else ('paper' if val == 1 else 'papers')}"
        if short_unit and measure == "share":
            return text
        unit = _col_unit(measure, val, col, language)
        return f"{text} {unit}".strip()

    if len(series_steps) > 1:
        lines: list[str] = []
        raw_labels = [_series_step_label(s) for s in series_steps]
        for s, label in zip(series_steps, raw_labels):
            cols = {c["key"]: c for c in (s.get("columns") or []) if "key" in c}
            measure = s.get("metric") or "paper_count"
            col = cols.get(measure, {"key": measure, "label": measure, "format": "int"})
            by_year = {
                int(r["year"]): r
                for r in (s.get("rows") or [])
                if isinstance(r, dict) and r.get("year") is not None
            }
            years = all_years or sorted(by_year)
            pts = [
                f"{y}: {fmt_year_point(by_year[y], measure, col, short_unit=True) if y in by_year else missing_lbl}"
                for y in years
            ]
            lines.append(f"- {label}: {', '.join(pts)} [step {s['step']}]")
        return lines

    step = series_steps[0]
    rows = [r for r in (step.get("rows") or []) if isinstance(r, dict)]
    cols = {c["key"]: c for c in (step.get("columns") or []) if "key" in c}
    measure = step.get("metric") or "paper_count"
    col = cols.get(measure, {"key": measure, "label": measure, "format": "int"})

    if rows and all(r.get("type") == "Year" or str(r.get("name", "")).isdigit() for r in rows):
        by_year = {int(r["year"]): r for r in rows if r.get("year") is not None}
        if not by_year:
            return []
        min_y, max_y = min(by_year), max(by_year)
        years = list(range(min_y, max_y + 1)) if (max_y - min_y) <= 6 else sorted(by_year)
        out: list[str] = []
        for y in years[:5]:
            if y in by_year:
                val_txt = fmt_year_point(by_year[y], measure, col, short_unit=False)
                out.append(f"- {y}: {val_txt} [step {step['step']}]")
            else:
                out.append(f"- {y}: {missing_lbl} [step {step['step']}]")
        return out

    by_entity: dict[str, dict[int, dict[str, Any]]] = {}
    for r in rows:
        ename = str(r.get("name") or r.get("id") or "")
        yr = r.get("year")
        if not ename or yr is None:
            continue
        by_entity.setdefault(ename, {})[int(yr)] = r
    years = all_years or sorted({y for pts in by_entity.values() for y in pts})
    out = []
    for ename, pts_map in list(by_entity.items())[:5]:
        pts = [
            f"{y}: {fmt_year_point(pts_map[y], measure, col, short_unit=True) if y in pts_map else missing_lbl}"
            for y in years
        ]
        out.append(f"- {ename}: {', '.join(pts)} [step {step['step']}]")
    return out


def render_step_items(
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    language: str = "en",
) -> list[str]:
    """Deterministically render structured result items in table order with column meanings."""
    selected = [
        s for s in _selected_steps(steps, final_numbers)
        if s.get("status", "ok") == "ok" and not s.get("empty") and s.get("rows")
        and not (s.get("tool") in _TEXT_TOOLS or s.get("result_kind") in _TEXT_KINDS)
    ]
    if not selected:
        return []

    vi = language == "vi"
    non_series_count = sum(1 for s in selected if s.get("result_kind") != "series")
    default_limit = 3 if non_series_count >= 3 else 5

    series_steps = [s for s in selected if s.get("result_kind") == "series"]
    series_rendered = False
    lines: list[str] = []

    for step in selected:
        kind = step.get("result_kind") or ""
        if kind == "series":
            if not series_rendered:
                lines.extend(_render_series_group(series_steps, language))
                series_rendered = True
            continue

        k = step["step"]
        ref = f"[step {k}]"
        rows = [r for r in (step.get("rows") or []) if isinstance(r, dict)][:default_limit]
        cols = {c["key"]: c for c in (step.get("columns") or []) if "key" in c}
        metric = step.get("metric")

        if kind in ("ranking", "comparison"):
            for row in rows:
                name = str(row.get("name") or row.get("id") or "")
                m_key = metric if (metric and metric in row and row[metric] is not None) else None
                if not m_key:
                    m_key = next(
                        (c["key"] for c in (step.get("columns") or [])
                         if c.get("key") not in ("rank", "name", "type", "year") and row.get(c.get("key")) is not None),
                        None,
                    )
                parts: list[str] = []
                if m_key:
                    col = cols.get(m_key, {"key": m_key, "label": m_key, "format": "text"})
                    primary = _format_measure_with_unit(m_key, row[m_key], col, language)
                    if primary:
                        if m_key == "share" and row.get("paper_count") is not None and row.get("denominator") is not None:
                            pc = format_value(row["paper_count"], "int")
                            dn = format_value(row["denominator"], "int")
                            primary = f"{primary} ({pc}/{dn} {'bài' if vi else 'papers'})"
                        parts.append(primary)
                if m_key not in ("paper_count", "share") and row.get("paper_count") is not None and "paper_count" in cols:
                    pc_text = _format_measure_with_unit("paper_count", row["paper_count"], cols["paper_count"], language)
                    if pc_text:
                        parts.append(pc_text)
                lines.append(f"- {name}: {', '.join(parts)} {ref}" if parts else f"- {name} {ref}")

        elif kind in ("trend", "growth"):
            single_row = len(step.get("rows") or []) == 1
            for row in rows:
                name = str(row.get("name") or row.get("id") or "")
                parts = []
                if row.get("total_papers") is not None and "total_papers" in cols:
                    tp = _format_measure_with_unit("total_papers", row["total_papers"], cols["total_papers"], language)
                    if tp:
                        parts.append(tp)
                if single_row and row.get("first_share") is not None and row.get("last_share") is not None:
                    fs = format_value(row["first_share"], "share")
                    ls = format_value(row["last_share"], "share")
                    if fs and ls:
                        parts.append(f"tỷ lệ {fs} → {ls}" if vi else f"share {fs} to {ls}")
                if row.get("share_change") is not None and "share_change" in cols:
                    sc = _format_measure_with_unit("share_change", row["share_change"], cols["share_change"], language)
                    if sc:
                        parts.append(sc)
                if row.get("count_change") is not None and "count_change" in cols:
                    cc = _format_measure_with_unit("count_change", row["count_change"], cols["count_change"], language, signed=True)
                    if cc:
                        parts.append(cc)
                if row.get("cagr_of_share") is not None and "cagr_of_share" in cols:
                    cg = _format_measure_with_unit("cagr_of_share", row["cagr_of_share"], cols["cagr_of_share"], language)
                    if cg:
                        parts.append(cg)
                if metric and metric not in ("total_papers", "share_change", "count_change", "cagr_of_share") and row.get(metric) is not None:
                    mv = _format_measure_with_unit(metric, row[metric], cols.get(metric, {"key": metric, "format": "number"}), language)
                    if mv:
                        parts.append(mv)
                if row.get("class"):
                    parts.append(str(row["class"]))
                lines.append(f"- {name}: {', '.join(parts)} {ref}" if parts else f"- {name} {ref}")

        elif kind == "paper_list":
            for row in rows:
                title = str(row.get("title") or row.get("name") or row.get("id") or "")
                meta: list[str] = []
                if row.get("year") is not None:
                    meta.append(str(row["year"]))
                if row.get("venue"):
                    v = str(row["venue"])
                    short_v = "AAAI" if "AAAI" in v else ("IJCAI" if "IJCAI" in v else v)
                    meta.append(short_v)
                if row.get("in_citations") is not None and "in_citations" in cols:
                    ic = _format_measure_with_unit("in_citations", row["in_citations"], cols["in_citations"], language)
                    if ic:
                        meta.append(ic)
                pid = str(row.get("id") or "")
                cite = f"[{pid}]" if _PAPER_ID_RE.fullmatch(pid) else ref
                desc = f" ({', '.join(meta)})" if meta else ""
                lines.append(f"- {title}{desc} {cite}")

        elif kind == "neighborhood":
            for row in rows:
                name = str(row.get("name") or row.get("id") or "")
                parts = []
                if row.get("support_count") is not None:
                    sc = _format_measure_with_unit(
                        "support_count", row["support_count"],
                        cols.get("support_count", {"key": "support_count", "format": "int"}), language,
                    )
                    if sc:
                        parts.append(sc)
                rel = str(row.get("relation") or "")
                if rel and rel not in ("COLLABORATED_WITH", "COAUTHORED"):
                    parts.append(rel.replace("_", " ").lower())
                lines.append(f"- {name}: {', '.join(parts)} {ref}" if parts else f"- {name} {ref}")

        elif kind == "path":
            for row in rows:
                src = str(row.get("source_name") or row.get("source") or "")
                tgt = str(row.get("target_name") or row.get("target") or "")
                rel = str(row.get("relation") or "").replace("_", " ").lower()
                supp = ""
                if row.get("support_count") is not None:
                    sc = _format_measure_with_unit(
                        "support_count", row["support_count"],
                        cols.get("support_count", {"key": "support_count", "format": "int"}), language,
                    )
                    if sc:
                        supp = f" ({sc})"
                lines.append(f"- {src} — {rel} → {tgt}{supp} {ref}")

        elif kind == "profile":
            for row in rows[:1]:
                name = str(row.get("name") or row.get("id") or "")
                parts = []
                if row.get("type"):
                    parts.append(str(row["type"]))
                if row.get("paper_count") is not None:
                    pc = _format_measure_with_unit(
                        "paper_count", row["paper_count"],
                        cols.get("paper_count", {"key": "paper_count", "format": "int"}), language,
                    )
                    if pc:
                        parts.append(pc)
                for extra_k in ("sector", "country", "community"):
                    if row.get(extra_k):
                        parts.append(str(row[extra_k]))
                lines.append(f"- {name}: {', '.join(parts)} {ref}" if parts else f"- {name} {ref}")

        elif kind == "community":
            for row in rows:
                name = str(row.get("name") or row.get("id") or "")
                parts = []
                if row.get("community_report"):
                    parts.append(str(row["community_report"]))
                for c in step.get("columns") or []:
                    ck = c.get("key")
                    if ck in ("name", "community_report", "rank", "type") or ck not in row or row[ck] is None:
                        continue
                    mv = _format_measure_with_unit(ck, row[ck], c, language)
                    if mv:
                        parts.append(mv)
                lines.append(f"- {name}: {', '.join(parts)} {ref}" if parts else f"- {name} {ref}")

        else:
            for row in rows:
                name = str(row.get("name") or row.get("id") or "")
                val = _step_metric_value(row, step)
                lines.append(f"- {name}: {val} {ref}" if val else f"- {name} {ref}")

    return lines

_ANSWER_SYSTEM = (
    "You write the answer to a question about AAAI and IJCAI main-track papers from 2021 to 2025, using ONLY the "
    "query results you are given.\n"
    "Format: start with ONE plain sentence that answers the question. Whenever a step has result_kind in "
    "('ranking', 'trend', 'growth', 'paper_list') with 3 or more rows (rows_shown >= 3), ALWAYS add '- Name: values' "
    "bullets for the first 5 rows (or all rows if fewer than 5), even for 'Who' or 'Which' questions. Otherwise write "
    "two to four short sentences. No headings, no bold, no closing summary.\n"
    "Rules:\n"
    "- Never state how many rows are shown or displayed, never count rows yourself, and never write 'the table has the "
    "rest' or 'N of M shown'.\n"
    "- In the results, an organization may be a university, company, institute or lab.\n"
    "- Copy the names of organizations, people, papers and methods exactly as the results spell them. Never "
    "translate a name, in any language.\n"
    "- Write in the same language as the question. Keep names of organizations, people, methods, tasks, datasets, "
    "topics and paper titles exactly as the results write them; do not translate them.\n"
    "- Copy numbers exactly as the results write them. Never calculate new ones (no sums, differences or ratios).\n"
    "- End each sentence that states a result with [step N], and put [step N] after the sentence introducing a list. "
    "Use the column meanings to say what each value measures in plain words.\n"
    "- When the question asks how many papers match and a step gives population_papers, state population_papers "
    "directly as the matching paper count.\n"
    "- Cite a paper as [paper:...] with its full 'cite' value, only in a sentence about that one paper.\n"
    "- Mention any assumptions and any note or caveat when it changes how to read a number (a restriction, a minimum, an incomplete set).\n"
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
    r"(\d[\d,]*)\s+(?:out\s+)?of\s+(\d[\d,]*)\b",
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
            if step.get("population_papers") is not None and step.get("result_kind") != "profile":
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

_PROSE_LIST_KINDS = frozenset({"ranking", "trend", "growth"})
_COUNT_Q_RE = re.compile(r"\b(?:how many|total number of|count of|bao nhiêu)\b", re.I)


def _prose_list_coverage_errors(
    answer: str,
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    question: str,
) -> list[str]:
    if _COUNT_Q_RE.search(question):
        return []
    norm_ans = f" {_norm(answer)} "
    for step in steps:
        if final_numbers and step.get("step") not in final_numbers:
            continue
        if step.get("result_kind") not in _PROSE_LIST_KINDS:
            continue
        rows = [r for r in (step.get("rows") or []) if isinstance(r, dict)]
        if len(rows) < 3:
            continue
        matched = {
            _norm(str(r["name"]))
            for r in rows
            if r.get("name") and f" {_norm(str(r['name']))} " in norm_ans
        }
        if len(matched) < min(3, len(rows)):
            return [f"list the top 5 rows (at least 3) as '- Name: value' for step {step['step']}"]
    return []


def _structured_row(row: dict[str, Any], idx: int, columns: list[dict[str, str]]) -> dict[str, Any]:
    out: dict[str, Any] = {"row": idx}
    for col in columns:
        key = col.get("key") or ""
        if not key or key not in row or key == "excerpt":
            continue
        raw = row[key]
        if key == "relation" and isinstance(raw, str):
            out[key] = raw.replace("_", " ").lower()
            continue
        if raw is None or isinstance(raw, dict):
            continue
        text = format_value(raw, col.get("format", "text"))
        if text not in (None, ""):
            out[key] = text
    if row.get("year") is not None and "year" not in out:
        out["year"] = str(row["year"])
    if row.get("type") == "Paper" and _PAPER_ID_RE.fullmatch(str(row.get("id"))):
        out["cite"] = row["id"]
    return out


def writer_trace_v2(
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    assumptions: list[str] | None = None,
) -> dict[str, Any]:
    """Compact trace for ``ask-answer-v2``: capped at 5 rows per step, with raw column keys."""
    selected = [
        s for s in _selected_steps(steps, final_numbers)
        if s.get("status", "ok") == "ok" and not s.get("empty") and s.get("rows")
    ]
    out: list[dict[str, Any]] = []
    for step in selected:
        cols = step.get("columns") or []
        rows = [
            _structured_row(r, idx, cols)
            for idx, r in enumerate((step.get("rows") or [])[:_MAX_ROWS_V2])
            if isinstance(r, dict)
        ]
        entry: dict[str, Any] = {
            "step": step["step"],
            "result": step.get("title") or step.get("tool"),
            "result_kind": step.get("result_kind") or "",
            "columns": [
                {
                    "key": c.get("key", ""),
                    "label": c.get("label", ""),
                    "meaning": c.get("meaning") or c.get("label") or c.get("key", ""),
                }
                for c in cols if c.get("key") != "excerpt"
            ],
            "rows": rows,
        }
        if step.get("population_papers") is not None and step.get("result_kind") not in ("profile", "series"):
            entry["population_papers"] = format_value(step["population_papers"], "int")
            entry["population_meaning"] = (
                f'distinct papers matching filters (cite as [{step["step"]}, null, "population_papers"])'
            )
        if step.get("note"):
            entry["note"] = step["note"]
        if step.get("caveats"):
            entry["caveats"] = step["caveats"]
        out.append(entry)
    payload: dict[str, Any] = {"steps": out}
    if assumptions:
        payload["assumptions"] = list(assumptions)
    return payload


def lead_v2_schema(trace: dict[str, Any]) -> dict[str, Any]:
    """Strict per-step ``anyOf`` JSON schema for lead-only ``ask-answer-v2`` responses."""
    branches: list[dict[str, Any]] = []
    for st in trace.get("steps") or []:
        sno = st["step"]
        rows = st.get("rows") or []
        row_fields = sorted({k for r in rows for k in r if k != "row"})
        if rows and row_fields:
            branches.append({
                "type": "array",
                "prefixItems": [
                    {"type": "integer", "enum": [sno]},
                    {"type": "integer", "minimum": 0, "maximum": len(rows) - 1},
                    {"type": "string", "enum": row_fields},
                ],
                "minItems": 3,
                "maxItems": 3,
            })
        if "population_papers" in st:
            branches.append({
                "type": "array",
                "prefixItems": [
                    {"type": "integer", "enum": [sno]},
                    {"type": "null"},
                    {"type": "string", "enum": ["population_papers"]},
                ],
                "minItems": 3,
                "maxItems": 3,
            })
    if not branches:
        branches = [{
            "type": "array",
            "prefixItems": [{"type": "integer", "enum": [1]}, {"type": "integer", "minimum": 0}, {"type": "string", "enum": ["name"]}],
            "minItems": 3,
            "maxItems": 3,
        }]
    ref_schema: dict[str, Any] = branches[0] if len(branches) == 1 else {"anyOf": branches}
    return {
        "type": "object",
        "required": ["lead", "refs", "notes"],
        "additionalProperties": False,
        "properties": {
            "lead": {"type": "string"},
            "refs": {"type": "object", "additionalProperties": ref_schema},
            "notes": {"type": "array", "maxItems": 2, "items": {"type": "string"}},
        },
    }


def _resolve_lead_ref(ref: Any, by_step: dict[int, dict[str, Any]]) -> tuple[int, str]:
    if not isinstance(ref, (list, tuple)) or len(ref) != 3:
        raise ValueError(f"invalid ref {ref!r}")
    step_num, row_idx, field = ref
    if type(step_num) is not int or step_num not in by_step:
        raise ValueError(f"ref step {step_num!r} is not an answer step")
    if not isinstance(field, str) or not field:
        raise ValueError(f"ref field {field!r} is invalid")
    step = by_step[step_num]
    if field == "population_papers" and (row_idx is None or row_idx == 0):
        if step.get("result_kind") == "profile" or step.get("population_papers") is None:
            raise ValueError(f"step {step_num} has no population_papers")
        return step_num, format_value(step["population_papers"], "int") or ""
    if row_idx is None:
        raise ValueError(f"step-level field {field!r} is not supported")
    rows = step.get("rows") or []
    if type(row_idx) is not int or not 0 <= row_idx < len(rows):
        raise ValueError(f"ref row {row_idx!r} out of range for step {step_num}")
    row = rows[row_idx]
    if field == "cite":
        pid = row.get("id")
        if row.get("type") == "Paper" and isinstance(pid, str) and _PAPER_ID_RE.fullmatch(pid):
            return step_num, pid
        raise ValueError(f"ref {ref!r}: row is not a paper")
    if field not in row:
        raise ValueError(f"ref {ref!r}: field not in row")
    if field == "id" and not (row.get("type") == "Paper" and _PAPER_ID_RE.fullmatch(str(row.get("id")))):
        raise ValueError(f"ref {ref!r}: internal ID cannot be printed as text")
    raw_val = row[field]
    if isinstance(raw_val, dict):
        raise ValueError(f"ref {ref!r}: mapping field cannot be embedded in a sentence")
    if field == "relation" and isinstance(raw_val, str):
        return step_num, raw_val.replace("_", " ").lower()
    cols = {c.get("key"): c for c in (step.get("columns") or []) if c.get("key")}
    fmt = (cols.get(field) or {}).get("format", "text")
    text = format_value(raw_val, fmt)
    if text in (None, "", "undefined"):
        raise ValueError(f"ref {ref!r}: empty or undefined value")
    return step_num, text


def _attach_step_tag(text: str, step_nums: list[int]) -> str:
    stripped = _STEP_REF_RE.sub("", text).strip()
    stripped = re.sub(r"[ \t]{2,}", " ", stripped)
    if not stripped or not step_nums:
        return stripped
    tag = f"[step {', '.join(str(n) for n in sorted(set(step_nums)))}]"
    if stripped[-1] in ".!?":
        return f"{stripped[:-1].rstrip()} {tag}{stripped[-1]}"
    return f"{stripped} {tag}"


def render_lead_v2(
    parsed: Any,
    steps: list[dict[str, Any]],
    final_numbers: set[int],
    asked: str,
    language: str = "en",
) -> tuple[str, list[str]]:
    """Fill placeholders in lead + notes, validate unreferenced text, and append code-rendered items."""
    if not isinstance(parsed, dict):
        return "", ["answer reply must be a JSON object"]
    lead_raw = str(parsed.get("lead") or "").strip()
    if not lead_raw:
        return "", ["lead sentence is empty"]
    refs = parsed.get("refs")
    if not isinstance(refs, dict):
        return "", ["refs must be an object"]
    raw_notes = parsed.get("notes")
    if raw_notes is None:
        raw_notes = []
    if not isinstance(raw_notes, list):
        return "", ["notes must be an array"]

    selected = [
        s for s in _selected_steps(steps, final_numbers)
        if s.get("status", "ok") == "ok" and not s.get("empty") and s.get("rows")
    ]
    by_step = {s["step"]: s for s in selected}
    errors: list[str] = []
    allowed_q_nums = numbers_in(asked)
    step_titles = [str(s.get("title")) for s in selected if s.get("title")]
    allowed_names_text = "\n".join([asked, _ALWAYS_KNOWN, *step_titles])

    def fill_template(template: str) -> tuple[str, list[int]]:
        used_steps: list[int] = []
        clean_tmpl = _STEP_REF_RE.sub("", template).strip()
        bare = _PLACEHOLDER_RE.sub(". ", clean_tmpl)
        if "{" in bare or "}" in bare:
            errors.append("malformed placeholder brace in lead")
        for n in unsupported_numbers(bare, allowed_q_nums):
            errors.append(f"literal number {n} in lead must come from a placeholder ref")
        for nm in unsupported_names(bare, allowed_names_text):
            errors.append(f"unreferenced name '{nm}' in lead must come from a placeholder ref")

        def replace(match: re.Match[str]) -> str:
            key = match.group(1)
            if key not in refs:
                errors.append(f"placeholder '{{{key}}}' missing from refs")
                return match.group(0)
            try:
                sno, val = _resolve_lead_ref(refs[key], by_step)
            except ValueError as exc:
                errors.append(str(exc))
                return match.group(0)
            used_steps.append(sno)
            return val

        filled = _PLACEHOLDER_RE.sub(replace, clean_tmpl)
        filled = re.sub(r"%+", "%", filled)
        return filled, used_steps

    filled_lead, lead_steps = fill_template(lead_raw)
    if selected and any(s.get("rows") for s in selected) and not lead_steps:
        errors.append("lead must resolve at least one ref from an answer step")

    filled_notes: list[str] = []
    for item in raw_notes[:2]:
        txt = str(item or "").strip()
        if not txt:
            continue
        fnote, nsteps = fill_template(txt)
        tagged = _attach_step_tag(fnote, nsteps or lead_steps[:1])
        filled_notes.append(tagged)

    trace_compat = writer_trace(steps, final_numbers)
    combined_prose = "\n".join([filled_lead, *filled_notes])
    errors.extend(check_table_size_claims(combined_prose, trace_compat))
    errors.extend(check_internal_ids(combined_prose, asked))

    if errors:
        return "", list(dict.fromkeys(errors))

    tagged_lead = _attach_step_tag(filled_lead, lead_steps)
    items = render_step_items(steps, final_numbers, language)
    footer = truncation_footer(steps, final_numbers, language)
    lines = [tagged_lead, *items, *filled_notes, *footer]
    return "\n".join(lines), []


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
    """Code-rendered items + placeholder lead for structured results; prose mode for text answers."""
    asked = f"{question}\n{standalone}" if standalone and standalone != question else question
    base_tokens = int(llm.tokens) if hasattr(llm, "tokens") and isinstance(llm.tokens, int) else 0
    fallback_tokens = 0

    if _is_text_turn(steps, final_numbers):
        trace = writer_trace(steps, final_numbers, assumptions=assumptions)
        paper_ids = {p for s in steps for p in s.get("paper_ids") or []}
        user = f"Question: {question}\n"
        if asked != question:
            user += f"It means: {standalone}\n"
        user += f"Results:\n{json.dumps(trace, ensure_ascii=False, separators=(',', ':'))}"
        errors: list[str] = []
        for attempt in (0, 1):
            retry = "" if attempt == 0 else (
                f"\n\nYour previous answer was rejected: {'; '.join(errors[:6])}. Write it again using only numbers and "
                "names exactly as the results write them, and do not state how many rows are shown."
            )
            try:
                result = llm.complete(
                    prompt_version=_TEXT_PROMPT_VERSION if attempt == 0 else f"{_TEXT_PROMPT_VERSION}-retry",
                    system=_ANSWER_SYSTEM, user=user + retry, max_tokens=700,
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
            errors = verify_answer(text, trace, asked, paper_ids) + check_results_used(text, steps, trace, asked)
            if not errors:
                footer = truncation_footer(steps, final_numbers, language)
                final_text = "\n".join([text, *footer]) if footer else text
                w_tok = _meter_call_tokens(llm, base_tokens)
                return {
                    "answer": final_text,
                    "source": "model",
                    "errors": [],
                    "attempts": attempt + 1,
                    "writer_tokens": fallback_tokens if w_tok is None else w_tok,
                    "prompt_version": _TEXT_PROMPT_VERSION,
                }
        w_tok = _meter_call_tokens(llm, base_tokens)
        return {
            "answer": render_results(steps, final_numbers, language),
            "source": "fallback",
            "errors": errors,
            "attempts": 2,
            "writer_tokens": fallback_tokens if w_tok is None else w_tok,
            "prompt_version": _TEXT_PROMPT_VERSION,
        }

    trace_v2 = writer_trace_v2(steps, final_numbers, assumptions=assumptions)
    schema = lead_v2_schema(trace_v2)
    user = f"Question: {question}\n"
    if asked != question:
        user += f"It means: {standalone}\n"
    user += f"Results:\n{json.dumps(trace_v2, ensure_ascii=False, separators=(',', ':'))}"
    errors = []
    for attempt in (0, 1):
        retry = "" if attempt == 0 else (
            f"\n\nPrevious JSON failed checks: {'; '.join(errors[:6])}. "
            "Rewrite 'lead' so EVERY result name and number uses {a}, {n}, etc. inside the lead text itself (every key in "
            "refs must appear as {key} in lead), with NO literal result names, numbers, or table sizes."
        )
        try:
            result = llm.complete(
                prompt_version=ANSWER_PROMPT_VERSION if attempt == 0 else f"{ANSWER_PROMPT_VERSION}-retry",
                system=_ANSWER_V2_SYSTEM,
                user=user + retry,
                schema=schema,
                schema_name="answer_lead",
                max_tokens=260,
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
        parsed = getattr(result, "parsed", None)
        if parsed is None:
            try:
                parsed = json.loads(result.content)
            except Exception as exc:
                errors = [f"invalid JSON: {exc}"]
                continue
        final_text, errors = render_lead_v2(parsed, steps, final_numbers, asked, language)
        if not errors:
            w_tok = _meter_call_tokens(llm, base_tokens)
            return {
                "answer": final_text,
                "source": "model",
                "errors": [],
                "attempts": attempt + 1,
                "writer_tokens": fallback_tokens if w_tok is None else w_tok,
                "prompt_version": ANSWER_PROMPT_VERSION,
            }
    w_tok = _meter_call_tokens(llm, base_tokens)
    return {
        "answer": render_results(steps, final_numbers, language),
        "source": "fallback",
        "errors": errors,
        "attempts": 2,
        "writer_tokens": fallback_tokens if w_tok is None else w_tok,
        "prompt_version": ANSWER_PROMPT_VERSION,
    }


def _step_metric_value(row: dict[str, Any], step: dict[str, Any]) -> str | None:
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
                raw_num = row[key]
                singular = isinstance(raw_num, (int, float)) and not isinstance(raw_num, bool) and abs(float(raw_num) - 1.0) < 1e-9
                if key in ("paper_count", "total_papers") and "papers" not in val:
                    return f"{val} {'paper' if singular else 'papers'}"
                if key in ("citations", "in_citations", "in_corpus_citations"):
                    return f"{val} {'citation' if singular else 'citations'}"
                if key == "support_count":
                    return f"{val} {'shared paper' if singular else 'shared papers'}"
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


def render_results(steps: list[dict[str, Any]], final_numbers: set[int], language: str) -> str:
    """Per-kind lead sentences + code-rendered items (W4.2/W4.4), or missing-rows message when empty."""
    selected = [
        step for step in steps
        if (not final_numbers or step["step"] in final_numbers)
        and step.get("status", "ok") == "ok" and not step.get("empty") and step.get("rows")
    ]
    if selected:
        sentences = [_sentence_for_step(step, language) for step in selected]
        items = render_step_items(steps, final_numbers, language)
        footer = truncation_footer(steps, final_numbers, language)
        return "\n".join([*sentences, *items, *footer])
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
