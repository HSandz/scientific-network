"""Question-answering benchmark v3 (qa-eval-v3): an untouched set for the schema-guided Plan-on-Graph study.

v1 development questions were used to tune the agent prompt and v2 questions were inspected when their losses were
diagnosed, so neither can show a held-out effect of a new reasoning mode. v3 reuses the v2 generator and reference rules
(references computed in plain Python from the graph file) with a new seed and without any entity named by a v1 or v2
question. It is generated and committed before any Plan-on-Graph configuration is run on it.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from scientific_network.evaluation import qa_benchmark_v2 as v2

BENCHMARK_VERSION = "qa-benchmark-v3"
SEED = 20261202


def freeze(graph_path: Path, earlier_questions: list[Path], out_dir: Path) -> dict:
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    excluded: set[str] = set()
    for path in earlier_questions:
        excluded |= v2.used_names(path)
    questions, references, short = v2.build(graph, excluded, seed=SEED)
    for row in (*questions, *references):
        row["question_id"] = row["question_id"].replace("qa-v2-", "qa-v3-")
    out_dir.mkdir(parents=True, exist_ok=True)
    q_text = "".join(json.dumps(q, ensure_ascii=False, sort_keys=True) + "\n" for q in questions)
    r_text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in references)
    (out_dir / "questions.jsonl").write_text(q_text, encoding="utf-8")
    (out_dir / "references.jsonl").write_text(r_text, encoding="utf-8")
    receipt = {
        "benchmark_version": BENCHMARK_VERSION, "seed": SEED, "graph_version": graph.get("graph_version"),
        "graph_file_sha256": hashlib.sha256(graph_path.read_bytes()).hexdigest(),
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "v2_generator_sha256": hashlib.sha256(Path(v2.__file__).read_bytes()).hexdigest(),
        "questions_sha256": hashlib.sha256(q_text.encode()).hexdigest(),
        "references_sha256": hashlib.sha256(r_text.encode()).hexdigest(),
        "counts_by_hops": dict(Counter(q["hops"] for q in questions)),
        "counts_by_template": dict(Counter(q["template_id"] for q in questions)),
        "templates_short_of_target": {k: v for k, v in short.items() if v},
        "excluded_entity_names": len(excluded),
        "reference_rules": "identical to qa-benchmark-v2 (see its receipt)",
        "written_before_any_system_was_run_on_v3": True,
    }
    (out_dir / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return receipt


if __name__ == "__main__":  # python -m scientific_network.evaluation.qa_benchmark_v3 GRAPH OUT_DIR EARLIER_QUESTIONS...
    import sys
    print(json.dumps(freeze(Path(sys.argv[1]), [Path(p) for p in sys.argv[3:]], Path(sys.argv[2])), indent=2))
