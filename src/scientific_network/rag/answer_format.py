"""Answers written straight from query results.

Counts, rankings, paper lists, comparisons, time series, neighbourhoods, paths and trends have
one correct wording of their numbers, so they are formatted here, in English or Vietnamese,
instead of being retold by the language model. Each sentence states values of the row it names
and points to the step that computed them. Entity names are left as the graph spells them.

``compose_from_results`` returns None for results that need prose (community reports); the
caller then asks the model and checks what it writes.
"""

from __future__ import annotations

from typing import Any

#: How many entries a written answer lists; the table holds the rest.
LIST_SIZE = 10
LISTED_PAPERS = 5
_FORMATTED = frozenset({"ranking", "comparison", "series", "paper_list", "neighborhood", "path", "trend"})

_TEXT: dict[str, dict[str, str]] = {
    "en": {
        "and": "and",
        "organization": "organization", "organizations": "organizations",
        "researcher": "researcher", "researchers": "researchers",
        "method": "method", "methods": "methods", "task": "task", "tasks": "tasks",
        "dataset": "dataset", "datasets": "datasets", "topic": "topic", "topics": "topics",
        "venue": "venue", "venues": "venues", "paper": "paper", "papers": "papers",
        "Organization": "organizations", "Researcher": "researchers", "Paper": "papers",
        "Method": "methods", "Task": "tasks", "Dataset": "datasets", "Topic": "topics",
        "m_paper_count": "papers", "m_citations": "citations inside the corpus",
        "m_share": "share of papers", "m_pagerank": "PageRank", "m_betweenness": "betweenness centrality",
        "m_eigenvector": "eigenvector centrality", "m_degree": "number of network neighbours",
        "m_strength": "weighted degree", "m_lift": "lift of personalized PageRank",
        "m_ppr_score": "personalized PageRank", "m_rca": "revealed comparative advantage",
        "m_in_corpus_citations": "citations inside the corpus",
        "m_slope_of_share": "yearly change in share", "m_share_change": "change in share",
        "m_count_change": "change in the number of papers", "m_cagr_of_share_2021_2025": "yearly growth of share",
        "m_total_papers": "number of papers", "m_recent_window_papers": "papers in recent years",
        "scope_method": "using the method {0}", "scope_task": "on the task {0}",
        "scope_dataset": "using the dataset {0}", "scope_topic": "on the topic {0}",
        "scope_organization": "from {0}", "scope_researcher": "by {0}",
        "scope_venue": "at {0}", "scope_year": "in {0}", "scope_years": "from {0} to {1}",
        "scope_since": "from {0} on", "scope_until": "up to {0}", "scope_text": "with '{0}' in the title",
        "scope_many": "{0} {1}",
        "leader": "**{name}** has the most {metric}{scope}: {value} {ref}.",
        "leader_other": "**{name}** ranks first by {metric}{scope}, with {value} {ref}.",
        "tied": "{names} are tied for first place by {metric}{scope}, with {value} each {ref}.",
        "runners": "Next: {items}.",
        "ranking_head": "Top {n} {kind} by {metric}{scope} {ref}:",
        "ranking_total": "{total} {kind} have at least one matching paper; the table lists {shown}.",
        "tie_cut": "Further entries are tied with the last one listed.",
        "network_head": "Ranked by {metric} in the {network} {ref}:",
        "special_head": "Ranked by {metric} for {subject} {ref}:",
        "N1": "researcher co-authorship network", "N2": "organization collaboration network",
        "N3": "citation network between corpus papers", "N4": "full research network",
        "on_subject": "{k} of {n} papers on the subject",
        "times": "{0} times",
        "count": "Found **{total}** {papers_word}{scope} {ref}.",
        "count_all": "The corpus holds **{total}** papers {ref}.",
        "by_paper_count": "number of papers",
        "no_papers": "No papers match{scope} {ref}.",
        "coverage": "The corpus covers AAAI and IJCAI from 2021 to 2025 only.",
        "papers_cited": "The most cited inside the corpus:", "papers_recent": "The newest:",
        "paper_line": "{title} ({venue} {year}; {cited}) [{pid}]",
        "cited": "cited {0} times in the corpus", "cited_one": "cited once in the corpus",
        "more_in_table": "The table lists {shown} of them.",
        "one_entity": "**{name}**: {metric}{scope}: {value} {ref}.",
        "compare_two": "{a} has more {metric} than {b}{scope}: {va} against {vb} {ref}.",
        "compare_equal": "{a} and {b} have the same number of {metric}{scope}: {va} each {ref}.",
        "compare_head": "{Metric} compared{scope} {ref}:",
        "series_head": "Papers by year{scope} {ref}:",
        "series_line": "{year}: {count}",
        "series_share": "{year}: {count} ({share} of {total})",
        "series_total": "{total} papers in all.",
        "yearly_head": "Papers per year{scope} {ref}:",
        "growth_head": "{total} organizations qualify when ranked by {measure} after {cutoff}{scope} {ref}:",
        "growth_head_up": "{total} organizations increased their share of papers after {cutoff}{scope} {ref}:",
        "growth_share": "change in share", "growth_count": "change in papers per year",
        # With no papers at all before the cutoff there is no earlier share to state.
        "growth_line_new": "{name}: {post} after {cutoff}, a share of {post_share}; it has no papers up to {cutoff}, so the change of {delta} points counts the earlier share as zero",
        "rel_COOCCURS_IN_PAPERS": "appears in the same papers", "rel_APPLIED_TO": "applied to", "rel_EVALUATED_ON": "evaluated on",
        "growth_line": "{name}: {post} after {cutoff} against {pre} before, a share of {post_share} against {pre_share} ({delta} points)",
        "of": "{0} of {1} papers",
        "growth_threshold": "Only organizations with at least {total} papers after {cutoff}, {subject} of them on the subject, are ranked.",
        "none_qualify": "No organization meets these conditions{scope} {ref}.",
        "trend_head": "{Group} ordered by {metric}, AAAI and IJCAI together {ref}:",
        "trend_group": "{cls} {kind}", "rising": "Rising", "declining": "Declining", "emerging": "Emerging", "all": "All",
        "trend_line": "{name}: {first_share} of papers in {first} and {last_share} in {last} ({total} papers in all)",
        "trend_one": "{name} ({kind}) is classed as {cls}: {first_share} of papers in {first} and {last_share} in {last}; {total} papers in all {ref}.",
        "trend_caveat": "These are trends in two conference series, not in the whole field.",
        "nb_COLLABORATED_WITH": "{center} shares papers with {total} organizations{scope} {ref}.",
        "nb_COAUTHORED_WITH": "{center} has co-authored with {total} researchers{scope} {ref}.",
        "nb_COOCCURS_IN_PAPERS": "{total} {kind} appear in the same papers as {center}{scope} {ref}.",
        "nb_APPLIED_TO": "Papers state that {center} is linked by 'applied to' with {total} {kind}{scope} {ref}.",
        "nb_EVALUATED_ON": "Papers state that {center} is linked by 'evaluated on' with {total} {kind}{scope} {ref}.",
        "nb_AFFILIATED_ORG": "{total} researchers have listed {center} as an affiliation{scope} {ref}.",
        "nb_AFFILIATED_RES": "{center} has listed {total} organizations as affiliations{scope} {ref}.",
        "nb_generic": "{total} entities are linked to {center}{scope} {ref}.",
        "nb_several": "{total} entities are linked to the {seeds} starting entities{scope} {ref}.",
        "nb_most": "The most strongly supported:",
        "support_shared": "{0} shared papers", "support_coauthored": "{0} co-authored papers",
        "support_listed": "listed on {0} papers", "support_both": "{0} papers with both",
        "support_generic": "{0} supporting papers",
        "path_direct": "{a} and {b} are directly linked {ref}:",
        "path_hops": "The shortest link found between {a} and {b} has {n} steps {ref}:",
        "path_note": "Other links of the same length may exist.",
        "no_path": "No link between them was found within the search limit {ref}.",
        "p_AFFILIATED_WITH": "{s} lists {t} as an affiliation{n}",
        "p_AFFILIATED_WITH_n": " (on {0} papers)",
        "p_AUTHORED": "{s} is an author of the paper '{t}'",
        "p_COLLABORATED_WITH": "{s} and {t} share papers{n}",
        "p_COAUTHORED_WITH": "{s} and {t} co-authored papers{n}",
        "p_count_n": " ({0} papers)",
        "p_CITES": "the paper '{s}' cites '{t}'",
        "p_USES_METHOD": "the paper '{s}' uses the method {t}",
        "p_ADDRESSES_TASK": "the paper '{s}' addresses the task {t}",
        "p_USES_DATASET": "the paper '{s}' uses the dataset {t}",
        "p_HAS_TOPIC": "the paper '{s}' has the topic {t}",
        "p_PUBLISHED_IN": "the paper '{s}' was published in {t}",
        "p_generic": "{s} is linked to {t} ({rel})",
        "entity": "{name} is in the graph as a {label} with {count} papers {ref}.",
        "start_ranked": "{name} ranks first among {kind} by {metric} ({value}) {ref}.",
        "start_set": "The results below are limited to the {total} {kind} linked to {center} {ref}.",
        "entities": "entities",
        "failed": "Part of the question could not be answered: {note}",
        "nothing": "No result: {note}",
        "affiliation_basis": "A paper counts for an organization only when an author listed it on that paper.",
    },
    "vi": {
        "and": "và",
        "organization": "tổ chức", "organizations": "tổ chức",
        "researcher": "nhà nghiên cứu", "researchers": "nhà nghiên cứu",
        "method": "phương pháp", "methods": "phương pháp", "task": "bài toán", "tasks": "bài toán",
        "dataset": "bộ dữ liệu", "datasets": "bộ dữ liệu", "topic": "chủ đề", "topics": "chủ đề",
        "venue": "hội nghị", "venues": "hội nghị", "paper": "bài báo", "papers": "bài báo",
        "Organization": "tổ chức", "Researcher": "nhà nghiên cứu", "Paper": "bài báo",
        "Method": "phương pháp", "Task": "bài toán", "Dataset": "bộ dữ liệu", "Topic": "chủ đề",
        "m_paper_count": "bài báo", "m_citations": "lượt trích dẫn trong kho dữ liệu",
        "m_share": "tỷ trọng bài báo", "m_pagerank": "PageRank", "m_betweenness": "độ trung tâm trung gian (betweenness)",
        "m_eigenvector": "độ trung tâm eigenvector", "m_degree": "số nút liền kề",
        "m_strength": "bậc có trọng số", "m_lift": "hệ số lift của PageRank cá nhân hóa",
        "m_ppr_score": "PageRank cá nhân hóa", "m_rca": "lợi thế so sánh bộc lộ (RCA)",
        "m_in_corpus_citations": "lượt trích dẫn trong kho dữ liệu",
        "m_slope_of_share": "mức thay đổi tỷ trọng mỗi năm", "m_share_change": "mức thay đổi tỷ trọng",
        "m_count_change": "mức thay đổi số bài báo", "m_cagr_of_share_2021_2025": "tốc độ tăng tỷ trọng mỗi năm",
        "m_total_papers": "số bài báo", "m_recent_window_papers": "số bài báo các năm gần đây",
        "scope_method": "dùng phương pháp {0}", "scope_task": "về bài toán {0}",
        "scope_dataset": "dùng bộ dữ liệu {0}", "scope_topic": "về chủ đề {0}",
        "scope_organization": "của {0}", "scope_researcher": "của tác giả {0}",
        "scope_venue": "tại {0}", "scope_year": "trong năm {0}", "scope_years": "từ {0} đến {1}",
        "scope_since": "từ năm {0}", "scope_until": "đến năm {0}", "scope_text": "có '{0}' trong tiêu đề",
        "scope_many": "{0} {1}",
        "leader": "**{name}** có nhiều {metric} nhất{scope}: {value} {ref}.",
        "leader_other": "**{name}** đứng đầu theo {metric}{scope}, với {value} {ref}.",
        "tied": "{names} cùng đứng đầu theo {metric}{scope}, mỗi bên {value} {ref}.",
        "runners": "Tiếp theo: {items}.",
        "ranking_head": "{n} {kind} đứng đầu theo {metric}{scope} {ref}:",
        "ranking_total": "Có {total} {kind} có ít nhất một bài báo phù hợp; bảng liệt kê {shown}.",
        "tie_cut": "Còn các mục khác bằng điểm với mục cuối được liệt kê.",
        "network_head": "Xếp hạng theo {metric} trong {network} {ref}:",
        "special_head": "Xếp hạng theo {metric} cho {subject} {ref}:",
        "N1": "mạng đồng tác giả", "N2": "mạng hợp tác giữa các tổ chức",
        "N3": "mạng trích dẫn giữa các bài trong kho", "N4": "toàn bộ mạng nghiên cứu",
        "on_subject": "{k} trên {n} bài báo thuộc chủ đề",
        "times": "{0} lần",
        "count": "Tìm thấy **{total}** {papers_word}{scope} {ref}.",
        "count_all": "Kho dữ liệu có **{total}** bài báo {ref}.",
        "by_paper_count": "số bài báo", "by_citations": "số lượt trích dẫn trong kho dữ liệu",
        "no_papers": "Không có bài báo nào phù hợp{scope} {ref}.",
        "coverage": "Kho dữ liệu chỉ gồm AAAI và IJCAI từ 2021 đến 2025.",
        "papers_cited": "Được trích dẫn nhiều nhất trong kho dữ liệu:", "papers_recent": "Mới nhất:",
        "paper_line": "{title} ({venue} {year}; {cited}) [{pid}]",
        "cited": "được trích dẫn {0} lần trong kho", "cited_one": "được trích dẫn 1 lần trong kho",
        "more_in_table": "Bảng liệt kê {shown} bài trong số đó.",
        "one_entity": "**{name}**: {metric}{scope}: {value} {ref}.",
        "compare_two": "{a} có nhiều {metric} hơn {b}{scope}: {va} so với {vb} {ref}.",
        "compare_equal": "{a} và {b} có số {metric}{scope} bằng nhau: mỗi bên {va} {ref}.",
        "compare_head": "So sánh {metric}{scope} {ref}:",
        "series_head": "Số bài báo theo năm{scope} {ref}:",
        "series_line": "{year}: {count}",
        "series_share": "{year}: {count} ({share} trong {total})",
        "series_total": "Tổng cộng {total} bài báo.",
        "yearly_head": "Số bài báo mỗi năm{scope} {ref}:",
        "growth_head": "{total} tổ chức đủ điều kiện, xếp theo {measure} sau năm {cutoff}{scope} {ref}:",
        "growth_head_up": "{total} tổ chức tăng tỷ trọng bài báo sau năm {cutoff}{scope} {ref}:",
        "growth_share": "mức thay đổi tỷ trọng", "growth_count": "mức thay đổi số bài mỗi năm",
        "growth_line_new": "{name}: {post} sau {cutoff}, tỷ trọng {post_share}; không có bài nào đến hết {cutoff}, nên mức thay đổi {delta} điểm phần trăm coi tỷ trọng trước đó bằng không",
        "rel_COOCCURS_IN_PAPERS": "xuất hiện cùng bài báo", "rel_APPLIED_TO": "áp dụng cho", "rel_EVALUATED_ON": "đánh giá trên",
        "growth_line": "{name}: {post} sau {cutoff} so với {pre} trước đó, tỷ trọng {post_share} so với {pre_share} ({delta} điểm phần trăm)",
        "of": "{0} trên {1} bài",
        "growth_threshold": "Chỉ xếp hạng tổ chức có ít nhất {total} bài sau {cutoff}, trong đó {subject} bài thuộc chủ đề.",
        "none_qualify": "Không tổ chức nào đáp ứng điều kiện{scope} {ref}.",
        "trend_head": "{Group} xếp theo {metric}, gộp AAAI và IJCAI {ref}:",
        "trend_group": "Các {kind} {cls}", "rising": "đang tăng", "declining": "đang giảm", "emerging": "mới nổi", "all": "",
        "trend_line": "{name}: {first_share} số bài năm {first} và {last_share} năm {last} (tổng {total} bài)",
        "trend_one": "{name} ({kind}) thuộc nhóm {cls}: {first_share} số bài năm {first} và {last_share} năm {last}; tổng {total} bài {ref}.",
        "trend_caveat": "Đây là xu hướng trong hai chuỗi hội nghị, không phải toàn bộ lĩnh vực.",
        "nb_COLLABORATED_WITH": "{center} có bài báo chung với {total} tổ chức{scope} {ref}.",
        "nb_COAUTHORED_WITH": "{center} đã đồng tác giả với {total} nhà nghiên cứu{scope} {ref}.",
        "nb_COOCCURS_IN_PAPERS": "{total} {kind} xuất hiện cùng bài báo với {center}{scope} {ref}.",
        "nb_APPLIED_TO": "Theo các bài báo, {center} có quan hệ 'áp dụng cho' với {total} {kind}{scope} {ref}.",
        "nb_EVALUATED_ON": "Theo các bài báo, {center} có quan hệ 'đánh giá trên' với {total} {kind}{scope} {ref}.",
        "nb_AFFILIATED_ORG": "{total} nhà nghiên cứu đã ghi {center} là nơi công tác{scope} {ref}.",
        "nb_AFFILIATED_RES": "{center} đã ghi {total} tổ chức là nơi công tác{scope} {ref}.",
        "nb_generic": "{center} liên kết với {total} thực thể{scope} {ref}.",
        "nb_several": "{total} thực thể liên kết với {seeds} thực thể ban đầu{scope} {ref}.",
        "nb_most": "Những liên kết có nhiều bằng chứng nhất:",
        "support_shared": "{0} bài chung", "support_coauthored": "{0} bài đồng tác giả",
        "support_listed": "ghi trên {0} bài", "support_both": "{0} bài có cả hai",
        "support_generic": "{0} bài làm bằng chứng",
        "path_direct": "{a} và {b} liên kết trực tiếp {ref}:",
        "path_hops": "Đường liên kết ngắn nhất tìm được giữa {a} và {b} gồm {n} bước {ref}:",
        "path_note": "Có thể còn đường khác cùng độ dài.",
        "no_path": "Không tìm thấy liên kết giữa hai bên trong giới hạn tìm kiếm {ref}.",
        "p_AFFILIATED_WITH": "{s} ghi {t} là nơi công tác{n}",
        "p_AFFILIATED_WITH_n": " (trên {0} bài)",
        "p_AUTHORED": "{s} là tác giả bài '{t}'",
        "p_COLLABORATED_WITH": "{s} và {t} có bài viết chung{n}",
        "p_COAUTHORED_WITH": "{s} và {t} đồng tác giả{n}",
        "p_count_n": " ({0} bài)",
        "p_CITES": "bài '{s}' trích dẫn '{t}'",
        "p_USES_METHOD": "bài '{s}' dùng phương pháp {t}",
        "p_ADDRESSES_TASK": "bài '{s}' giải bài toán {t}",
        "p_USES_DATASET": "bài '{s}' dùng bộ dữ liệu {t}",
        "p_HAS_TOPIC": "bài '{s}' có chủ đề {t}",
        "p_PUBLISHED_IN": "bài '{s}' đăng tại {t}",
        "p_generic": "{s} liên kết với {t} ({rel})",
        "entity": "{name} có trong đồ thị ({label}) với {count} bài báo {ref}.",
        "start_ranked": "{name} đứng đầu các {kind} theo {metric} ({value}) {ref}.",
        "start_set": "Kết quả dưới đây chỉ xét {total} {kind} liên kết với {center} {ref}.",
        "entities": "thực thể",
        "failed": "Một phần câu hỏi chưa trả lời được: {note}",
        "nothing": "Không có kết quả: {note}",
        "affiliation_basis": "Một bài chỉ tính cho tổ chức khi có tác giả ghi tổ chức đó trên chính bài ấy.",
    },
}

#: Notes of failed steps that are common enough to give in Vietnamese.
_NOTE_VI = (
    ("Nothing in the graph is named", "Không có thực thể nào mang tên này trong đồ thị"),
    ("Not run:", "Bước này không chạy vì bước trước không có kết quả"),
    ("This query failed to run", "Truy vấn gặp lỗi khi chạy"),
    ("No papers match", "Không có bài báo nào phù hợp"),
)


class _Writer:
    def __init__(self, language: str, names: dict[str, str]) -> None:
        self.language = language if language in _TEXT else "en"
        self.text = _TEXT[self.language]
        self.names = names

    def t(self, key: str, **values: Any) -> str:
        return self.text[key].format(**values)

    def number(self, value: Any, decimals: int = 0) -> str:
        if value is None:
            return "—"
        shown = f"{value:,.{decimals}f}" if decimals else f"{int(round(value)):,}"
        if self.language == "vi":
            shown = shown.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")
        return shown

    def percent(self, value: Any, signed: bool = False) -> str:
        if value is None:
            return "—"
        shown = self.number(abs(value) * 100, 1) if value else self.number(0, 1)
        sign = "-" if value < 0 else ("+" if signed and value > 0 else "")
        return f"{sign}{shown}%"

    def points(self, value: float) -> str:
        sign = "-" if value < 0 else "+"
        return f"{sign}{self.number(abs(value) * 100, 1)}"

    def value(self, metric: str, value: Any) -> str:
        if value is None:
            return "—"
        if metric in ("paper_count", "citations", "degree", "in_corpus_citations", "total_papers", "recent_window_papers"):
            return self.number(value)
        if metric == "share":
            return self.percent(value)
        if metric in ("lift", "rca"):
            return self.text["times"].format(self.number(value, 2))
        if abs(value) >= 1000:
            return self.number(value)
        return self.number(value, 4)

    def metric(self, key: str | None) -> str:
        return self.text.get(f"m_{key}", str(key or "").replace("_", " "))

    def join(self, items: list[str]) -> str:
        if len(items) <= 1:
            return "".join(items)
        return f"{', '.join(items[:-1])} {self.text['and']} {items[-1]}"

    def name(self, node_id: str) -> str:
        return self.names.get(node_id, node_id)

    def scope(self, args: dict[str, Any], exclude: str | None = None) -> str:
        """The step's restrictions as a phrase that follows a noun."""
        filters = dict(args.get("filters") or {})
        # entity_ids of a kind other than the grouped one restrict the papers counted.
        entity_ids = args.get("entity_ids")
        entity_ids = [entity_ids] if isinstance(entity_ids, str) else list(entity_ids or [])
        restricting: dict[str, list[str]] = {}
        for entity_id in entity_ids:
            kind = str(entity_id).split(":", 1)[0]
            if kind not in ("paper", exclude):
                restricting.setdefault("venue" if kind == "venue" else f"{kind}_id", []).append(str(entity_id))
        for key, ids in restricting.items():
            filters.setdefault(key, ids)
        parts: list[str] = []
        for kind in ("method", "task", "dataset", "topic", "organization", "researcher"):
            value = filters.get(f"{kind}_id")
            if not value or kind == exclude:
                continue
            values = value if isinstance(value, list) else [value]
            if len(values) <= 3:
                parts.append(self.text[f"scope_{kind}"].format(self.join([self.name(str(v)) for v in values])))
        venue = filters.get("venue")
        if venue:
            venue = venue[0] if isinstance(venue, list) else venue
            parts.append(self.text["scope_venue"].format(str(venue).removeprefix("venue:").upper()))
        if filters.get("query_text"):
            parts.append(self.text["scope_text"].format(filters["query_text"]))
        lo, hi = filters.get("year_min", filters.get("year")), filters.get("year_max", filters.get("year"))
        if lo is not None and lo == hi:
            parts.append(self.text["scope_year"].format(lo))
        elif lo is not None and hi is not None:
            parts.append(self.text["scope_years"].format(lo, hi))
        elif lo is not None:
            parts.append(self.text["scope_since"].format(lo))
        elif hi is not None:
            parts.append(self.text["scope_until"].format(hi))
        return (" " + ", ".join(parts)) if parts else ""

    def note(self, note: str) -> str:
        if self.language == "vi":
            for start, translated in _NOTE_VI:
                if note.startswith(start):
                    return f"{translated}."
        return note


def _row_name(row: dict[str, Any]) -> str:
    for key in ("label_name", "name", "entity_name", "neighbor_name", "label", "title"):
        value = row.get(key)
        if isinstance(value, str) and value:
            return value
    return str(row.get("group_key") or row.get("id") or "")


def _ranked_name(row: dict[str, Any]) -> str:
    # Aggregate rows name the entity in ``label``; rank rows use ``label`` for the entity type.
    if "group_key" in row and row.get("label"):
        return str(row["label"])
    return str(row.get("name") or row.get("entity_name") or row.get("label") or "")


def _kind_of(step: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    """The plural noun for the entities a ranking ranks."""
    by = str((step.get("args") or {}).get("by") or "")
    if by == "organization_year":
        by = "organization"
    if by:
        return by + "s"
    first = str(rows[0].get("id") or rows[0].get("group_key") or rows[0].get("entity_id") or "") if rows else ""
    kind = first.split(":", 1)[0]
    return kind + "s" if kind else "papers"


def _list(lines: list[tuple[int | None, str]]) -> list[str]:
    return [f"{rank}. {line}" if rank is not None else f"- {line}" for rank, line in lines]


def _ranking(w: _Writer, step: dict[str, Any], ref: str, question_wants_one: bool) -> list[str]:
    rows = step.get("rows") or []
    args = step.get("args") or {}
    metric = step.get("metric") or "paper_count"
    if metric in ("share_delta", "count_delta_per_year"):
        return _growth(w, step, ref)
    kind_key = _kind_of(step, rows)
    kind = w.text.get(kind_key, kind_key)
    by = str(args.get("by") or "")
    scope = w.scope(args, exclude=by or None)
    out: list[str] = []
    network_measure = metric in ("pagerank", "betweenness", "eigenvector", "degree", "strength") or step.get("source_kind") in (
        "precomputed_analysis_v2", "on_demand_ppr", "rca_fallback_group_interest",
    )

    def value_of(row: dict[str, Any]) -> str:
        shown = w.value(metric, row.get(metric))
        if metric in ("lift", "rca", "ppr_score") and row.get("subject_papers") is not None:
            shown += f" ({w.t('on_subject', k=w.number(row['subject_papers']), n=w.number(row.get('total_papers')))})"
        elif metric == "share" and row.get("denominator"):
            shown += f" ({w.text['of'].format(w.number(row['paper_count']), w.number(row['denominator']))})"
        return shown

    following = step.get("context_rows") or []
    if len(rows) == 1 or (question_wants_one and rows):
        leader = rows[0]
        others = [*rows[1:], *following]
        tied = [r for r in others if r.get(metric) == leader.get(metric)]
        if tied:
            names = w.join([f"**{_ranked_name(r)}**" for r in [leader, *tied]])
            out.append(w.t("tied", names=names, metric=w.metric(metric), scope=scope, value=value_of(leader), ref=ref))
        else:
            key = "leader" if metric in ("paper_count", "citations") else "leader_other"
            out.append(w.t(key, name=_ranked_name(leader), metric=w.metric(metric), scope=scope, value=value_of(leader), ref=ref))
        rest = [r for r in others if r not in tied][:2]
        if rest:
            out.append(w.t("runners", items=w.join([f"{_ranked_name(r)} ({w.value(metric, r.get(metric))})" for r in rest])))
        return out

    shown = rows[:LIST_SIZE]
    if network_measure and not by:
        network = str(args.get("network") or "N1")
        if args.get("scope"):
            subject = w.name(str(args["scope"]))
            out.append(w.t("special_head", metric=w.metric(metric), subject=subject, ref=ref))
        else:
            out.append(w.t("network_head", metric=w.metric(metric), network=w.text.get(network, network), ref=ref))
    else:
        ranked_by = w.text.get(f"by_{metric}") or w.metric(metric)
        out.append(w.t("ranking_head", n=len(shown), kind=kind, metric=ranked_by, scope=scope, ref=ref))
    out += _list([(r.get("rank") or i, f"{_ranked_name(r)}: {value_of(r)}") for i, r in enumerate(shown, 1)])
    total = step.get("total_count")
    if total and total > len(shown) and not network_measure:
        out.append(w.t("ranking_total", total=w.number(total), kind=kind, shown=w.number(len(rows))))
    next_rows = [*rows[LIST_SIZE:], *following]
    if next_rows and next_rows[0].get(metric) == shown[-1].get(metric):
        out.append(w.text["tie_cut"])
    return out


def _growth(w: _Writer, step: dict[str, Any], ref: str) -> list[str]:
    rows = step.get("rows") or []
    args = step.get("args") or {}
    filters = args.get("filters") or {}
    cutoff = int(filters.get("after_year", 2022))
    scope = w.scope({"filters": {k: v for k, v in filters.items() if k not in ("year_min", "year_max")}})
    total = w.number(step.get("total_count") or len(rows))
    if filters.get("only_increased") and step.get("metric") == "share_delta":
        out = [w.t("growth_head_up", total=total, cutoff=cutoff, scope=scope, ref=ref)]
    else:
        measure = w.text["growth_share" if step.get("metric") == "share_delta" else "growth_count"]
        out = [w.t("growth_head", total=total, measure=measure, cutoff=cutoff, scope=scope, ref=ref)]
    lines = []
    for position, r in enumerate(rows[:LIST_SIZE], 1):
        had_papers = bool(r.get(f"pre_le_{cutoff}_total_papers"))
        lines.append((position, w.t(
            "growth_line" if had_papers else "growth_line_new", name=r.get("entity_name"), cutoff=cutoff,
            post=w.text["of"].format(w.number(r[f"post_gt_{cutoff}_subject_papers"]), w.number(r[f"post_gt_{cutoff}_total_papers"])),
            pre=w.text["of"].format(w.number(r[f"pre_le_{cutoff}_subject_papers"]), w.number(r[f"pre_le_{cutoff}_total_papers"])),
            post_share=w.percent(r[f"post_gt_{cutoff}_share"]), pre_share=w.percent(r[f"pre_le_{cutoff}_share"]),
            delta=w.points(r["share_delta"]),
        )))
    out += _list(lines)
    note = str(step.get("note") or "")
    marker = "threshold: post_total >= "
    if marker in note:
        numbers = note.split(marker, 1)[1].split(")", 1)[0].replace("post_subject >= ", "").split(", ")
        if len(numbers) == 2:
            out.append(w.t("growth_threshold", total=numbers[0], cutoff=cutoff, subject=numbers[1]))
    return out


def _comparison(w: _Writer, step: dict[str, Any], ref: str) -> list[str]:
    rows = step.get("rows") or []
    args = step.get("args") or {}
    metric = step.get("metric") or "paper_count"
    by = str(args.get("by") or "")
    scope = w.scope(args, exclude=by or None)
    if len(rows) == 1:
        only = rows[0]
        return [w.t("one_entity", name=_ranked_name(only), metric=w.metric(metric), scope=scope,
                    value=w.value(metric, only.get(metric)), ref=ref)]
    if len(rows) == 2:
        a, b = rows
        values = {"va": w.value(metric, a.get(metric)), "vb": w.value(metric, b.get(metric))}
        key = "compare_equal" if a.get(metric) == b.get(metric) else "compare_two"
        return [w.t(key, a=_ranked_name(a), b=_ranked_name(b), metric=w.metric(metric), scope=scope, ref=ref, **values)]
    metric_name = w.metric(metric)
    head = w.t("compare_head", Metric=metric_name[:1].upper() + metric_name[1:], metric=metric_name, scope=scope, ref=ref)
    return [head, *_list([(r.get("rank"), f"{_ranked_name(r)}: {w.value(metric, r.get(metric))}") for r in rows[:LIST_SIZE]])]


def _series(w: _Writer, step: dict[str, Any], ref: str) -> list[str]:
    rows = step.get("rows") or []
    args = step.get("args") or {}
    if rows and "entity_id" in rows[0]:
        out = [w.t("yearly_head", scope=w.scope(args, exclude="organization"), ref=ref)]
        grouped: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            grouped.setdefault(str(r["entity_name"]), []).append(r)
        for name, years in grouped.items():
            shown = "; ".join(w.t("series_line", year=r["year"], count=w.number(r["paper_count"])) for r in years)
            out.append(f"- {name}: {shown}")
        return out
    out = [w.t("series_head", scope=w.scope(args), ref=ref)]
    for r in rows:
        if r.get("share") is not None:
            out.append("- " + w.t("series_share", year=r["label"], count=w.number(r["paper_count"]),
                                  share=w.percent(r["share"]), total=w.number(r.get("denominator"))))
        else:
            out.append("- " + w.t("series_line", year=r["label"], count=w.number(r["paper_count"])))
    out.append(w.t("series_total", total=w.number(step.get("population_papers") or sum(r["paper_count"] for r in rows))))
    return out


def _papers(w: _Writer, step: dict[str, Any], ref: str, counting: bool) -> list[str]:
    rows = step.get("rows") or []
    args = step.get("args") or {}
    total = step.get("total_count")
    total = len(rows) if total is None else total
    scope = w.scope(args)
    if not (args.get("filters") or {}):
        out = [w.t("count_all", total=w.number(total), ref=ref)]
    else:
        one = total == 1
        word = w.text["paper" if one else "papers"]
        out = [w.t("count", total=w.number(total), papers_word=word, scope=scope, ref=ref)]
    if counting:
        return out
    out.append(w.text["papers_recent" if args.get("sort") == "recent" else "papers_cited"])
    listed = rows[: min(LIST_SIZE, max(LISTED_PAPERS, min(int(args.get("limit") or LISTED_PAPERS), LIST_SIZE)))]
    for r in listed:
        count = int(r.get("in_citations") or 0)
        cited = w.text["cited_one"] if count == 1 else w.text["cited"].format(w.number(count))
        venue = str(r.get("venue_id") or "").removeprefix("venue:").upper()
        out.append("- " + w.t("paper_line", title=r.get("title"), venue=venue, year=r.get("year"), cited=cited, pid=r.get("id")))
    if len(rows) > len(listed):
        out.append(w.t("more_in_table", shown=w.number(len(rows))))
    return out


_SUPPORT = {
    "COLLABORATED_WITH": "support_shared", "COAUTHORED_WITH": "support_coauthored",
    "AFFILIATED_WITH": "support_listed", "COOCCURS_IN_PAPERS": "support_both",
}


def _neighborhood(w: _Writer, step: dict[str, Any], ref: str) -> list[str]:
    rows = step.get("rows") or []
    args = step.get("args") or {}
    total = step.get("total_count") or len(rows)
    relations = {r["relation"] for r in rows}
    relation = next(iter(relations)) if len(relations) == 1 else None
    seeds = args.get("node_id")
    seeds = seeds if isinstance(seeds, list) else [seeds]
    filters = {k: v for k, v in (args.get("filters") or {}).items()
               if k in ("method_id", "task_id", "dataset_id", "topic_id", "venue", "year_min", "year_max", "year")}
    scope = w.scope({"filters": filters})
    neighbor_kinds = {r.get("neighbor_label") for r in rows}
    kind_label = next(iter(neighbor_kinds)) if len(neighbor_kinds) == 1 else None
    kind = w.text.get(kind_label or "", w.text["entities"])
    values = {"total": w.number(total), "scope": scope, "ref": ref, "kind": kind}
    seed_count = args.get("node_id_count") or len(seeds)
    if seed_count > 1:
        out = [w.t("nb_several", seeds=w.number(seed_count), **values)]
    else:
        center = w.name(str(seeds[0]))
        if relation == "AFFILIATED_WITH":
            key = "nb_AFFILIATED_ORG" if str(seeds[0]).startswith("organization:") else "nb_AFFILIATED_RES"
        else:
            key = f"nb_{relation}" if relation and f"nb_{relation}" in w.text else "nb_generic"
        out = [w.t(key, center=center, **values)]
    if rows:
        out.append(w.text["nb_most"])
        for r in rows[: min(LIST_SIZE, int(args.get("limit") or LIST_SIZE))]:
            line = str(r.get("neighbor_name"))
            if relation is None:
                line += f" ({w.text.get('rel_' + r['relation']) or r['relation'].replace('_', ' ').lower()})"
            if r.get("support_count") is not None:
                line += ": " + w.text[_SUPPORT.get(r["relation"], "support_generic")].format(w.number(r["support_count"]))
            out.append(f"- {line}")
    return out


def _path(w: _Writer, step: dict[str, Any], ref: str) -> list[str]:
    edges = step.get("rows") or []
    args = step.get("args") or {}
    start, end = w.name(str(args.get("source_id"))), w.name(str(args.get("target_id")))
    key = "path_direct" if len(edges) == 1 else "path_hops"
    out = [w.t(key, a=start, b=end, n=len(edges), ref=ref)]
    for e in edges:
        relation = e.get("relation")
        support = e.get("support_count")
        extra = ""
        if support is not None and relation == "AFFILIATED_WITH":
            extra = w.text["p_AFFILIATED_WITH_n"].format(w.number(support))
        elif support is not None and relation in ("COLLABORATED_WITH", "COAUTHORED_WITH"):
            extra = w.text["p_count_n"].format(w.number(support))
        template = f"p_{relation}" if f"p_{relation}" in w.text else "p_generic"
        sentence = w.t(template, s=e.get("source_name") or w.name(str(e.get("source"))),
                       t=e.get("target_name") or w.name(str(e.get("target"))), n=extra, rel=str(relation))
        out.append(f"- {sentence}")
    if len(edges) > 1:
        out.append(w.text["path_note"])
    return out


def _trend(w: _Writer, step: dict[str, Any], ref: str) -> list[str]:
    rows = step.get("rows") or []
    args = step.get("args") or {}

    def span(r: dict[str, Any]) -> dict[str, str]:
        years = sorted(r.get("share_by_year") or {})
        first, last = (years[0], years[-1]) if years else ("2021", "2025")
        return {
            "first": first, "last": last,
            "first_share": w.percent((r.get("share_by_year") or {}).get(first)),
            "last_share": w.percent((r.get("share_by_year") or {}).get(last)),
        }

    if "trend_class" not in args:
        out = [
            w.t("trend_one", name=r["name"], kind=w.text.get(str(r.get("kind", "")).lower(), r.get("kind")),
                cls=w.text.get(str(r.get("class")), r.get("class")), total=w.number(r["total_papers"]), ref=ref, **span(r))
            for r in rows[:3]
        ]
    else:
        wanted = str(args.get("subject_or_kind") or "").lower().rstrip("s")
        kind = w.text.get(wanted + "s", wanted + "s")
        cls = w.text.get(str(args.get("trend_class") or "all"), str(args.get("trend_class")))
        group = " ".join(w.t("trend_group", cls=cls, kind=kind).split())
        out = [w.t("trend_head", Group=group[:1].upper() + group[1:], metric=w.metric(step.get("metric")), ref=ref)]
        out += _list([
            (r.get("rank"), w.t("trend_line", name=r["name"], total=w.number(r["total_papers"]), **span(r)))
            for r in rows[:LIST_SIZE]
        ])
    out.append(w.text["trend_caveat"])
    return out


def answer_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The steps whose results are the answer: those that worked and fed no later working step."""
    worked = [s for s in steps if s.get("status", "ok") == "ok" and not s.get("empty")]
    used = {k for s in worked for k in s.get("depends_on") or []}
    finals = [s for s in worked if s.get("step") not in used and s.get("result_kind") != "entity"]
    return finals or [s for s in worked if s.get("result_kind") != "entity"][-1:] or worked[-1:]


def _wants_one(parsed: dict[str, Any]) -> bool:
    return parsed.get("top_n") == 1


def _empty_lines(w: _Writer, step: dict[str, Any], ref: str) -> list[str]:
    args = step.get("args") or {}
    note = str(step.get("note") or "")
    kind = step.get("result_kind")
    if kind == "path":
        return [w.t("no_path", ref=ref)]
    if kind in ("paper_list", "ranking", "series", "comparison") and (step.get("total_count") in (0, None) or "No papers match" in note):
        if (step.get("args") or {}).get("by") == "organization_year" or "share growth" in note:
            return [w.t("none_qualify", scope=w.scope(args), ref=ref)]
        if step.get("source_kind") != "unavailable":
            out = [w.t("no_papers", scope=w.scope(args), ref=ref)]
            if "corpus covers" in note:
                out.append(w.text["coverage"])
            return out
    return [w.t("nothing", note=w.note(note))]


def compose_from_results(
    steps: list[dict[str, Any]],
    parsed: dict[str, Any],
    *,
    names: dict[str, str],
    language: str | None = None,
) -> str | None:
    """The answer to a multi-step plan, written from its rows; None when it needs the model."""
    w = _Writer(language or parsed.get("language") or "en", names)
    worked = [s for s in steps if s.get("status", "ok") == "ok" and not s.get("empty")]
    finals = answer_steps(steps) if worked else []
    if any(s.get("result_kind") not in _FORMATTED | {"entity"} for s in finals):
        return None

    lines: list[str] = []
    counting = parsed.get("intent") == "count"
    final_numbers = {s.get("step") for s in finals}
    for step in finals:
        # How the starting set of this result was found.
        for number in step.get("depends_on") or []:
            earlier = next((s for s in worked if s.get("step") == number and number not in final_numbers), None)
            if earlier is None or not earlier.get("rows"):
                continue
            if earlier.get("result_kind") == "ranking" and len(earlier["rows"]) == 1:
                metric = earlier.get("metric") or "paper_count"
                top = earlier["rows"][0]
                kind_key = _kind_of(earlier, earlier["rows"])
                lines.append(w.t("start_ranked", name=_ranked_name(top), kind=w.text.get(kind_key, kind_key),
                                 metric=w.metric(metric), value=w.value(metric, top.get(metric)), ref=f"[step {number}]"))
            elif earlier.get("result_kind") == "neighborhood":
                seeds = (earlier.get("args") or {}).get("node_id")
                seed = seeds[0] if isinstance(seeds, list) else seeds
                linked_kinds = {r.get("neighbor_label") for r in earlier["rows"]}
                linked_kind = w.text.get(str(next(iter(linked_kinds))), w.text["entities"]) if len(linked_kinds) == 1 else w.text["entities"]
                lines.append(w.t("start_set", total=w.number(earlier.get("total_count") or len(earlier["rows"])),
                                 kind=linked_kind, center=w.name(str(seed)), ref=f"[step {number}]"))
        ref = f"[step {step.get('step')}]"
        kind = step.get("result_kind")
        if kind == "ranking":
            lines += _ranking(w, step, ref, _wants_one(parsed))
        elif kind == "comparison":
            lines += _comparison(w, step, ref)
        elif kind == "series":
            lines += _series(w, step, ref)
        elif kind == "paper_list":
            lines += _papers(w, step, ref, counting)
        elif kind == "neighborhood":
            lines += _neighborhood(w, step, ref)
        elif kind == "path":
            lines += _path(w, step, ref)
        elif kind == "trend":
            lines += _trend(w, step, ref)
        else:
            lines += [
                w.t("entity", name=r.get("name"), label=r.get("label"), count=w.number(r.get("paper_count") or 0), ref=ref)
                for r in (step.get("rows") or [])[:3]
            ]

    failed = [s for s in steps if s.get("status", "ok") != "ok"]
    if not finals:
        # Nothing was found: say what the first step that fell short established.
        first = next((s for s in failed if s.get("status") != "skipped"), failed[0] if failed else None)
        if first is None:
            return None
        if first.get("status") == "empty":
            return "\n".join(_empty_lines(w, first, f"[step {first.get('step')}]"))
        return w.t("nothing", note=w.note(str(first.get("note") or "")))
    for step in failed:
        if step.get("status") == "skipped":
            continue
        if step.get("status") == "empty":
            lines += _empty_lines(w, step, f"[step {step.get('step')}]")
        else:
            lines.append(w.t("failed", note=w.note(str(step.get("note") or ""))))

    if any(s.get("basis") == "paper_affiliation" and s.get("result_kind") in ("ranking", "comparison", "series") for s in finals):
        lines.append(w.text["affiliation_basis"])
    for step in finals:
        for caveat in step.get("caveats") or []:
            if "different measure" in caveat and w.language == "en":
                lines.append(caveat)
    return "\n".join(lines)
