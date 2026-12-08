"""Deterministic scope vocabulary for explicitly stated English and Vietnamese conditions."""

from dataclasses import dataclass
import re
from typing import Any
import unicodedata

from scientific_network.rag.countries import COUNTRY_NAMES, country_code, country_mentions


def _pattern(expr: str) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)(?:" + expr + r")(?!\w)", re.IGNORECASE)


_UNSUPPORTED = {
    "author_position": _pattern(
        r"(?:first|last|lead|senior|corresponding)[ -]authors?(?:ship)?|"
        r"authors? (?:in (?:the )?)?(?:first|last) (?:position|on the byline)|byline position|"
        r"tác giả (?:đầu tiên|thứ nhất|cuối cùng|chính|liên hệ)|đứng (?:đầu|cuối) danh sách tác giả"
    ),
    "team_size": _pattern(
        r"(?:single|solo|one)[ -]author(?:ed)?|(?:number|count) of (?:co-?)?authors|author count|team size|"
        r"(?:most|fewest|exactly \w+|at (?:least|most) \w+|(?:one|two|three|four|five|\d+)) (?:co-)?authors|"
        r"số lượng (?:đồng )?tác giả|quy mô nhóm|(?:một|hai|ba|bốn|năm|\d+) tác giả|"
        r"(?:nhiều|ít) tác giả nhất|tác giả duy nhất"
    ),
    "citing_direction": _pattern(
        r"citing (?:papers|articles|organizations|authors|direction)|incoming citations|"
        r"cit(?:e[sd]?|ing) (?:this|that|these|those|their|its|which) (?:papers?|works?|articles?)|"
        r"(?:papers?|articles?|works?|authors?|researchers?|organizations?|institutions?) "
        r"(?:that |which )?cit(?:e|es|ed)\b|who cit(?:e|es|ed)\b|cited by|"
        r"các bài (?:báo )?(?:đã )?trích dẫn|ai trích dẫn|được trích dẫn (?:bởi|từ)|trích dẫn đến"
    ),
    "multi_country": _pattern(
        r"more than one countr(?:y|ies)|(?:two|multiple|several|different) countries|multi[- ]countr(?:y|ies)|"
        r"cross[- ]countr(?:y|ies)|international|"
        r"(?:nhiều hơn một|hơn một|hai|nhiều) quốc gia|đa quốc gia|xuyên quốc gia|quốc tế"
    ),
}

_SECTORS = {
    "academia": _pattern(r"universit(?:y|ies)|academic(?:s| institutions?)?|academia|đại học|học thuật"),
    "industry": _pattern(r"compan(?:y|ies)|corporations?|industry|industrial|công ty|doanh nghiệp|công nghiệp"),
    "government": _pattern(r"governments?|governmental|chính phủ|cơ quan nhà nước"),
    "nonprofit": _pattern(r"non[- ]?profits?|phi lợi nhuận"),
}

_COUNTRY_GROUP = _pattern(
    r"(?:which|what|rank|list|leading|top(?: \d+)?) (?:the )?countr(?:y|ies)|"
    r"(?:by|per|among|across) countr(?:y|ies)|country (?:ranking|breakdown|pairs)|"
    r"(?:những|các) quốc gia nào|quốc gia nào|(?:theo|mỗi|xếp hạng) quốc gia"
)
_ANNUAL = _pattern(r"per year|by year|year[ -]by[ -]year|each year|annual(?:ly)?|yearly|theo năm|mỗi năm|hằng năm")
_ORG_TARGET = _pattern(
    r"(?:which|what|rank|list|leading|top(?: \d+)?) (?:the )?(?:[\w-]+ )?"
    r"(?:organizations?|institutions?|universit(?:y|ies)|compan(?:y|ies))|"
    r"(?:organizations?|institutions?|universit(?:y|ies)|compan(?:y|ies)) (?:in|of|from)|"
    r"(?:tổ chức|trường đại học|công ty) (?:nào|ở|tại|của)"
)
_PARTNERS = _pattern(r"collaborat\w*|partner\w*|shared papers|co-?author\w*|hợp tác|cộng tác|đồng tác giả")
_VIETNAMESE = _pattern(r"nào|hãy|bao nhiêu|bài báo|tác giả|quốc gia|công ty|nhiều nhất")


@dataclass(frozen=True)
class Conditions:
    countries: tuple[str, ...]
    sectors: tuple[str, ...]
    grouping: str | None
    unsupported: tuple[str, ...]
    language: str

    @property
    def filters(self) -> dict[str, list[str]]:
        return {key: list(values) for key, values in (("country", self.countries), ("sector", self.sectors)) if values}


def detect_conditions(question: str, known_names: tuple[str, ...] = ()) -> Conditions:
    text = unicodedata.normalize("NFC", question).translate(str.maketrans("‐‑–’", "---'"))
    for name in known_names:
        text = _pattern(re.escape(name)).sub(lambda match: " " * len(match[0]), text)
    countries = tuple(dict.fromkeys(code for _, code in sorted(country_mentions(text))))
    sector_matches = sorted(
        (match.start(), sector) for sector, pattern in _SECTORS.items() if (match := pattern.search(text))
    )
    sectors = tuple(sector for _, sector in sector_matches)
    countries_requested = bool(_COUNTRY_GROUP.search(text) and not _ORG_TARGET.search(text))
    grouping = None
    if countries_requested and _PARTNERS.search(text):
        grouping = "country_pair"
    elif _ANNUAL.search(text) and (countries_requested or countries and not _ORG_TARGET.search(text)):
        grouping = "country_year"
    elif countries_requested:
        grouping = "country"
    return Conditions(
        countries, sectors, grouping,
        tuple(condition for condition, pattern in _UNSUPPORTED.items() if pattern.search(text)),
        "vi" if _VIETNAMESE.search(text) else "en",
    )


_LIMIT_LABELS = {
    "author_position": ("author position, such as first author", "vị trí tác giả, ví dụ tác giả đầu tiên"),
    "team_size": ("team size (number of authors)", "quy mô nhóm (số lượng tác giả)"),
    "citing_direction": ("citing direction to identify citing papers", "chiều trích dẫn để xác định bài báo trích dẫn"),
    "multi_country": ("whether a paper has affiliations in multiple countries", "một bài báo có liên kết ở nhiều quốc gia hay không"),
}


def limitation_text(conditions: Conditions) -> str:
    vi = conditions.language == "vi"
    labels = ", ".join(_LIMIT_LABELS[key][vi] for key in conditions.unsupported)
    return f"Ask không thể lọc theo {labels}." if vi else f"Ask can't restrict by {labels}."


_PAPER_TOOLS = {"aggregate", "papers", "series", "neighbors"}
_COUNTRY_GROUPINGS = {"country", "country_year", "country_pair"}


def apply_scope(
    conditions: Conditions, tool: str, args: dict[str, Any],
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Apply deterministic scope after reference expansion and before executing the query."""
    if tool not in _PAPER_TOOLS and tool != "trend":
        return tool, args, {}
    changes: dict[str, Any] = {}
    filters = dict(args.get("filters") or {})
    args = dict(args)
    grouping = conditions.grouping
    ids = args.get("entity_ids") or args.get("node_id") or []
    lookup_codes = [value[8:] for value in ids if value.startswith("country:")]
    for key in list(filters):
        values = filters[key]
        if key.endswith("_id") and all(value.startswith("country:") for value in values):
            lookup_codes.extend(value[8:] for value in filters.pop(key))
    if lookup_codes and not filters.get("country"):
        filters["country"] = changes["country"] = list(dict.fromkeys(lookup_codes))
    if lookup_codes and tool == "aggregate":
        args["entity_ids"] = [value for value in ids if not value.startswith("country:")]
    if tool == "trend" and grouping == "country_year" and country_code(args["subject_or_kind"]):
        period = args.get("period")
        if period and len(period) == 2:
            filters.setdefault("year_min", period[0])
            filters.setdefault("year_max", period[1])
        tool, args = "aggregate", {"by": grouping, "limit": args.get("limit", 10)}
        changes["by"] = grouping
    if tool == "series" and lookup_codes and len(lookup_codes) == len(ids) and args.get("measure") != "share":
        years = args.get("years")
        if years:
            filters.setdefault("year_min", years[0])
            filters.setdefault("year_max", years[1])
        tool, args = "aggregate", {"by": "country_year"}
        changes["by"] = "country_year"
    if tool == "neighbors" and grouping == "country_pair" and ids and len(lookup_codes) == len(ids):
        tool, args = "aggregate", {"by": grouping, "limit": args.get("limit", 10)}
        changes["by"] = grouping
    if tool == "aggregate" and grouping and args["by"] in {"organization", "organization_year", "year"}:
        group = "country_year" if args["by"] == "organization_year" and grouping == "country" else grouping
        if args["by"] != group:
            args["by"] = changes["by"] = group
    if tool in _PAPER_TOOLS:
        for key, value in conditions.filters.items():
            if not filters.get(key):
                filters[key] = changes[key] = value
        if filters or "filters" in args:
            args["filters"] = filters
    return tool, args, changes


def missing_scope(conditions: Conditions, steps: list[dict[str, Any]]) -> list[str]:
    missing = []
    for key, required in conditions.filters.items():
        values = [set(step["args"].get("filters", {}).get(key, ())) for step in steps]
        if not values or set().union(*values) != set(required) or not all(values):
            missing.append(key)
    if conditions.grouping and not any(
        step["tool"] == "aggregate" and step["args"].get("by") == conditions.grouping for step in steps
    ):
        missing.append("country grouping")
    return missing


def scope_sentence(steps: list[dict[str, Any]], language: str) -> str:
    by = {"country": "country", "country_year": "country and year", "country_pair": "country pair"}
    changes = [step["scope_rewrites"] for step in steps if step.get("scope_rewrites")]
    countries = list(dict.fromkeys(COUNTRY_NAMES[code] for change in changes for code in change.get("country", [])))
    sectors = list(dict.fromkeys(sector for change in changes for sector in change.get("sector", [])))
    groups = list(dict.fromkeys(by[change["by"]] for change in changes if change.get("by") in _COUNTRY_GROUPINGS))
    if language == "vi":
        parts = [
            *(["cơ quan ở " + ", ".join(countries)] if countries else []),
            *(["khu vực " + ", ".join(sectors)] if sectors else []),
            *(["nhóm theo " + ", ".join(groups)] if groups else []),
        ]
        return "Phạm vi áp dụng gồm " + ", ".join(parts) + "." if parts else ""
    parts = [
        *(["affiliations in " + ", ".join(countries)] if countries else []),
        *(["affiliation sector " + ", ".join(sectors)] if sectors else []),
        *(["grouping by " + ", ".join(groups)] if groups else []),
    ]
    return "The results use " + ", ".join(parts) + "." if parts else ""


_APPLIED = _pattern(
    r"(?:counted|filtered|restricted|limited|selected) (?:to|by|only)|"
    r"(?:\d[\d,.]* )?papers? (?:with|having)|(?:chỉ )?(?:đếm|lọc|giới hạn) theo"
)


def unapplied_claims(text: str) -> list[str]:
    """Reject claims that the returned population was narrowed by an unavailable condition."""
    claims = set()
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        if _APPLIED.search(sentence) and not re.search(r"\b(?:cannot|can't|no way to|không thể)\b", sentence, re.I):
            claims.update(detect_conditions(sentence).unsupported)
    return [f"Unapplied condition claimed: {condition}" for condition in sorted(claims)]
