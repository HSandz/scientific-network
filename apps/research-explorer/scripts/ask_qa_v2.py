"""Record Ask v2 once using the frozen qa-eval-v1 S4 adapter."""
import argparse
from contextlib import ExitStack
from datetime import datetime
import json
from pathlib import Path
from subprocess import check_output
from urllib.request import urlopen

import yaml

from scientific_network.evaluation.qa_eval import _run_s4, _sha256_file, load_benchmark_questions
from scientific_network.rag.llm import LLMClient, LLMConfig
from scientific_network.rag.sqlite_vectors import SQLiteVectorStore
from scientific_network.rag.tools import Neo4jToolBackend, RAGToolset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(Path("reports/runs").resolve()) or out == Path("reports/runs").resolve():
        parser.error("--out must be a new directory under reports/runs")
    out.mkdir(mode=0o700)

    frozen = Path("configs/qa-eval-v1.yaml")
    cfg = yaml.safe_load(frozen.read_text())
    with urlopen("http://127.0.0.1:8081/props", timeout=5) as response:
        server = json.load(response)
    if server.get("total_slots") != 1 or Path(server.get("model_path", "")).name != "Qwen3.5-4B-Q4_K_M.gguf":
        raise RuntimeError("qa-eval-v1 requires the local Qwen3.5-4B with one slot")
    qcfg = cfg["benchmark"]
    if qcfg["split"] != "test" or qcfg["status_filter"] != "kept":
        raise ValueError("expected the frozen kept test split")
    growth = yaml.safe_load(Path(cfg["rag_config_path"]).read_text())["share_growth"]

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(cfg["embeddings"]["model_name"], device="cpu", local_files_only=True,
                                revision=cfg["embeddings"]["revision"])

    def embed(text):
        return model.encode([text], normalize_embeddings=True, show_progress_bar=False)[0]

    llm = cfg["llm"]
    config = LLMConfig(base_url="http://127.0.0.1:8081/v1", model=llm["model"],
                       revision=llm["revision"], provider=llm["provider"],
                       temperature=llm["temperature"], seed=llm["seed"], max_tokens=llm["max_tokens"],
                       enable_thinking=llm["enable_thinking"], timeout=llm["timeout"],
                       log_path=out / "llm-calls.jsonl")
    questions = load_benchmark_questions(cfg)
    if len(questions) != qcfg["expected_counts"]["total"]:
        raise ValueError("unexpected number of kept benchmark questions")
    metadata = {
        "label": "Ask v2 (post-evaluation revision)",
        "head": check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "protocol_sha256": _sha256_file(frozen), "references_sha256": qcfg["references_sha256"],
        "graph_version": cfg["graph"]["graph_version"], "model": config.model, "slots": 1,
        "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "questions": len(questions),
    }
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    with ExitStack() as stack:
        backend = Neo4jToolBackend(uri="bolt://127.0.0.1:7690")
        stack.callback(backend.close)
        client = stack.enter_context(LLMClient(config))
        vectors = SQLiteVectorStore(Path(cfg["vectors_sqlite_path"]))
        toolset = RAGToolset(backend, analysis_dir=Path(cfg["analysis_dir"]), rag_dir=Path(cfg["rag_dir"]),
                             min_post_total_papers=int(growth["min_post_total_papers"]),
                             min_post_subject_papers=int(growth["min_post_subject_papers"]))
        raw = stack.enter_context((out / "raw-outputs.jsonl").open("x", encoding="utf-8"))
        for i, question in enumerate(questions, 1):
            result = _run_s4(question["text"], toolset=toolset, llm=client, vector_store=vectors,
                             embed_fn=embed, cfg=cfg)
            record = {k: question[k] for k in ("question_id", "hops", "answer_type", "judged")}
            print(json.dumps({**record, **result}, ensure_ascii=False), file=raw, flush=True)
            print(f"{i}/{len(questions)}", flush=True)
    metadata["raw_outputs_sha256"] = _sha256_file(out / "raw-outputs.jsonl")
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")


if __name__ == "__main__":
    main()
