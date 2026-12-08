"""Shared helpers for offline and live retrieval evaluation scripts."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator


def jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as source:
        yield from (json.loads(line) for line in source if line.strip())


def write_json(path: Path, value: Any, *, indent: int = 2, overwrite: bool = False) -> None:
    mode = "w" if overwrite else "x"
    with path.open(mode, encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=indent)
        stream.write("\n")


def distinct_papers(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    papers: dict[str, dict[str, Any]] = {}
    for row in records:
        papers.setdefault(row["metadata"]["paper_id"], row)
        if len(papers) == limit:
            break
    return list(papers.values())


def top_papers(records: list[dict[str, Any]], k: int = 10) -> list[str]:
    return [row["metadata"]["paper_id"] for row in distinct_papers(records, k)]


def search_v1_candidates(v1_store: Any, vector: Any, *, top_k: int = 80, min_papers: int = 10) -> list[dict[str, Any]]:
    candidates = v1_store.search("abstract_chunk", vector, top_k=top_k)
    if len(distinct_papers(candidates, min_papers)) < min_papers and len(candidates) == top_k:
        candidates = v1_store.search("abstract_chunk", vector, top_k=12_000)
    return candidates


def encode_query(model: Any, query: str) -> Any:
    return model.encode([query], normalize_embeddings=True, show_progress_bar=False)[0]


def load_abstract_ids(texts_path: Path) -> set[str]:
    return {r["id"] for r in jsonl(texts_path) if r["text"].partition("\n")[2].strip()}
