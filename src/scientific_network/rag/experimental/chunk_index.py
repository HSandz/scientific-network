"""Versioned abstract windows and their local dense and lexical indexes."""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
from hashlib import file_digest
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic

import numpy as np
import yaml


PAPER_RELATIONS = {"USES_METHOD", "ADDRESSES_TASK", "USES_DATASET", "HAS_TOPIC"}
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_ABBREVIATION = re.compile(r"\b(?:[A-Za-z]|e\.g|i\.e|et al|Fig|Eq|Sec|Dr|Prof|vs)\.$", re.I)
_WORDS = re.compile(r"[^\W_]+", re.UNICODE)

_SCHEMA = """
CREATE TABLE papers (id TEXT PRIMARY KEY, year INTEGER NOT NULL, venue_id TEXT NOT NULL,
                     entity_ids TEXT NOT NULL);
CREATE TABLE chunks (id INTEGER PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers(id),
                     sentence_start INTEGER NOT NULL, text TEXT NOT NULL);
CREATE INDEX chunks_by_paper ON chunks(paper_id);
CREATE VIRTUAL TABLE chunks_fts USING fts5(text, content='chunks', content_rowid='id');
"""


def load_config(path: Path) -> dict:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    if cfg["version"] != "rag-v2" or not re.fullmatch(r"[\da-f]{40}", cfg["embeddings"]["revision"]):
        raise ValueError("rag-v2 requires a pinned 40-character embedding revision")
    return cfg


def load_embedder(cfg: dict, device: str = "cpu"):
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(
        cfg["model_name"], revision=cfg["revision"], local_files_only=True, device=device,
    )
    if model.get_sentence_embedding_dimension() != cfg["dimension"]:
        raise ValueError("cached embedding dimension differs from the rag-v2 config")
    return model


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def abstract_windows(abstract: str) -> list[str]:
    """Slide three sentences at stride one. Keep shorter abstracts intact."""
    sentences: list[str] = []
    pending = ""
    for piece in _SENTENCE.split(" ".join(abstract.split())):
        pending = f"{pending} {piece}".strip()
        if pending and not _ABBREVIATION.search(pending):
            sentences.append(pending)
            pending = ""
    if pending:
        sentences.append(pending)
    if not sentences:
        return []
    return [" ".join(sentences[i:i + 3]) for i in range(max(1, len(sentences) - 2))]


def paper_links(graph: dict) -> dict[str, set[str]]:
    links: dict[str, set[str]] = defaultdict(set)
    for edge in graph["edges"]:
        if edge["relation"] in PAPER_RELATIONS and edge.get("validation_status", "accepted") == "accepted":
            links[edge["source_id"]].add(edge["target_id"])
    return links


def write_chunks(path: Path, papers: list[tuple], chunks: list[tuple]) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(_SCHEMA)
        db.executemany("INSERT INTO papers VALUES (?, ?, ?, ?)", papers)
        db.executemany("INSERT INTO chunks(paper_id, sentence_start, text) VALUES (?, ?, ?)", chunks)
        db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')")


def build_chunk_index(config: Path, texts: Path, graph_path: Path, out: Path, *, device: str = "cpu") -> dict:
    started = monotonic()
    if out.exists() or out.is_symlink():
        raise FileExistsError(f"output already exists: {out}")
    cfg = load_config(config)
    embedding = cfg["embeddings"]
    model = load_embedder(embedding, device)
    sources = {name: {"path": str(path), "sha256": digest(path)}
               for name, path in (("config", config), ("texts", texts), ("graph", graph_path))}
    graph = json.loads(graph_path.read_bytes())
    graph_version = graph["graph_version"]
    links = paper_links(graph)
    del graph
    papers: list[tuple] = []
    chunks: list[tuple] = []
    by_year: dict[int, Counter] = defaultdict(Counter)
    seen: set[str] = set()
    with texts.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            pid, year = row["id"], row["year"]
            if pid in seen:
                raise ValueError(f"duplicate paper in texts: {pid}")
            seen.add(pid)
            by_year[year]["papers"] += 1
            title, _, abstract = row["text"].partition("\n")
            windows = abstract_windows(abstract)
            if not windows:
                continue
            papers.append((pid, year, row["venue_id"], json.dumps(sorted(links.get(pid, ())))))
            chunks.extend((pid, start, f"{title.strip()}\n{window}") for start, window in enumerate(windows))
            by_year[year].update(abstract_papers=1, covered_papers=1, chunks=len(windows))
    if not chunks:
        raise ValueError("no abstracts in source")

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".rag-v2-", dir=out.parent) as temp:
        stage = Path(temp) / "index"
        stage.mkdir()
        write_chunks(stage / "chunks.sqlite", papers, chunks)
        vectors = np.lib.format.open_memmap(
            stage / "vectors.npy", mode="w+", dtype=np.float16, shape=(len(chunks), embedding["dimension"]),
        )
        batch = embedding["batch_size"]
        for start in range(0, len(chunks), batch * 8):
            batch_text = [row[2] for row in chunks[start:start + batch * 8]]
            encoded = model.encode(batch_text, batch_size=batch, normalize_embeddings=True, show_progress_bar=False)
            if not np.isfinite(encoded).all() or np.any(np.linalg.norm(encoded, axis=1) == 0):
                raise ValueError("invalid abstract embedding")
            vectors[start:start + len(batch_text)] = encoded
        vectors.flush()
        del vectors
        files = {p.name: {"bytes": p.stat().st_size, "sha256": digest(p)} for p in stage.iterdir()}
        manifest = {
            "version": cfg["version"], "graph_version": graph_version, "embedding": embedding,
            "sources": sources, "files": files, "vector_dtype": "float16", "build_device": device,
            "chunk_count": len(chunks), "source_papers": len(seen), "papers_with_abstract": len(papers),
            "covered_papers": len(papers), "paper_coverage": 1.0,
            "years": {year: dict(counts, paper_share=counts["papers"] / len(seen),
                                chunk_share=counts["chunks"] / len(chunks))
                      for year, counts in sorted(by_year.items())},
            "artifact_bytes": sum(f["bytes"] for f in files.values()),
            "build_seconds": round(monotonic() - started, 3),
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        stage.rename(out)
    return manifest


def reciprocal_ranks(*rankings: list[int], k: int = 60) -> dict[int, float]:
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (k + rank)
    return dict(scores)


def diverse_indices(relevance: np.ndarray, similarities: np.ndarray, papers: list[str], limit: int, *,
                    weight: float, paper_cap: int, keep: int = 0) -> list[int]:
    selected = list(range(keep))
    counts = Counter(papers[:keep])
    available = np.ones(len(papers), dtype=bool)
    available[:keep] = False
    available &= np.asarray([counts[paper] < paper_cap for paper in papers], dtype=bool)
    redundancy = np.maximum(0, similarities[:keep].max(axis=0)) if keep else np.zeros(len(papers))
    # Initial selection follows relevance. Subsequent selections penalize maximum cosine overlap.
    while len(selected) < limit and available.any():
        score = np.where(available, weight * relevance - (1 - weight) * redundancy, -np.inf)
        best = int(score.argmax())
        selected.append(best)
        available[best] = False
        counts[papers[best]] += 1
        if counts[papers[best]] == paper_cap:
            available &= np.asarray([paper != papers[best] for paper in papers])
        np.maximum(redundancy, similarities[best], out=redundancy)
    return selected


def _conditions(paper_ids, entity_ids, year_min, year_max, venue_id) -> tuple[str, list]:
    clauses, args = [], []
    for field, values in (("p.id", paper_ids), ("e.value", entity_ids)):
        if values is not None:
            lookup = f"{field} IN (SELECT value FROM json_each(?))"
            clauses.append(f"EXISTS (SELECT 1 FROM json_each(p.entity_ids) e WHERE {lookup})"
                           if field == "e.value" else lookup)
            args.append(json.dumps(list(values)))
    for clause, value in (("p.year >= ?", year_min), ("p.year <= ?", year_max), ("p.venue_id = ?", venue_id)):
        if value is not None:
            clauses.append(clause)
            args.append(value)
    return (" AND " + " AND ".join(clauses) if clauses else ""), args


class ChunkIndex:
    """Read-only chunk retrieval. Vector blocks limit transient float32 memory."""

    def __init__(self, directory: Path, cfg: dict):
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        fields = ("model_name", "revision", "dimension")
        if manifest["version"] != cfg["version"] or any(
            manifest["embedding"][key] != cfg["embeddings"][key] for key in fields
        ):
            raise ValueError("rag-v2 artifact and embedding config disagree")
        self.db_uri = (directory / "chunks.sqlite").resolve().as_uri() + "?mode=ro"
        self.vectors = np.load(directory / "vectors.npy", mmap_mode="r", allow_pickle=False)
        if self.vectors.dtype != np.float16 or self.vectors.shape != (manifest["chunk_count"], cfg["embeddings"]["dimension"]):
            raise ValueError("rag-v2 vector file does not match its manifest")
        self.config = cfg["retrieval"]

    def search(self, query: str, vector: np.ndarray, top_k: int = 10, *, hybrid: bool = True,
               paper_ids=None, entity_ids=None, year_min=None, year_max=None, venue_id=None,
               required_subjects: tuple[str, ...] = (), _prefix: tuple[dict, ...] = ()) -> list[dict]:
        if top_k <= 0:
            return []
        q = np.asarray(vector, dtype=np.float32)
        if q.shape != self.vectors.shape[1:] or not np.isfinite(q).all() or not np.linalg.norm(q):
            raise ValueError("invalid query embedding")
        q = q / np.linalg.norm(q)
        where, args = _conditions(paper_ids, entity_ids, year_min, year_max, venue_id)
        if required_subjects:
            where += (" AND NOT EXISTS (SELECT value FROM json_each(?) EXCEPT "
                      "SELECT value FROM json_each(p.entity_ids))")
            args.append(json.dumps(required_subjects))
        prefix_ids = [row["_rowid"] for row in _prefix]
        prefix_papers = [row["metadata"]["paper_id"] for row in _prefix]
        if prefix_ids:
            saturated = [pid for pid, count in Counter(prefix_papers).items()
                         if count >= self.config["chunks_per_paper"]]
            where += (" AND c.id NOT IN (SELECT value FROM json_each(?))"
                      " AND p.id NOT IN (SELECT value FROM json_each(?))")
            args.extend((json.dumps(prefix_ids), json.dumps(saturated)))
        joined = "FROM chunks c JOIN papers p ON p.id=c.paper_id"
        candidate_count = max(top_k, self.config["candidate_count"])
        with closing(sqlite3.connect(self.db_uri, uri=True)) as db:
            eligible = (np.fromiter((row[0] - 1 for row in db.execute(
                f"SELECT c.id {joined} WHERE 1=1{where} ORDER BY c.id", args)), dtype=np.int64)
                        if where else np.arange(len(self.vectors)))
            if not eligible.size:
                return list(_prefix)
            scores = np.empty(eligible.size, dtype=np.float32)
            for start in range(0, eligible.size, 4096):
                ids = eligible[start:start + 4096]
                block = self.vectors[ids].astype(np.float32)
                scores[start:start + len(ids)] = np.einsum("ij,j->i", block, q)
            ordered = np.lexsort((eligible, -scores))[:candidate_count]
            dense = (eligible[ordered] + 1).tolist()
            tokens = list(dict.fromkeys(_WORDS.findall(query.casefold())))[:64]
            lexical = []
            if hybrid and tokens:
                match = " OR ".join(f'"{token}"' for token in tokens)
                lexical = [r[0] for r in db.execute(
                    f"SELECT c.id {joined} JOIN chunks_fts ON chunks_fts.rowid=c.id "
                    f"WHERE chunks_fts MATCH ?{where} ORDER BY bm25(chunks_fts), c.id LIMIT ?",
                    [match, *args, candidate_count],
                )]
            if hybrid:
                relevance = reciprocal_ranks(dense, lexical, k=self.config["rrf_k"])
                ids = sorted(relevance, key=lambda rid: (-relevance[rid], rid))
            else:
                ids = dense
                relevance = dict(zip(ids, scores[ordered], strict=True))
            rows = {r[0]: r[1:] for r in db.execute(
                f"SELECT c.id, c.sentence_start, c.text, p.id, p.year, p.venue_id, p.entity_ids {joined} "
                "WHERE c.id IN (SELECT value FROM json_each(?))", (json.dumps(ids),),
            )}
        rel = np.asarray([relevance[i] for i in ids])
        span = np.ptp(rel)
        if span:
            rel = (rel - rel.min()) / span
        vecs = self.vectors[np.asarray([*prefix_ids, *ids]) - 1].astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        keep = len(_prefix)
        indices = diverse_indices(
            np.concatenate((np.zeros(keep), rel)), vecs @ vecs.T, [*prefix_papers, *(rows[i][2] for i in ids)], top_k,
            weight=self.config["mmr_lambda"], paper_cap=self.config["chunks_per_paper"], keep=keep,
        )
        result = list(_prefix)
        for index in indices[keep:]:
            i = index - keep
            pos, text, paper, year, venue, entities = rows[ids[i]]
            result.append({"kind": "abstract_chunk", "id": f"{paper}#w{pos}", "text": text,
                           "_rowid": ids[i], "score": float(relevance[ids[i]]),
                           "metadata": {"paper_id": paper, "year": year, "venue_id": venue,
                                        "entity_ids": json.loads(entities)}})
        return result

    def guided_search(self, query: str, vector: np.ndarray, top_k: int = 10, *,
                      subjects: tuple[str, ...] = (), **filters) -> list[dict]:
        if not subjects:
            return self.search(query, vector, top_k, **filters)
        scoped = self.search(query, vector, top_k, required_subjects=subjects, **filters)
        if len(scoped) == top_k:
            return scoped
        return self.search(query, vector, top_k, _prefix=tuple(scoped), **filters)
