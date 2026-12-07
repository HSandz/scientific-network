import json
from types import SimpleNamespace

import numpy as np

from scientific_network.rag.chunk_index import (
    ChunkIndex, abstract_windows, diverse_indices, reciprocal_ranks, write_chunks,
)
from scientific_network.rag.retrieval import local_search


def test_abstract_windows_overlap_and_keep_short_abstracts():
    assert abstract_windows("First. Second. Third. Fourth.") == [
        "First. Second. Third.", "Second. Third. Fourth.",
    ]
    assert abstract_windows("For example, e.g. in practice. Next.") == ["For example, e.g. in practice. Next."]
    assert abstract_windows("Only one sentence.") == ["Only one sentence."]
    assert abstract_windows("   ") == []


def test_rrf_combines_ranks():
    scores = reciprocal_ranks([1, 2, 3], [3, 2, 4])
    assert sorted(scores, key=lambda i: -scores[i]) == [3, 2, 1, 4]
    assert scores[3] == 1 / 63 + 1 / 61


def test_mmr_promotes_diversity_and_enforces_the_paper_cap():
    relevance = np.array([1.0, 0.99, 0.98, 0.9])
    similarities = np.eye(4)
    similarities[:3, :3] = 1
    order = diverse_indices(relevance, similarities, ["first"] * 3 + ["other"], 4, weight=0.7, paper_cap=2)
    assert order == [0, 3, 1]


def test_tiny_index_fuses_fts_and_applies_the_same_filters_to_both_rankings(tmp_path):
    papers = [
        ("a", 2022, "venue:aaai", '["method:a"]'),
        ("b", 2023, "venue:ijcai", '["method:b"]'),
        ("c", 2023, "venue:aaai", '["method:a","method:b"]'),
    ]
    write_chunks(tmp_path / "chunks.sqlite", papers, [
        ("a", 0, "Common word"), ("a", 1, "Common text"), ("a", 2, "Common topic"),
        ("b", 0, "Rare method"), ("c", 0, "Rare word"),
    ])
    vectors = np.array([[1, 0], [0.99, 0.14], [0.96, 0.28], [0.8, 0.6], [0, 1]], dtype=np.float16)
    np.save(tmp_path / "vectors.npy", vectors)
    embedding = {"model_name": "fixture", "revision": "f" * 40, "dimension": 2}
    (tmp_path / "manifest.json").write_text(json.dumps({
        "version": "rag-v2", "embedding": embedding, "chunk_count": len(vectors),
    }))
    cfg = {
        "version": "rag-v2", "embeddings": embedding,
        "retrieval": {"candidate_count": 8, "rrf_k": 60, "mmr_lambda": 0.7, "chunks_per_paper": 2},
    }
    index = ChunkIndex(tmp_path, cfg)
    vector = np.array([1, 0], dtype=np.float32)
    assert index.search("rare", vector, hybrid=False)[0]["metadata"]["paper_id"] == "a"
    assert index.search("rare", vector)[0]["metadata"]["paper_id"] == "b"
    for hybrid in (False, True):
        hits = index.search("rare", vector, hybrid=hybrid, entity_ids=["method:a"], year_min=2023,
                            venue_id="venue:aaai")
        assert [hit["metadata"]["paper_id"] for hit in hits] == ["c"]
        assert index.search("rare", vector, hybrid=hybrid, paper_ids=[]) == []
    ids = [r["metadata"]["paper_id"] for r in index.search("rare", vector)]
    assert ids.count("a") == 2


def test_local_search_keeps_legacy_links_and_reports_when_using_hybrid_chunks():
    queried = []

    def legacy(kind, vector, top_k):
        queried.append(kind)
        return []

    def hybrid(query, vector, top_k):
        assert query == "the subject"
        return [{"id": "p#w0", "text": "Excerpt", "metadata": {"paper_id": "p"}}]

    result = local_search(
        "the subject", toolset=None, vector_store=SimpleNamespace(search=legacy),
        embed_fn=lambda text: np.ones(2), chunk_search=hybrid,
    )
    assert queried == ["entity_description", "community_report"]
    assert result["paper_ids"] == ["p"]
