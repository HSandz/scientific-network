"""Link mention spans against graph names, surfaces and abbreviations before planning."""
from __future__ import annotations

from collections import defaultdict
import re
from typing import Any

from scientific_network.rag.tools import _stem_variants, name_acronym

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_STOPWORDS = frozenset({
    "a", "an", "and", "are", "by", "did", "do", "does", "for", "from", "how", "in",
    "is", "it", "of", "on", "or", "the", "this", "to", "was", "what", "which", "who",
    "with", "papers", "paper", "research", "models", "model", "methods", "method",
    "about", "am", "as", "at", "be", "been", "can", "could", "had", "has", "have",
    "he", "her", "him", "his", "its", "may", "might", "me", "my", "our", "she", "so", "than",
    "that", "their", "them", "then", "there", "they", "these", "those", "us", "we", "were",
    "when", "where", "why", "will", "would", "you", "your",
    "most", "more", "much", "many", "tell", "find", "show", "year", "years", "organization",
    "organizations", "researchers", "topics", "datasets", "tasks",
})
_ACRONYM_LABELS = {"Organization", "Method", "Task", "Dataset"}
SUBJECT_LABELS = frozenset({"Method", "Task", "Dataset", "Topic"})


def linked_subject_ids(hits: list[dict[str, Any]]) -> tuple[str, ...]:
    """Keep the top subject candidate for each span, in linker order."""
    return tuple(dict.fromkeys(
        candidate["id"] for hit in hits
        if (candidate := next((row for row in hit["candidates"] if row["label"] in SUBJECT_LABELS), None))
    ))


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(_TOKEN.findall(text.casefold()))


class MentionIndex:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.lookup: dict[tuple[str, ...], dict[str, dict[str, Any]]] = defaultdict(dict)
        self.acronyms: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        for row in rows:
            name = row["name"]
            spellings = [name, row.get("key") or "", *(row.get("surfaces") or [])]
            if "(" in name and name.endswith(")"):
                spellings.append(name.split("(", 1)[0].strip())
            if row["label"] == "Venue":
                spellings.append(row["id"].split(":", 1)[-1])
            if row["label"] in _ACRONYM_LABELS:
                acronym = name_acronym(name)
                if 2 <= len(acronym) <= 6:
                    self.acronyms[acronym][row["id"]] = row
                    self.acronyms[acronym + "s"][row["id"]] = row
            for surface in spellings:
                tokens = _tokens(surface)
                if 1 <= len(tokens) <= 6:
                    self.lookup[tokens][row["id"]] = row

    def search(self, text: str, limit: int = 8) -> list[dict[str, Any]]:
        words = list(_TOKEN.finditer(text[:1500]))
        hits: list[dict[str, Any]] = []
        used_positions: set[int] = set()
        used_mentions: set[tuple[str, ...]] = set()
        for length in range(min(6, len(words)), 0, -1):
            for start in range(len(words) - length + 1):
                positions = set(range(start, start + length))
                if positions & used_positions:
                    continue
                mention = text[words[start].start():words[start + length - 1].end()]
                key = _tokens(mention)
                if key in used_mentions or (length == 1 and (key[0] in _STOPWORDS or len(key[0]) <= 1)):
                    continue
                variants = {key, *map(_tokens, _stem_variants(mention))}
                rows = {entity_id: row for variant in variants for entity_id, row in self.lookup.get(variant, {}).items()}
                rows.update(self.acronyms.get(mention, {}))
                # Plain single words can name a subject or be ordinary language. Leave those to explicit lookup.
                if length == 1 and mention.islower():
                    rows = {entity_id: row for entity_id, row in rows.items() if row["label"] not in {"Method", "Task", "Dataset", "Topic"}}
                if not rows:
                    continue
                candidates = sorted(
                    rows.values(), key=lambda row: (-int(row.get("paper_count") or 0), row["id"]),
                )
                exact_people = [
                    row for row in candidates if row["label"] == "Researcher" and _tokens(row["name"]) == key
                ]
                # Keep same-name researchers side by side. Their stable graph IDs stay distinct.
                visible = exact_people if len(exact_people) > 1 else candidates
                hits.append({"text": mention, "candidates": visible[:5], "ambiguous": len(exact_people) > 1})
                used_positions.update(positions)
                used_mentions.add(key)
                if len(hits) == limit:
                    return hits
        return hits
