"""Shared grounding helpers for Ask answer verification and writer metrics."""

from __future__ import annotations

import json
import re
from typing import Any
import unicodedata

PAPER_ID_RE = re.compile(r"paper:(?:aaai|ijcai):\d{4}:[A-Za-z0-9_.-]*[A-Za-z0-9_-]")
BRACKET_RE = re.compile(r"\[([^\[\]\n]+)\]")
STEP_REF_RE = re.compile(r"\[\s*(?:steps?|bước)\s+(\d+)(?:\s*(?:,|and|và|&|-|–)\s*(\d+))*\s*\]", re.I)
INTERNAL_ID_RE = re.compile(r"\b(?:method|task|dataset|organization|researcher|topic|venue):[\w.-]*\w")
LIST_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)$")
LIST_MARKER_RE = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+")
# Digits that are part of a name ("GPT-4", "3D", "N2") or an ordinal ("2nd") are not quantities.
NUMBER_RE = re.compile(r"(?<![^\W_])(?<![^\W\d_]-)\d+(?:[.,]\d+)*(?![^\W\d_])")
WORD_RE = re.compile(r"[^\W_][\w'’]*(?:[.\-][\w'’]+)*")
CONNECTORS = frozenset({"of", "the", "and", "for", "de", "di", "la", "&"})

FALSE_REST_RE = re.compile(
    r"\b(?:table\s+has\s+the\s+rest|table\s+containing\s+the\s+rest|"
    r"more\s+in\s+the\s+table|rest\s+(?:are|is)\s+in\s+the\s+table|table\s+has\s+no\s+more)\b",
    re.I,
)
DISPLAYED_SIZE_RE = re.compile(
    r"\b(?:only|just)\s+\d[\d,]*\s+(?:rows?|items?|results?|entries|papers?|organizations?|researchers?|methods?|tasks?|datasets?|topics?)\s+"
    r"(?:are|is|were)?\s*(?:shown|displayed|listed|returned|included)\b"
    r"|\b(?:shows?|showing|display(?:s|ed|ing)?|lists?|listed)\s+(?:only\s+|just\s+|first\s+|top\s+)?\d[\d,]*\s+"
    r"(?:rows?|items?|results?|entries)\b"
    r"|\b\d[\d,]*\s+(?:rows?|items?|results?|entries)\s+(?:are|is|were)\s+(?:shown|displayed|listed|returned)\b",
    re.I,
)
N_OF_M_CLAIM_RE = re.compile(
    r"\b(?:showing|shows?|show|displayed|display|listed|list|top|first|only)?\s*"
    r"(\d[\d,]*)\s+(?:out\s+)?of\s+(\d[\d,]*)\b",
    re.I,
)

#: How the collection and its venues are named; true of every answer.
ALWAYS_KNOWN = (
    "AAAI Conference on Artificial Intelligence; International Joint Conference on Artificial Intelligence; "
    "Research Trend Navigator"
)
CORPUS_YEARS = (2021, 2025)
COUNT_SERIES_METRICS = frozenset({"paper_count", "citations"})

RAW_FIELD_LABELS = (
    "Name",
    "Title",
    "Subject",
    "Papers",
    "Total papers",
    "All years",
    "Year",
    "Venue",
    "Rank",
    "Citations",
    "In-corpus citations",
    "Share",
    "Denominator",
    "Out of",
    "Share delta",
    "Share change",
    "Change in share",
    "Count change",
    "Delta",
    "Slope of share",
    "CAGR of share",
    "Lift",
    "RCA",
    "PPR score",
    "PageRank",
    "PageRank centrality",
    "Betweenness",
    "Eigenvector",
    "Degree",
    "Weighted degree",
    "Strength",
    "Support count",
    "Shared papers",
    "Co-occurrences",
    "Co-occurring",
    "Relation",
    "Source",
    "Target",
    "Center",
    "Start",
    "From",
    "To",
    "Hops",
    "Community",
    "Community report",
    "Sector",
    "Country",
    "Affiliations",
    "Subject papers",
    "Pre papers",
    "Post papers",
    "Pre share",
    "Post share",
    "First share",
    "Last share",
    "Trend",
    "Class",
    "Recent papers",
    "Claim",
    "Excerpt",
    "Excerpts",
    "Score",
    "Metric",
    "Entity",
    "Count",
    "Total",
    "Ratio",
    "Growth",
    "Author",
    "Authors",
)
_LABEL_ALT = "|".join(re.escape(x) for x in sorted(RAW_FIELD_LABELS, key=len, reverse=True))
RAW_LABEL_PREFIX_RE = re.compile(
    rf"(?m)(?:^|(?:[-*•]|\d+[.)])\s+|[,;.]\s+|:\s+)({_LABEL_ALT}):(?=\s|$)"
)
BARE_ITEM_LABEL_RE = re.compile(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+[^\n:]{1,60}:\s*$")

_DISTRIBUTIVE_RE = re.compile(r"\b(?:each|both|all)\b", re.I)
_POST_NUM_SPLIT_RE = re.compile(
    r"(?<=\d)(?:\s+(?:papers?|citations?|points?|times?|hops?|%|rows?|years?|members?))?\)?\s*"
    r"(?:,\s*(?:and\s+)?|;\s*|\s+and\s+|\s+followed\s+by\s+|\s+while\s+|\s+whereas\s+)",
    re.I,
)
_REL_SPLIT_RE = re.compile(
    r"(?<=[.!?])\s+|\s*;\s*|\s+(?:followed\s+by|while|whereas|compared\s+(?:to|with))\s+",
    re.I,
)


def norm(text: str) -> str:
    """Case-fold text, drop diacritics, and normalize punctuation to single spaces."""
    nfd = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    plain = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return re.sub(r"[^\w]+", " ", plain.lower()).strip()


def strip_possessive(text: str) -> str:
    return re.sub(r"(?:'s|’s)\b", "", text)


def format_typed_number_text(item: dict[str, Any], *, include_scope: bool = False) -> str:
    """Format a closed-set typed community number into plain English without raw field labels."""
    val = item.get("value")
    meaning = str(item.get("meaning") or "").strip()
    if isinstance(val, int) and not isinstance(val, bool):
        if meaning.startswith("growth ") and val > 0:
            num_txt = f"+{val:,}"
        else:
            num_txt = f"{val:,}"
    elif isinstance(val, float) and not val.is_integer():
        num_txt = f"{val:.4g}"
    else:
        num_txt = format_value(val, "number") or str(val)
    text = f"{num_txt} {meaning}".strip() if meaning else num_txt
    if include_scope and item.get("scope"):
        text = f"{text} ({item['scope']})"
    return text


def format_value(value: Any, fmt: str) -> str | None:
    """A cell as a person reads it. None is shown as undefined, never as zero."""
    if value is None:
        return "undefined"
    if isinstance(value, (list, tuple)):
        parts: list[str] = []
        for item in value[:4]:
            if isinstance(item, dict) and "value" in item and "meaning" in item:
                parts.append(format_typed_number_text(item))
            else:
                parts.append(str(item))
        return "; ".join(parts) or None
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
    if row.get("type") == "Paper" and PAPER_ID_RE.fullmatch(str(row.get("id"))):
        out["cite"] = row["id"]
    elif row.get("paper_ids") and "claim" in row:
        out["papers"] = list(row["paper_ids"])[:3]
    return out


def number_readings(token: str) -> set[float]:
    """Values a written number can represent: '1,234' / '1.234' read both ways, '4,9' as 4.9."""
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
    return set().union(*(number_readings(t) for t in NUMBER_RE.findall(text)), set())


def _decimals(token: str) -> int:
    found = re.search(r"[.,](\d+)$", token)
    return len(found.group(1)) if found else 0


def is_number_supported(token: str, allowed: set[float]) -> bool:
    decimals = _decimals(token)
    for value in number_readings(token):
        for known in allowed:
            if abs(value - known) < 1e-9:
                return True
            if not float(known).is_integer() and abs(round(known, decimals) - value) < 1e-9:
                return True
    return False


def unsupported_numbers(text: str, allowed: set[float]) -> list[str]:
    bare = LIST_MARKER_RE.sub("", BRACKET_RE.sub(" ", text))
    years = {float(y) for y in range(CORPUS_YEARS[0], CORPUS_YEARS[1] + 1)}
    return [t for t in dict.fromkeys(NUMBER_RE.findall(bare)) if not is_number_supported(t, allowed | years)]


def capitalized_names(text: str) -> list[tuple[str, bool]]:
    """(phrase, starts a sentence) for runs of two or more capitalized words, in any alphabet."""
    found: list[tuple[str, bool]] = []
    for line in BRACKET_RE.sub(". ", text).split("\n"):
        line = LIST_MARKER_RE.sub("", line)
        run: list[re.Match[str]] = []
        pending: list[re.Match[str]] = []

        def close() -> None:
            if len(run) > 1:
                before = line[: run[0].start()].rstrip(" \t\"'“”‘’(")
                found.append((line[run[0].start(): run[-1].end()], not before or before[-1] in ".!?:"))
            run.clear()
            pending.clear()

        previous_end = None
        for match in WORD_RE.finditer(line):
            adjacent = previous_end is not None and not line[previous_end:match.start()].strip(" \t")
            if not adjacent:
                close()
            previous_end = match.end()
            word = match.group()
            if next((c for c in word if c.isalpha()), "").isupper():
                run.append(match)
                pending.clear()
            elif run and word.lower() in CONNECTORS and len(pending) < 2:
                pending.append(match)
            else:
                close()
        close()
    return found


def unsupported_names(text: str, known: str) -> list[str]:
    """Return multi-word capitalized names in text absent from known evidence."""
    corpus = f" {norm(strip_possessive(known))} "

    def stated(name: str) -> bool:
        normed = norm(strip_possessive(name))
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
            if starts_sentence and idx == 0:
                rest = words[1:]
                while rest and rest[0].lower() in CONNECTORS:
                    rest = rest[1:]
                if sum(next((c for c in w if c.isalpha()), "").isupper() for w in rest) < 2:
                    continue
                candidates.append(" ".join(rest))
            if any(stated(c) for c in candidates):
                continue
            parts = re.split(r"\s+(?:and|&)\s+", candidates[-1])
            if len(parts) > 1:
                missing.extend(p for p in parts if multi_word(p) and not stated(p))
            else:
                missing.append(candidates[-1])
    return list(dict.fromkeys(missing))


def find_raw_field_labels(answer: str) -> list[str]:
    """Detect leaked trace field label prefixes ('Name:', 'Papers:', 'Rank:', ...) or bare empty label bullets."""
    found: list[str] = []
    for match in RAW_LABEL_PREFIX_RE.finditer(answer):
        found.append(f"{match.group(1)}:")
    for match in BARE_ITEM_LABEL_RE.finditer(answer):
        found.append(match.group(0).strip())
    return list(dict.fromkeys(found))


def is_series_step(step: dict[str, Any]) -> bool:
    if step.get("result_kind") == "series":
        return True
    args = step.get("args") or {}
    return step.get("tool") == "aggregate" and args.get("by") == "year"


def is_count_series_step(step: dict[str, Any]) -> bool:
    if not is_series_step(step):
        return False
    args = step.get("args") or {}
    cols = step.get("columns") or []
    metric = step.get("metric") or args.get("metric") or args.get("measure")
    if metric in COUNT_SERIES_METRICS:
        return True
    col_keys = {c.get("key") for c in cols if isinstance(c, dict)}
    return bool(col_keys & COUNT_SERIES_METRICS) and "share" not in col_keys


def period_bounds_for_step(step: dict[str, Any]) -> tuple[int, int]:
    """Return inclusive (year_min, year_max) for a step, defaulting to CORPUS_YEARS."""
    args = step.get("args") or {}
    flt = args.get("filters") if isinstance(args.get("filters"), dict) else {}
    y0, y1 = CORPUS_YEARS
    years_arg = args.get("years")
    if isinstance(years_arg, (list, tuple)):
        ints = [int(y) for y in years_arg if isinstance(y, int) and CORPUS_YEARS[0] <= y <= CORPUS_YEARS[1]]
        if ints:
            y0, y1 = min(ints), max(ints)
    for src in (flt, args):
        if isinstance(src.get("year_min"), int):
            y0 = max(CORPUS_YEARS[0], src["year_min"])
        if isinstance(src.get("year_max"), int):
            y1 = min(CORPUS_YEARS[1], src["year_max"])
    if y0 > y1:
        return CORPUS_YEARS
    return (y0, y1)


def absent_series_years(step: dict[str, Any]) -> list[int]:
    """For a count-series step, return years inside its requested period absent for at least one series."""
    if not is_count_series_step(step):
        return []
    rows = [r for r in (step.get("rows") or []) if isinstance(r, dict)]
    if not rows:
        return []
    y0, y1 = period_bounds_for_step(step)
    by_entity: dict[str, set[int]] = {}
    for row in rows:
        yr = row.get("year")
        if not isinstance(yr, int):
            continue
        ent = str(row.get("name") or "")
        # In aggregate(by="year"), row["name"] equals str(year), so group into a single series.
        if ent == str(yr):
            ent = ""
        by_entity.setdefault(ent, set()).add(yr)
    if not by_entity:
        return []
    missing: set[int] = set()
    for present in by_entity.values():
        for year in range(y0, y1 + 1):
            if year not in present:
                missing.add(year)
    return sorted(missing)


def step_row_blobs(step: dict[str, Any]) -> list[str]:
    cols = step.get("columns") or []
    blobs: list[str] = []
    for row in step.get("rows") or []:
        if not isinstance(row, dict):
            continue
        blobs.append(json.dumps(display_row(row, cols), ensure_ascii=False))
        raw = {k: v for k, v in row.items() if k not in ("paper_ids", "evidence_ids", "edge_id")}
        blobs.append(json.dumps(raw, ensure_ascii=False))
    return blobs


def step_totals_numbers(step: dict[str, Any]) -> set[float]:
    nums: set[float] = set()
    for key in ("row_count", "rows_shown", "total_count", "rows_total", "population_papers"):
        val = step.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            nums.add(float(val))
    return nums


def step_allowed_numbers(step: dict[str, Any]) -> set[float]:
    """All numeric values grounded by one step (rows, totals, caveats, plus 0 for absent count-series years)."""
    allowed = numbers_in("\n".join(step_row_blobs(step)))
    allowed |= step_totals_numbers(step)
    if step.get("caveats"):
        allowed |= numbers_in(json.dumps(step["caveats"], ensure_ascii=False))
    if absent_series_years(step):
        allowed.add(0.0)
    return allowed


def _clause_segments(text: str) -> list[str]:
    out: list[str] = []
    for para in text.split("\n"):
        item = LIST_LINE_RE.match(para)
        if item:
            out.append(item.group(1))
            continue
        for sent in _REL_SPLIT_RE.split(para):
            for clause in _POST_NUM_SPLIT_RE.split(sent):
                if clause.strip():
                    out.append(clause.strip())
    return out


def entity_numbers_for_steps(steps: list[dict[str, Any]]) -> dict[str, set[float]]:
    """Map normalized entity names from steps to numbers appearing on their own rows (excluding rank)."""
    entity_nums: dict[str, set[float]] = {}
    for step in steps:
        cols = [c for c in (step.get("columns") or []) if c.get("key") != "rank"]
        has_zero_series = bool(absent_series_years(step))
        for row in step.get("rows") or []:
            if not isinstance(row, dict):
                continue
            rblob = json.dumps(display_row(row, cols), ensure_ascii=False)
            rawblob = json.dumps(
                {k: v for k, v in row.items() if k not in ("paper_ids", "evidence_ids", "edge_id", "rank")},
                ensure_ascii=False,
            )
            rnums = numbers_in(rblob) | numbers_in(rawblob)
            if has_zero_series:
                rnums.add(0.0)
            for key in ("name", "source_name", "target_name"):
                val = row.get(key)
                if isinstance(val, str) and len(val.strip()) > 2 and not val.strip().isdigit():
                    entity_nums.setdefault(norm(val), set()).update(rnums)
                    short = norm(re.sub(r"\s*\([^)]*\)", "", val))
                    if len(short) > 2:
                        entity_nums.setdefault(short, set()).update(rnums)
    return entity_nums


def check_sentence_entity_numbers(
    answer: str,
    entity_nums: dict[str, set[float]],
    shared_nums: set[float],
) -> list[dict[str, Any]]:
    """Verify single-entity clauses and multi-entity distributive clauses only cite each named entity's own numbers."""
    mismatches: list[dict[str, Any]] = []
    if not entity_nums:
        return mismatches
    for seg in _clause_segments(answer):
        norm_s = f" {norm(seg)} "
        named = [n for n in entity_nums if f" {n} " in norm_s]
        named = [n for n in named if not any(n != other and n in other for other in named)]
        cleaned_seg = re.sub(r"\b(?:rank(?:ed|ing)?|top|step)\s+\d+\b", "", seg, flags=re.I)
        if len(named) == 1:
            bad = unsupported_numbers(cleaned_seg, entity_nums[named[0]] | shared_nums)
            if bad:
                mismatches.append({"entity": named[0], "numbers": bad})
        elif len(named) >= 2 and _DISTRIBUTIVE_RE.search(seg):
            common_owned = set.intersection(*(entity_nums[n] for n in named))
            bad = unsupported_numbers(cleaned_seg, common_owned | shared_nums)
            if bad:
                mismatches.append({"entities": named, "numbers": bad, "distributive": True})
    return mismatches


COMMUNITY_ID_RE = re.compile(r"\b(?:research:)?L[01]:\d+\b", re.I)
_COMMUNITY_LEVEL_RE = re.compile(r"\bLevel[- ]?[01]\b", re.I)
_ORDINAL_RE = re.compile(r"\b\d+(?:st|nd|rd|th)\b", re.I)
_YEAR_RE = re.compile(r"\b(?:19|20)[0-9]{2}\b(?![.,]\d|\s+(?:papers?|entities|citations?)\b)", re.I)
_COMPARE_CLAUSE_RE = re.compile(
    r";|\b(?:while|whereas|compared (?:to|with)|followed by)\b"
    r"|(?<= papers),|(?<= entities),|[.!?](?=\s|$)", re.I
)
_TITLE_FILLER = {"the", "of", "with", "and", "in", "research", "community", "communities"}


def _community_title(row: dict[str, Any]) -> str:
    title = str(row.get("title") or "")
    title = re.sub(r"^(?:Research )?Community\s+(?:research:)?L[01]:\d+\s*[-:]\s*", "", title, flags=re.I)
    return norm(_YEAR_RE.sub(" ", COMMUNITY_ID_RE.sub(" ", title)))


def _finding_rows(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row for step in steps if step.get("result_kind") == "findings"
        for row in step.get("rows") or [] if isinstance(row, dict) and row.get("community_id")
    ]


def mask_community_context(text: str) -> str:
    """Community IDs and hierarchy levels are labels, independent of the counts a writer claims."""
    return _ORDINAL_RE.sub(" ", _COMMUNITY_LEVEL_RE.sub(" ", COMMUNITY_ID_RE.sub(" ", text)))


def is_finding_title(name: str, steps: list[dict[str, Any]]) -> bool:
    """Allow a shortened community name in prose only when it resolves to a selected title."""
    short = norm(re.sub(r"\b(?:L[01]|community)\b", " ", mask_community_context(name), flags=re.I))
    return len(short.split()) >= 2 and sum(
        f" {short} " in f" {_community_title(row)} " for row in _finding_rows(steps)
    ) == 1


def _community_mentions(
    text: str, rows: list[dict[str, Any]], titles: list[str], spans: dict[str, set[int]],
) -> set[int]:
    ids = {m.group().casefold().removeprefix("research:") for m in COMMUNITY_ID_RE.finditer(text)}
    explicit = {i for i, r in enumerate(rows) if str(r["community_id"]).casefold().removeprefix("research:") in ids}
    phrase = f" {norm(mask_community_context(text))} "
    if ids:
        return explicit
    named = {i for i, title in enumerate(titles) if title and f" {title} " in phrase}
    if named:
        return named
    return {
        next(iter(owners)) for span, owners in spans.items()
        if len(owners) == 1 and f" {span} " in phrase
    }


def check_community_number_attribution(answer: str, steps: list[dict[str, Any]]) -> list[str]:
    """Bind typed community numbers to a named community in the same sentence."""
    rows = _finding_rows(steps)
    if not rows:
        return []
    titles = [_community_title(row) for row in rows]
    spans: dict[str, set[int]] = {}
    owners: dict[float, set[int]] = {}
    sub_entities = set()
    for i, (row, title) in enumerate(zip(rows, titles, strict=True)):
        words = title.split()
        for start, word in enumerate(words):
            for end in range(start + 2, len(words) + 1):
                part = words[start:end]
                if word not in _TITLE_FILLER and sum(t not in _TITLE_FILLER for t in part) >= 2:
                    spans.setdefault(" ".join(part), set()).add(i)
        for item in row.get("numbers") or []:
            if isinstance(item, dict) and type(item.get("value")) in (int, float):
                owners.setdefault(float(item["value"]), set()).add(i)
        sub_entities.update(norm(str(e)) for e in row.get("sub_entities") or [] if e)

    errors = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n", answer):
        if LIST_LINE_RE.match(sentence):
            continue
        sentence_named = _community_mentions(sentence, rows, titles, spans)
        for clause in _COMPARE_CLAUSE_RE.split(sentence):
            cleaned = _YEAR_RE.sub(" ", mask_community_context(STEP_REF_RE.sub(" ", clause)))
            explicit_ids = COMMUNITY_ID_RE.search(clause)
            named = _community_mentions(clause, rows, titles, spans) or (
                sentence_named if len(sentence_named) == 1 else set()
            )
            # Test the number as written, including its sign and decimal separators.
            for match in re.finditer(r"-?" + NUMBER_RE.pattern, cleaned):
                values = number_readings(match.group()) & owners.keys()
                if not values:
                    continue
                prefix = f" {norm(cleaned[:match.start()])} "
                suffix = f"{norm(cleaned[match.end():])} "
                # Discussing a task beside its community's total is fine. Assigning the
                # total directly to that task is only valid when it names the community.
                sub = next((
                    entity for entity in sorted(sub_entities, key=len, reverse=True)
                    if not any(
                        titles[i] == entity or (explicit_ids and f" {entity} " in f" {titles[i]} ")
                        for i in named
                    )
                    and (
                        (
                            re.search(rf" {re.escape(entity)} (?:\w+ ){{0,2}}"
                                      r"(?:with|has|had|contains?|at|totaling|for|from) $", prefix)
                            and not re.search(rf" {re.escape(entity)} (?:research )?communit", prefix)
                        )
                        or re.match(rf"papers? (?:on|using|about|for) {re.escape(entity)} ", suffix)
                    )
                ), None)
                value = f"{min(values):g}"
                if sub:
                    errors.append(f"community number {value} cannot be attributed to sub-entity '{sub}'")
                elif not any(named & owners[v] for v in values):
                    if named:
                        errors.append(f"community number {value} does not belong to the named community")
                    else:
                        errors.append(f"name the owning community title or ID when stating community number {value}")
    return list(dict.fromkeys(errors))
