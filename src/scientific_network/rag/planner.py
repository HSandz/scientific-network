"""Question parser, entity linker, mode router, and 1-4 step closed-tool planner (spec §6.3).

The SLM never writes Cypher; it produces a JSON-schema plan over the closed 9-tool set.
Same-name researchers always halt for user disambiguation instead of auto-merging.
"""

from __future__ import annotations

import json
import re
from typing import Any

from scientific_network.rag.executor import _coerce_tool_args, referenced_steps
from scientific_network.rag.llm import LLMClient, LLMError
from scientific_network.rag.tools import (
    _AGGREGATE_METRICS,
    _RANK_MEASURES,
    ALLOWED_LABELS,
    CORPUS_YEARS,
    GROUPINGS,
    GROWTH_OPTION_KEYS,
    PAPER_FILTER_KEYS,
    SUBJECT_FILTER_KEYS,
    TREND_SORTS,
    RAGToolset,
    UnsupportedRequest,
    _stem_variants,
    split_venue_year,
)

# Words that describe what is wanted ("top researchers", "the organizations with the most
# papers") and never name an entity on their own. English and Vietnamese.
_GENERIC_WORDS = frozenset("""
a an the of in on for with by to and or most more top leading best highest largest biggest major main
first second third fourth fifth last next other same those these that this them their its it one ones
prolific productive active influential cited popular common prominent key notable
researcher researchers author authors scientist scientists people person scholar scholars expert experts
organization organizations organisation organisations institution institutions institute institutes
university universities college colleges company companies lab labs laboratory laboratories group groups
affiliation affiliations paper papers publication publications article articles work works study studies
citation citations method methods technique techniques algorithm algorithms approach approaches
task tasks problem problems dataset datasets benchmark benchmarks topic topics area areas field fields
community communities cluster clusters venue venues conference conferences corpus graph network
research trend trends number count counts result results ranking list collaborator collaborators partner partners
tổ chức trường đại học viện công ty phòng thí nghiệm nhà nghiên cứu tác giả bài báo công trình
ấn phẩm trích dẫn phương pháp bài toán tập dữ liệu chủ đề cộng đồng hội nghị hàng đầu nhiều nhất các những đó đầu tiên thứ
""".split())


def is_generic_mention(text: str) -> bool:
    """Whether ``text`` only describes a kind of thing and names none."""
    words = [w for w in re.split(r"[^\w]+", str(text).lower()) if w]
    return bool(words) and all(w in _GENERIC_WORDS or w.isdigit() for w in words)


_VIETNAMESE_LETTERS = re.compile(r"[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
_VIETNAMESE_WORDS = frozenset(
    "tổ chức nào có nhiều nhất bài báo các những của là trong năm bao nhiêu nghiên cứu hợp tác với "
    "xếp hạng theo số lượng công bố phương pháp tác giả họ thứ còn thì sao chỉ".split()
)


def detect_language(text: str) -> str:
    """"vi" for a Vietnamese question, else "en". Vietnamese names alone do not count."""
    words = [w for w in re.split(r"[^\w]+", str(text).lower()) if w]
    hits = sum(1 for w in words if w in _VIETNAMESE_WORDS)
    marked = sum(1 for w in words if _VIETNAMESE_LETTERS.search(w))
    return "vi" if hits >= 3 or (hits >= 2 and marked >= 2) else "en"


_TOP_N_RE = re.compile(r"\b(?:top|first)\s+(\d{1,3})\b|\b(\d{1,3})\s+(?:top|most|leading|best|largest|tổ chức|nhà nghiên cứu|tác giả|bài báo)\b", re.I)
_NUMBER_WORDS = {"three": 3, "five": 5, "ten": 10, "twenty": 20}
_TOP_WORD_RE = re.compile(r"\btop\s+(three|five|ten|twenty)\b|\b(three|five|ten|twenty)\s+(?:top|most|leading|organi[sz]ations|researchers|methods|papers)\b", re.I)


def requested_size(question: str) -> int | None:
    """How many entries the question asks for, when it says."""
    found = _TOP_N_RE.search(question)
    if found:
        return int(found.group(1) or found.group(2))
    word = _TOP_WORD_RE.search(question)
    return _NUMBER_WORDS[(word.group(1) or word.group(2)).lower()] if word else None


PARSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["entities", "intent"],
    "properties": {
        "entities": {
            "type": "array",
            "maxItems": 6,
            "items": {
                "type": "object",
                "required": ["text", "entity_type"],
                "properties": {
                    "text": {"type": "string"},
                    "entity_type": {
                        "type": "string",
                        "enum": ["Method", "Task", "Dataset", "Organization", "Topic", "Researcher", "Venue"],
                    },
                },
            },
        },
        "year_min": {"type": ["integer", "null"]},
        "year_max": {"type": ["integer", "null"]},
        "after_year": {"type": ["integer", "null"]},
        "venue": {"type": ["string", "null"]},
        "intent": {
            "type": "string",
            "enum": ["lookup", "count", "ranking", "path", "trend", "comparison", "global_summary", "local_summary"],
        },
    },
}

PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["steps"],
    "properties": {
        "steps": {
            "type": "array",
            "minItems": 1,
            "maxItems": 4,
            "items": {
                "type": "object",
                "required": ["tool", "args"],
                "properties": {
                    "tool": {"type": "string", "enum": list(RAGToolset.TOOL_NAMES)},
                    "args": {"type": "object"},
                    "purpose": {"type": "string"},
                },
            },
        },
    },
}

_PARSE_SYS = (
    "Extract research entities, year bounds, venue, and intent from the question about AAAI/IJCAI 2021-2025 papers.\n"
    "Entity types: Method, Task, Dataset, Organization, Topic, Researcher, Venue (NEVER extract years like 2022 or 2024 as Venue).\n"
    "Examples:\n"
    "Q: 'How many papers in the corpus use Q-learning?'\n"
    "-> entities=[{'text':'Q-learning','entity_type':'Method'}], intent='count'\n"
    "Q: 'Which five organizations published the most papers addressing summarization in 2024?'\n"
    "-> entities=[{'text':'summarization','entity_type':'Task'}], year_min=2024, year_max=2024, intent='ranking'\n"
    "Q: 'Which tasks co-occur most with diffusion models, and what datasets are used with diffusion models?'\n"
    "-> entities=[{'text':'diffusion models','entity_type':'Method'}], intent='lookup'\n"
    "Return strict JSON."
)

_PLAN_SYS = (
    "Create a 1-4 step JSON plan using ONLY these tools. The corpus is AAAI and IJCAI main-track papers, 2021-2025.\n"
    "1. find(entity_type, text): look up one NAMED entity. entity_type in {Method,Task,Dataset,Organization,Topic,Researcher,Venue,null}. "
    "text must be a proper name; descriptions such as 'top organization' or 'researchers' are not names.\n"
    "2. neighbors(node_id, predicates, filters, limit): node_id is one ID or $stepK.ids. predicates e.g. ['COLLABORATED_WITH'] (organizations), "
    "['COAUTHORED_WITH'] (researchers), ['APPLIED_TO'], ['EVALUATED_ON'], ['AFFILIATED_WITH']. filters {target_labels, min_support, year_min, year_max, venue, method_id, task_id, dataset_id, topic_id}; "
    "paper filters on a collaboration keep only partners with shared papers that match.\n"
    "3. path(source_id, target_id, max_len, predicates): how two entities are connected.\n"
    "4. papers(filters, limit, sort): lists papers and counts ALL matches (total_count); its ids hold every match. sort 'citations' or 'recent'.\n"
    "5. aggregate(entity_ids, by, metric, filters, limit): counts and ranks over every matching paper. "
    "by in {year,venue,organization,researcher,topic,method,task,dataset,organization_year}. metric: paper_count (publications), "
    "citations (citations received inside the corpus), share, share_growth (change in share before/after a year), count_growth. "
    "entity_ids of the same kind as `by` are the entities to report or compare; entity_ids of other kinds restrict the papers. Use [] for the whole corpus. "
    "limit = how many top entries are wanted (1 for 'which ... has the most').\n"
    "paper filters (papers, aggregate): {method_id, task_id, dataset_id, topic_id, organization_id, researcher_id, venue, year_min, year_max, query_text}; "
    "for share_growth also {after_year, only_increased}. No other filter exists.\n"
    "6. rank(network, scope, measure, limit): network centrality or specialization. network N1 researcher co-authorship, N2 organization collaboration, N3 paper citations. "
    "measure: pagerank, betweenness, eigenvector, degree (number of collaborators), strength, lift, rca. scope (a subject ID) is only for lift, rca or specialization. "
    "NEVER use rank for publication or citation counts; use aggregate.\n"
    "7. community(node_or_community_id, network)\n"
    "8. community_report(cid)\n"
    "9. trend(subject_or_kind, period, trend_class, sort_by, limit): subject_or_kind 'Topic'|'Method'|'Task'|'Dataset' or one subject ID. "
    "trend_class rising|declining|emerging. sort_by slope_of_share (fastest growth in share), share_change, count_change (absolute growth), cagr_of_share_2021_2025, total_papers. Covers both venues together.\n\n"
    "Rules:\n"
    "- Use the IDs in `linked_entities` for every named entity, and use every linked entity that the question constrains. Never invent an ID.\n"
    "- Keep every year, venue and subject restriction of the question in the filters.\n"
    "- Use exactly the metric asked for. Publications, papers or productivity = paper_count. Citations = citations.\n"
    "- A later step uses an earlier result as '$stepK.ids' (all of it), '$stepK.first_id', or '$stepK.ids[1]' for the second entry (positions start at 0). Never its own step.\n"
    "Examples:\n"
    "'organization with the most publications' -> [aggregate(entity_ids=[], by='organization', metric='paper_count', limit=1)]\n"
    "'top 10 researchers by papers' -> [aggregate(entity_ids=[], by='researcher', limit=10)]\n"
    "'how many AAAI papers in 2023' -> [papers(filters={venue:'AAAI', year_min:2023, year_max:2023}, limit=10)]\n"
    "'which papers did the top organization publish' -> [aggregate(entity_ids=[], by='organization', limit=1), papers(filters={organization_id:'$step1.ids'}, limit=20)]\n"
    "'top organizations publishing GNN papers in 2024' -> [aggregate(entity_ids=[], by='organization', filters={method_id:M, year_min:2024, year_max:2024}, limit=10)]\n"
    "'compare organizations A and B' -> [aggregate(entity_ids=[A,B], by='organization')]; over time use by='organization_year'; their methods or topics: one aggregate(entity_ids=[A], by='method') step each\n"
    "'who collaborates most with X' -> [neighbors(X, ['COLLABORATED_WITH'], {target_labels:['Organization']}, limit=10)]\n"
    "'which collaborators of X work on Y' (partners' own papers on Y) -> [neighbors(X, ['COLLABORATED_WITH'], {target_labels:['Organization']}), aggregate(entity_ids='$step1.ids', by='organization', filters={Y}, limit=10)]\n"
    "'which collaborators of X increased their share of Y after YEAR' -> [neighbors(X, ['COLLABORATED_WITH']), aggregate(entity_ids='$step1.ids', by='organization', metric='share_growth', filters={Y, after_year:YEAR, only_increased:true}, limit=15)]\n"
    "'which methods grew fastest' -> [trend(subject_or_kind='Method', trend_class='rising', sort_by='slope_of_share', limit=10)]\n"
    "'which organizations specialize in Y' -> [rank(network='N2', scope=Y, measure='lift', limit=10)]\n"
    "'which methods does X specialize in' or 'X's main methods' -> [aggregate(entity_ids=[X], by='method', limit=10)]\n"
    "'which tasks co-occur with M, and which datasets' -> [neighbors(M, null, {target_labels:['Task'], include_cooccurrence:true}), neighbors(M, null, {target_labels:['Dataset'], include_cooccurrence:true})]\n"
    "'which tasks is M applied to' -> [neighbors(M, ['APPLIED_TO'])]\n"
    "'how are A and B connected' -> [path(A, B, max_len=4)]\n"
    "The question may be in any language; plan it the same way."
)

# Any plausible year, so that a question about a year outside the corpus is not read as unrestricted.
_YEAR_RE = re.compile(r"(?<![\w:.-])((?:19|20)\d{2})(?![\w-])")
_AFTER_YEAR_RE = re.compile(r"\b(?:after|since|sau năm|từ sau năm)\s+((?:19|20)\d{2})\b", re.I)
_BEFORE_YEAR_RE = re.compile(r"\b(?:before|prior to|trước năm)\s+((?:19|20)\d{2})\b", re.I)


def read_constraints(question: str) -> dict[str, Any]:
    """Years and venue stated in the question, read without the model.

    The model's reading is checked against this: a year or venue the question does not state is
    never added, and one it does state is never lost.
    """
    q_low = question.lower()
    found: dict[str, Any] = {"year_min": None, "year_max": None, "after_year": None, "venue": None}
    years = [int(y) for y in _YEAR_RE.findall(question)]
    after = _AFTER_YEAR_RE.search(question)
    before = _BEFORE_YEAR_RE.search(question)
    if after:
        year = int(after.group(1))
        found["after_year"] = year
        # "since 2023" includes 2023; "after 2023" does not.
        since = after.group(0).lower().startswith("since")
        found["year_min"] = year if since else year + 1
        if since:
            found["after_year"] = year - 1
    elif before:
        found["year_max"] = int(before.group(1)) - 1
    elif years:
        found["year_min"], found["year_max"] = min(years), max(years)
    # "since 2023" and nothing else about years: the other end is open, whatever a plan assumes.
    if bool(after) != bool(before) and len(set(years)) == 1 and not re.search(
        r"\bbefore\b" if after else r"\b(?:after|since)\b", q_low
    ):
        found["open_bound"] = "from" if after else "to"
    has_aaai = bool(re.search(r"\baaai\b", q_low))
    has_ijcai = bool(re.search(r"\bijcai\b", q_low))
    if has_aaai != has_ijcai:
        found["venue"] = "AAAI" if has_aaai else "IJCAI"
    return found


def parse_question(question: str, llm: LLMClient | None = None) -> dict[str, Any]:
    """Extract entities, time constraints, venue, and intent via SLM + deterministic regex checks."""
    parsed: dict[str, Any] = {"entities": [], "year_min": None, "year_max": None, "after_year": None, "venue": None, "intent": "lookup"}
    if llm is not None:
        try:
            res = llm.complete(
                prompt_version="rag-parse-v2",
                system=_PARSE_SYS,
                user=f"Question: {question}",
                schema=PARSE_SCHEMA,
                schema_name="question_parse",
                max_tokens=300,
            )
            if isinstance(res.parsed, dict):
                parsed.update(res.parsed)
        except LLMError:
            pass
    parsed["entities"] = [
        e for e in (parsed.get("entities") or [])
        if not re.fullmatch(r"(?:19|20)\d{2}", str(e.get("text") or "").strip())
        and not is_generic_mention(str(e.get("text") or ""))
    ]
    parsed.update(read_constraints(question))
    parsed["top_n"] = requested_size(question)
    parsed["language"] = detect_language(question)
    return parsed


SUBJECT_LABELS: frozenset[str] = frozenset({"Method", "Task", "Topic", "Dataset"})

_KIND_CUES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Dataset", ("dataset", "datasets", "benchmark", "benchmarks", "corpus")),
    ("Method", ("method", "methods", "algorithm", "algorithms", "architecture", "technique", "techniques")),
    ("Task", ("task", "tasks", "problem", "problems")),
    ("Topic", ("topic", "topics", "research area", "research field")),
)


def _infer_implied_subject_kind(question: str, mention: str) -> str | None:
    """Infer whether the question implies Method, Task, Topic, or Dataset for ``mention``."""
    if not question or not mention:
        return None
    q_low = " ".join(re.sub(r"[-_]+", " ", question.lower()).split())
    m_low = " ".join(re.sub(r"[-_]+", " ", mention.lower()).split())
    m_esc = re.escape(m_low)
    for kind, words in _KIND_CUES:
        w_alt = "|".join(re.escape(w) for w in words)
        if re.search(rf"\b(?:{w_alt})\s+(?:of|for|called|named|on)?\s*{m_esc}\b", q_low):
            return kind
        if re.search(rf"\b{m_esc}\s+(?:{w_alt})\b", q_low):
            return kind
    # Strip interrogative targets ("which methods...", "what tasks...") before checking standalone cues
    q_stripped = re.sub(
        r"\b(?:which|what)\s+(?:top\s+\d+\s+)?(?:methods?|tasks?|topics?|datasets?|benchmarks?)\b",
        " ",
        q_low,
    )
    hits = [
        kind
        for kind, words in _KIND_CUES
        if any(re.search(rf"\b{re.escape(w)}\b", q_stripped) for w in words)
    ]
    return hits[0] if len(hits) == 1 else None


def _candidate_paper_count(row: dict[str, Any], toolset: RAGToolset) -> int:
    pc = int(row.get("paper_count") or 0)
    if pc > 0:
        return pc
    return toolset.subject_paper_count(str(row["id"]))


def _is_exact_subject_match(row: dict[str, Any], mention: str, variants: set[str]) -> bool:
    m_low = " ".join(re.sub(r"[-_]+", " ", mention.strip().lower()).split())
    nm_l = " ".join(re.sub(r"[-_]+", " ", str(row.get("name") or "").strip().lower()).split())
    key_l = " ".join(re.sub(r"[-_]+", " ", str(row.get("key") or "").strip().lower()).split())
    surfs = {" ".join(re.sub(r"[-_]+", " ", str(s).strip().lower()).split()) for s in (row.get("surfaces") or [])}
    return nm_l == m_low or nm_l in variants or key_l in variants or bool(surfs & variants)


def link_entities(
    parsed: dict[str, Any],
    toolset: RAGToolset,
    *,
    resolved_overrides: dict[str, str] | None = None,
    question: str = "",
    known_entities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Link parsed entities to graph IDs via toolset.find; handle multi-kind subjects & ambiguous Researchers."""
    overrides = resolved_overrides or {}
    # Names the conversation already tied to one graph ID keep that ID. A name two of them share
    # is left to the normal search.
    by_name: dict[str, list[str]] = {}
    for known in known_entities or []:
        by_name.setdefault(" ".join(str(known.get("name", "")).lower().split()), []).append(str(known.get("id", "")))
    from_conversation = {name: ids[0] for name, ids in by_name.items() if name and len(set(ids)) == 1}
    linked: list[dict[str, Any]] = []
    disambiguation: list[dict[str, Any]] = []

    for ent in parsed.get("entities", []):
        text = str(ent.get("text") or "").strip()
        etype = ent.get("entity_type")
        if not text:
            continue
        if etype == "Venue":
            vid = f"venue:{text.lower()}"
            linked.append({"text": text, "entity_type": "Venue", "id": vid, "name": text.upper()})
            continue
        if etype not in ALLOWED_LABELS:
            etype = None

        remembered = from_conversation.get(" ".join(text.lower().split()))
        if text in overrides or remembered:
            chosen_id = overrides.get(text) or remembered
            nodes = toolset.backend.get_nodes_by_ids([chosen_id])
            if nodes:
                n = nodes[0]
                linked.append({
                    "text": text,
                    "entity_type": n["label"],
                    "id": n["id"],
                    "name": n["name"],
                    "selection_reason": "user_override" if text in overrides else "conversation",
                })
                continue

        # Subject entities (Method, Task, Topic, Dataset): search across all subject kinds so
        # parser type guesses do not hide exact matches of another kind (e.g. Method vs Task).
        if etype is None or etype in SUBJECT_LABELS:
            res = toolset.find(None, text, limit=20)
            subj_rows = [r for r in res.rows if r.get("label") in SUBJECT_LABELS]
            if not subj_rows and etype is not None:
                res_typed = toolset.find(etype, text, limit=10)
                subj_rows = [r for r in res_typed.rows if r.get("label") in SUBJECT_LABELS]
            if not subj_rows:
                alias_hits = toolset.display_alias_candidates(text)
                if alias_hits:
                    subj_rows = [
                        r for r in toolset.backend.get_nodes_by_ids([m["id"] for m in alias_hits[:8]])
                        if r.get("label") in SUBJECT_LABELS
                    ]
            if subj_rows:
                variants = _stem_variants(text)
                enriched: list[dict[str, Any]] = []
                for r in subj_rows:
                    item = dict(r)
                    item["paper_count"] = _candidate_paper_count(item, toolset)
                    item["_exact"] = _is_exact_subject_match(item, text, variants)
                    enriched.append(item)
                exact_pool = [r for r in enriched if r["_exact"]]
                pool = exact_pool if exact_pool else enriched
                implied_kind = _infer_implied_subject_kind(question, text)

                if implied_kind and any(r["label"] == implied_kind for r in pool):
                    pool.sort(key=lambda r: (0 if r["label"] == implied_kind else 1, -int(r["paper_count"]), str(r["id"])))
                    reason = f"implied_kind:{implied_kind}"
                else:
                    pool.sort(key=lambda r: (-int(r["paper_count"]), str(r["id"])))
                    reason = "most_papers" if len(pool) > 1 else "only_match"

                top = pool[0]
                rest_all = [r for r in (pool[1:] + [r for r in enriched if not r["_exact"] and r not in pool]) if r["id"] != top["id"]]
                clean_alts = [
                    {"id": r["id"], "label": r["label"], "name": r["name"], "paper_count": int(r["paper_count"])}
                    for r in rest_all[:5]
                ]
                kind_choices = [a for a in clean_alts if a["label"] != top["label"]]
                linked.append({
                    "text": text,
                    "entity_type": top["label"],
                    "id": top["id"],
                    "name": top["name"],
                    "paper_count": int(top["paper_count"]),
                    "selection_reason": reason,
                    "implied_kind": implied_kind,
                    "alternatives": clean_alts,
                    "kind_choices": kind_choices,
                })
                continue
            if etype in SUBJECT_LABELS:
                linked.append({"text": text, "entity_type": etype, "id": None, "name": None})
                continue

        res = toolset.find(etype, text, limit=5)
        if res.empty and etype is not None:
            # Retry without strict type if initial type missed
            res = toolset.find(None, text, limit=5)

        if res.ambiguous:
            disambiguation.append({
                "mention": text,
                "entity_type": etype or "Researcher",
                "candidates": res.rows,
            })
        elif not res.empty:
            top = res.rows[0]
            linked.append({
                "text": text,
                "entity_type": top["label"],
                "id": top["id"],
                "name": top["name"],
                "alternatives": res.rows[1:3],
            })
        else:
            linked.append({"text": text, "entity_type": etype, "id": None, "name": None})

    return {
        "linked": linked,
        "needs_disambiguation": len(disambiguation) > 0,
        "disambiguation": disambiguation,
    }


def route_mode(question: str, requested_mode: str, parsed: dict[str, Any], linked: list[dict[str, Any]]) -> str:
    """Route 'auto' into 'global', 'local', or 'multi_hop'."""
    if requested_mode in ("local", "global", "multi_hop"):
        return requested_mode
    q_low = question.lower()
    intent = parsed.get("intent")
    has_ids = any(x.get("id") and x.get("entity_type") != "Venue" for x in linked)
    global_cues = (
        "main research directions",
        "main research communities",
        "research communities in the",
        "which research communities work on",
        "overall themes",
        "summarize the corpus",
        "method portfolios of aaai and ijcai",
    )
    if any(cue in q_low for cue in global_cues) or (intent == "global_summary" and not has_ids):
        return "global"
    if intent == "local_summary" and has_ids and not any(w in q_low for w in ("how many", "which", "top ", "path", "collaborat", "trend", "grew", "after ")):
        return "local"
    return "multi_hop"


def _normalize_plan(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for st in steps[:4]:
        tool = st.get("tool")
        if tool not in RAGToolset.TOOL_NAMES:
            continue
        args = dict(st.get("args") or {})
        cleaned.append({"tool": tool, "args": args, "purpose": st.get("purpose", "")})
    return cleaned


_ID_KEYS = ("topic_id", "method_id", "task_id", "dataset_id", "researcher_id", "organization_id")
_NEIGHBOR_OPTIONS = frozenset({"target_labels", "direction", "min_support", "include_cooccurrence", "min_cooccurrence_papers"})
_FILTER_SPELLINGS = frozenset({"year", "before_year", "after_year", "venue_id"})
_KIND_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("organization", ("organization", "organisation", "institution", "institute", "universit", "lab ", "labs", "compan", "affiliation", "tổ chức", "trường", "viện", "công ty")),
    ("researcher", ("researcher", "author", "scientist", "scholar", "tác giả", "nhà nghiên cứu", "nhà khoa học")),
    ("method", ("method", "technique", "algorithm", "approach", "phương pháp")),
    ("task", ("task", "bài toán", "nhiệm vụ")),
    ("dataset", ("dataset", "benchmark", "tập dữ liệu", "bộ dữ liệu")),
    ("topic", ("topic", "research area", "chủ đề", "lĩnh vực")),
)
_CITATION_WORDS = ("citation", "cited", "trích dẫn")
_COUNT_WORDS = ("how many", "number of papers", "count of", "bao nhiêu")
_RANK_WORDS = ("most", "top", "rank", "leading", "highest", "largest", "biggest", "nhiều nhất", "xếp hạng", "hàng đầu")
_PAPER_WORDS = ("paper", "publication", "article", "bài báo", "công bố", "công trình")


def _ranked_kind(question: str) -> str | None:
    """The kind of thing a question ranks: the first kind word in it."""
    q_low = f" {question.lower()} "
    found = [(q_low.index(word), kind) for kind, words in _KIND_WORDS for word in words if word in q_low]
    return min(found)[1] if found else None


def _linked_filters(linked: list[dict[str, Any]]) -> dict[str, str]:
    filters: dict[str, str] = {}
    for item in linked:
        kind = str(item.get("entity_type") or "").lower()
        if item.get("id") and f"{kind}_id" in _ID_KEYS:
            filters.setdefault(f"{kind}_id", item["id"])
    return filters


def _constraint_filters(parsed: dict[str, Any]) -> dict[str, Any]:
    """The years and venue the question states, as paper filters. The whole corpus is no restriction."""
    found: dict[str, Any] = {}
    lo, hi = parsed.get("year_min"), parsed.get("year_max")
    if lo is not None and not (lo <= CORPUS_YEARS[0] and (hi is None or hi >= CORPUS_YEARS[1])):
        found["year_min"] = lo
    if hi is not None and not (hi >= CORPUS_YEARS[1] and (lo is None or lo <= CORPUS_YEARS[0])):
        found["year_max"] = hi
    if parsed.get("venue"):
        found["venue"] = parsed["venue"]
    return found


def _is_growth(args: dict[str, Any]) -> bool:
    return _AGGREGATE_METRICS.get(str(args.get("metric") or "")) in ("share_growth", "count_growth")


def _open_the_unstated_end(steps: list[dict[str, Any]], parsed: dict[str, Any]) -> None:
    """Removes a year bound that closes a range the question left open ("since 2023")."""
    side = parsed.get("open_bound")
    if not side:
        return
    stated, unstated = ("year_min", "year_max") if side == "from" else ("year_max", "year_min")
    for step in steps:
        args = step["args"]
        if step["tool"] == "trend" and args.get("period"):
            args.pop("period")
        filters = args.get("filters")
        if not filters or (step["tool"] == "aggregate" and _is_growth(args)):
            continue
        filters = split_venue_year(dict(filters))
        if any(k in filters for k in ("year", "year_min", "year_max")):
            for key in ("year", unstated):
                filters.pop(key, None)
            filters[stated] = parsed[stated]
        args["filters"] = filters


def _apply_constraints(steps: list[dict[str, Any]], parsed: dict[str, Any]) -> list[str]:
    """Put the question's years and venue into the steps that count or list papers.

    Returns what could not be applied, so the plan is not run as if it were unrestricted.
    """
    _open_the_unstated_end(steps, parsed)
    wanted = _constraint_filters(parsed)
    if not wanted:
        return []
    placed: set[str] = set()
    for step in steps:
        tool, args = step["tool"], step["args"]
        filters = split_venue_year(dict(args.get("filters") or {}))
        if tool in ("papers", "aggregate"):
            if tool == "aggregate" and _is_growth(args):
                # A change in share compares the years on both sides of the cutoff, so the
                # cutoff must not also remove the earlier years.
                cutoff = parsed.get("after_year")
                if cutoff is not None:
                    filters["after_year"] = cutoff
                    for key in ("year_min", "year_max", "year"):
                        filters.pop(key, None)
                    placed.update({"year_min", "year_max"})
                if "venue" in wanted:
                    filters.setdefault("venue", wanted["venue"])
                    placed.add("venue")
            else:
                if any(k in filters for k in ("year", "year_min", "year_max", "after_year", "before_year")):
                    placed.update({"year_min", "year_max"})
                else:
                    for key in ("year_min", "year_max"):
                        if key in wanted:
                            filters[key] = wanted[key]
                            placed.add(key)
                if "venue" in wanted:
                    filters.setdefault("venue", wanted["venue"])
                    placed.add("venue")
            args["filters"] = filters
        elif tool == "trend" and ("year_min" in wanted or "year_max" in wanted):
            args.setdefault("period", [parsed.get("year_min") or CORPUS_YEARS[0], parsed.get("year_max") or CORPUS_YEARS[1]])
            placed.update({"year_min", "year_max"})
    if not placed:
        # Only neighbourhood steps remain; their paper filters restrict the shared papers.
        for step in steps:
            if step["tool"] == "neighbors":
                step["args"]["filters"] = {**wanted, **dict(step["args"].get("filters") or {})}
                placed.update(wanted)
    missing = sorted(set(wanted) - placed)
    if not missing:
        return []
    what = ", ".join("the venue" if k == "venue" else "the years" for k in missing)
    return [f"This plan cannot apply {what} of the question; count or list with aggregate or papers instead."]


def _shift_refs(value: Any, by: int) -> Any:
    if isinstance(value, str) and value.startswith("$step"):
        return re.sub(r"^\$step(\d+)", lambda m: f"$step{int(m.group(1)) + by}", value)
    if isinstance(value, list):
        return [_shift_refs(v, by) for v in value]
    if isinstance(value, dict):
        return {k: _shift_refs(v, by) for k, v in value.items()}
    return value


def _ranking_step(kind: str, question: str, parsed: dict[str, Any], linked: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    subjects = {k: v for k, v in _linked_filters(linked).items() if k != f"{kind}_id"}
    metric = "citations" if any(w in question.lower() for w in _CITATION_WORDS) else "paper_count"
    return {
        "tool": "aggregate",
        "args": {"entity_ids": [], "by": kind, "metric": metric,
                 "filters": {**subjects, **_constraint_filters(parsed)}, "limit": limit},
        "purpose": f"rank {kind}s by {'citations' if metric == 'citations' else 'papers'}",
    }


# A request to see papers, as opposed to a count or a ranking by number of papers.
_PAPER_LIST_RE = re.compile(
    r"^\W*(?:please\s+|can you\s+)?(?:(?:which|what)\s+(?:\w+\s+)?(?:papers|publications)\s+(?:did|does|do|has|have)\b"
    r"|(?:list|show|give)(?:\s+me)?\b[^?]{0,90}?\b(?:papers|publications)\b)"
    r"|(?:bài báo|công trình)\s+nào|(?:liệt kê|cho (?:tôi )?xem)[^?]{0,60}(?:bài báo|công trình)",
    re.I,
)
_NOT_A_LIST_RE = re.compile(
    r"\bhow many\b|\bnumber of\b|\bcounts?\b|\bby (?:publications?|papers?|paper count)\b|bao nhiêu|số (?:lượng|bài)", re.I
)


# "the second organization", "tổ chức thứ hai": which place in the ranking is meant.
_ORDINALS: tuple[tuple[int, re.Pattern[str]], ...] = tuple(
    (place, re.compile(rf"\b(?:{english})\b|thứ (?:{vietnamese})\b", re.I))
    for place, english, vietnamese in ((2, "second|2nd", "hai|2"), (3, "third|3rd", "ba|3"), (4, "fourth|4th", "tư|4"), (5, "fifth|5th", "năm|5"))
)


def _end_with_paper_list(steps: list[dict[str, Any]], question: str) -> list[dict[str, Any]]:
    """A plan for "which papers ..." that stops at a count of one organization or researcher
    answers a different question; the papers of that one entity are what was asked for."""
    if not steps or any(st["tool"] == "papers" for st in steps):
        return steps
    last = steps[-1]
    args = last["args"]
    by = str(args.get("by") or "")
    if last["tool"] != "aggregate" or by not in ("organization", "researcher") or str(args.get("metric") or "paper_count") != "paper_count":
        return steps
    named = args.get("entity_ids") or []
    named = [named] if isinstance(named, str) else list(named)
    filters = dict(args.get("filters") or {})
    own = [x for x in named if str(x).startswith(f"{by}:") or str(x).startswith("$step")]
    if len(own) == 1 and len(named) == 1:
        value = own[0]
        listed = {"tool": "papers", "args": {"filters": {**filters, f"{by}_id": value}, "limit": 20}, "purpose": "list papers"}
        return [*steps[:-1], listed]
    place = next((n for n, pattern in _ORDINALS if pattern.search(question)), 1)
    # A ranking cut exactly at the place asked about: the papers of whoever holds that place.
    if not named and args.get("limit") == place and len(steps) < 4:
        kept = {k: v for k, v in filters.items() if k != f"{by}_id"}
        reference = f"$step{len(steps)}.ids" + ("" if place == 1 else f"[{place - 1}]")
        listed = {"tool": "papers", "args": {"filters": {**kept, f"{by}_id": reference}, "limit": 20}, "purpose": "list papers"}
        return [*steps, listed]
    return steps


def repair_plan(
    steps: list[dict[str, Any]], question: str, parsed: dict[str, Any], linked: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Mechanical fixes for slips that have one reading.

    A description used as a name ("find the top organization") means the leader of a ranking, so
    it becomes that ranking.
    """
    steps = [{**st, "args": json.loads(json.dumps(st.get("args") or {}))} for st in steps]
    requested = parsed.get("top_n")

    for index, step in enumerate(steps):
        args = step["args"]
        if step["tool"] != "find":
            continue
        text = str(args.get("text") or args.get("name") or args.get("query") or "")
        kind = str(args.get("entity_type") or "").lower()
        if kind not in ("organization", "researcher"):
            kind = _ranked_kind(text) or ""
        if kind in ("organization", "researcher") and is_generic_mention(text):
            steps[index] = _ranking_step(kind, question, parsed, linked, requested or 1)

    # A description standing where an ID belongs: rank first, then use the leader.
    leading: dict[str, str] = {}
    for step in steps:
        filters = step["args"].get("filters")
        holders = [filters] if isinstance(filters, dict) else []
        for holder in holders:
            for key in ("organization_id", "researcher_id"):
                value = holder.get(key)
                if isinstance(value, str) and ":" not in value and not value.startswith("$step") and is_generic_mention(value):
                    leading[key] = value
                    holder[key] = f"$leader:{key}"
    for key in leading:
        if len(steps) >= 4:
            break
        steps = [_ranking_step(key[:-3], question, parsed, linked, requested or 1)] + [
            {**st, "args": _shift_refs(st["args"], 1)} for st in steps
        ]
        for step in steps[1:]:
            filters = step["args"].get("filters")
            if isinstance(filters, dict) and filters.get(key) == f"$leader:{key}":
                filters[key] = "$step1.ids"

    if _PAPER_LIST_RE.search(question) and not _NOT_A_LIST_RE.search(question):
        steps = _end_with_paper_list(steps, question)

    # The size the question asks for applies to its final ranking.
    if requested:
        for step in reversed(steps):
            if step["tool"] in ("aggregate", "rank", "trend") and step["args"].get("by") != "year":
                step["args"]["limit"] = requested
                break
    return steps


def validate_plan(
    steps: list[dict[str, Any]], parsed: dict[str, Any], linked: list[dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """(errors that make the plan unrunnable, linked entities the plan leaves out)."""
    errors: list[str] = []
    if not steps:
        return ["The plan has no steps."], []
    known_ids = {str(x["id"]) for x in linked if x.get("id")}
    known_ids |= {str(a["id"]) for x in linked for a in x.get("alternatives") or [] if isinstance(a, dict) and a.get("id")}
    for number, step in enumerate(steps, start=1):
        tool, raw = step["tool"], step.get("args") or {}
        bad_refs = [k for k in referenced_steps(raw) if not 0 < k < number]
        if bad_refs:
            errors.append(f"Step {number} refers to step {bad_refs[0]}, which is not an earlier step.")
        try:
            args = _coerce_tool_args(tool, raw)
        except (UnsupportedRequest, TypeError, ValueError) as exc:
            errors.append(f"Step {number}: {exc}")
            continue
        if tool == "find" and is_generic_mention(str(args.get("text") or "")):
            errors.append(f"Step {number}: {args.get('text')!r} describes a kind of thing and is not a name. Rank with aggregate instead.")
        filters = args.get("filters") or {}
        if tool in ("papers", "aggregate", "neighbors"):
            allowed = set(PAPER_FILTER_KEYS) | _FILTER_SPELLINGS
            if tool == "aggregate":
                allowed |= set(GROWTH_OPTION_KEYS)
            if tool == "neighbors":
                allowed |= _NEIGHBOR_OPTIONS
            unknown = sorted(set(filters) - allowed)
            if unknown:
                errors.append(f"Step {number}: {tool} has no filter {', '.join(unknown)}.")
        if tool == "aggregate":
            by = str(args.get("by") or "year")
            if by not in GROUPINGS:
                errors.append(f"Step {number}: aggregate cannot group by {by!r}.")
            metric = str(args.get("metric") or "paper_count").lower()
            if metric not in _AGGREGATE_METRICS:
                errors.append(f"Step {number}: aggregate has no metric {metric!r}.")
            elif _is_growth(args) and not any(k in filters for k in SUBJECT_FILTER_KEYS) and not any(
                str(i).split(":")[0] in ("method", "task", "dataset", "topic") for i in args.get("entity_ids") or []
            ):
                errors.append(f"Step {number}: {metric} needs a subject filter (method_id, task_id, dataset_id or topic_id).")
        if tool == "trend" and args.get("sort_by") not in (None, *TREND_SORTS):
            errors.append(f"Step {number}: trend cannot sort by {args.get('sort_by')!r}.")
        if tool == "rank" and args.get("measure"):
            measure = str(args["measure"]).strip().lower().replace(" ", "_").replace("-", "_")
            if measure not in _RANK_MEASURES:
                errors.append(f"Step {number}: rank has no measure {args['measure']!r}.")
            elif _RANK_MEASURES.get(measure) in ("lift", "rca", "ppr_score") and not args.get("scope"):
                errors.append(f"Step {number}: {measure} needs a scope (a subject ID).")

        values: list[Any] = [args.get(k) for k in ("node_id", "source_id", "target_id")]
        values += list(args.get("entity_ids") or [])
        values += [filters.get(k) for k in _ID_KEYS]
        for value in values:
            for item in value if isinstance(value, list) else [value]:
                if not isinstance(item, str) or not item:
                    continue
                if item.startswith("$step"):
                    if not referenced_steps(item):
                        errors.append(f"Step {number}: {item!r} is not a reference. Write $stepK.ids or $stepK.ids[0].")
                    continue
                if ":" not in item and is_generic_mention(item):
                    errors.append(f"Step {number}: {item!r} is a description, not an entity. Rank first and use $stepK.ids.")
                elif ":" in item and known_ids and item not in known_ids and not item.startswith(("research:", "N1:", "N2:", "venue:")):
                    errors.append(f"Step {number}: {item} is not one of the linked entity IDs.")

    text = json.dumps(steps, ensure_ascii=False).lower()
    unused = [
        str(x.get("name") or x.get("text"))
        for x in linked
        if x.get("id") and x.get("entity_type") != "Venue"
        and str(x["id"]).lower() not in text and str(x.get("text") or "").lower() not in text
        and not any(str(a.get("id", "")).lower() in text for a in x.get("alternatives") or [] if isinstance(a, dict))
    ]
    return errors, unused


def rules_plan(question: str, parsed: dict[str, Any], linked: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A plan for the plainest counting, ranking and listing questions, for when the model has none.

    It returns no plan rather than answer something else.
    """
    q_low = question.lower()
    filters = _linked_filters(linked)
    entities = [x for x in linked if x.get("id") and x.get("entity_type") != "Venue"]
    if len(entities) > len(filters):
        return []
    constraints = _constraint_filters(parsed)
    kind = _ranked_kind(question)
    if any(w in q_low for w in _COUNT_WORDS):
        if any(w in q_low for w in _PAPER_WORDS):
            return [{"tool": "papers", "args": {"filters": {**filters, **constraints}, "limit": 10}, "purpose": "count papers"}]
        return []
    if kind and any(re.search(rf"\b{re.escape(w)}\b", q_low) for w in _RANK_WORDS):
        step = _ranking_step(kind, question, parsed, linked, parsed.get("top_n") or 10)
        # A ranking inside the named entity itself ("top researchers at X") keeps it as a filter.
        return [step]
    if (filters or constraints) and any(w in q_low for w in _PAPER_WORDS) and not kind:
        return [{"tool": "papers", "args": {"filters": {**filters, **constraints}, "limit": 20}, "purpose": "list papers"}]
    return []


def plan_question(
    question: str,
    parsed: dict[str, Any],
    linked: list[dict[str, Any]],
    llm: LLMClient,
) -> dict[str, Any]:
    """A checked 1-4 step plan: from the model, retried once with the reason, else from rules.

    ``steps`` is empty when no plan answers the question as asked; ``problems`` says why.
    """
    resolved_summary = [
        {"mention": x["text"], "label": x["entity_type"], "id": x["id"], "name": x["name"]}
        for x in linked if x.get("id")
    ]
    missing = [str(x["text"]) for x in linked if not x.get("id")]
    payload: dict[str, Any] = {
        "question": question,
        "parsed": {k: v for k, v in parsed.items() if k not in ("entities", "language", "top_n") and v is not None},
        "linked_entities": resolved_summary,
    }
    if missing:
        payload["names_not_found_in_graph"] = missing
    user_msg = json.dumps(payload, ensure_ascii=False)

    def checked(steps: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str], list[str]]:
        steps = repair_plan(steps, question, parsed, linked)
        constraint_errors = _apply_constraints(steps, parsed)
        errors, unused = validate_plan(steps, parsed, linked)
        return steps, errors + constraint_errors, unused

    def with_missing(result: dict[str, Any]) -> dict[str, Any]:
        """A name the graph does not hold must not be dropped from the question unnoticed."""
        text = json.dumps(result["steps"], ensure_ascii=False).lower()
        dropped = [name for name in missing if name.lower() not in text]
        if dropped and result["steps"]:
            return {"steps": [], "source": "none", "unused": result["unused"], "not_found": dropped,
                    "problems": [f"Nothing in the graph is named {', '.join(repr(n) for n in dropped)}."]}
        return {**result, "not_found": []}

    problems: list[str] = []
    model_failures = 0
    fallback_candidate: dict[str, Any] | None = None
    for attempt in (0, 1):
        version = "rag-plan-v5" if attempt == 0 else "rag-plan-v5-retry"
        message = user_msg if attempt == 0 else (
            user_msg + f"\n\nPrevious plan was rejected: {' '.join(problems)[:600]} Return a corrected 1-4 step JSON plan."
        )
        try:
            res = llm.complete(
                prompt_version=version, system=_PLAN_SYS, user=message,
                schema=PLAN_SCHEMA, schema_name="tool_plan", max_tokens=512,
            )
        except LLMError as exc:
            model_failures += 1
            problems = [str(exc)[:200]]
            continue
        proposed = _normalize_plan(res.parsed.get("steps", [])) if isinstance(res.parsed, dict) else []
        if not proposed:
            problems = ["The plan had no usable steps."]
            continue
        steps, errors, unused = checked(proposed)
        if not errors:
            result = {"steps": steps, "source": "model", "problems": [], "unused": unused}
            if not unused:
                return with_missing(result)
            # A left-out entity is worth one retry, but the plan may still be right without it.
            fallback_candidate = result
            problems = [f"The plan does not use {', '.join(unused)}."]
            continue
        problems = errors

    if fallback_candidate is not None:
        return with_missing(fallback_candidate)
    steps = rules_plan(question, parsed, linked)
    if steps:
        steps, errors, unused = checked(steps)
        if not errors:
            return with_missing({"steps": steps, "source": "rules", "problems": problems, "unused": unused})
    return {
        "steps": [], "source": "none", "problems": problems, "unused": [], "not_found": missing,
        "model_unavailable": model_failures == 2,
    }


def build_plan(
    question: str,
    parsed: dict[str, Any],
    linked: list[dict[str, Any]],
    llm: LLMClient,
) -> list[dict[str, Any]]:
    """The steps of ``plan_question``."""
    return plan_question(question, parsed, linked, llm)["steps"]
