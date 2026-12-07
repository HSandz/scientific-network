"""Re-run only the Ask writer on stored planner traces without modifying the source payloads."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any
from urllib.parse import urlparse

from scientific_network.rag import answer as answer_mod
from scientific_network.rag import conversation
from scientific_network.rag import tools as tools_mod
from scientific_network.rag.llm import LLMClient, LLMConfig

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parents[2]


def _local_url(value: str) -> str:
    url = urlparse(value)
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise argparse.ArgumentTypeError("a local HTTP endpoint is required")
    return value.rstrip("/")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _extract_assumptions(final: dict[str, Any]) -> list[str]:
    assumptions: list[str] = []
    raw = final.get("assumptions")
    if isinstance(raw, list):
        assumptions.extend(str(x).strip() for x in raw if str(x).strip())
    prefix = "Assumption:"
    vi_prefix = "Giả định:"
    for step in final.get("steps") or []:
        note = str(step.get("note") or "")
        for marker in (prefix, vi_prefix):
            if note.startswith(marker):
                text = note[len(marker):].strip()
                if text and text not in assumptions:
                    assumptions.append(text[:300])
    return assumptions


def _enrich_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enrich = getattr(tools_mod, "enrich_column_meanings", None)
    copied = copy.deepcopy(steps)
    if callable(enrich):
        for step in copied:
            if step.get("columns"):
                step["columns"] = enrich(step["columns"])
    return copied


def replay_records(
    records: list[dict[str, Any]],
    *,
    llm: Any,
    run_filter: int = 1,
    case_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Re-run ``write_answer`` and ``label_answer_evidence`` over copied stored records."""
    replayed: list[dict[str, Any]] = []
    for record in records:
        if run_filter and int(record.get("run", 1)) != run_filter:
            continue
        if case_ids and record["id"] not in case_ids:
            continue
        copied = copy.deepcopy(record)
        final = copied.get("final") or {}
        steps = final.get("steps") or []
        declared = final.get("answer_steps")
        if final.get("mode") == "chat" or not steps or not declared:
            replayed.append(copied)
            continue

        enriched = _enrich_steps(steps)
        by_step = {s["step"]: s for s in enriched}
        answering = [by_step[n] for n in declared if n in by_step]
        if not answering:
            answering = conversation.select_answer_steps(enriched, declared)
        finals = {s["step"] for s in answering}
        queries = [s for s in enriched if s.get("tool") != "find"]
        assumptions = _extract_assumptions(final)

        kwargs: dict[str, Any] = {
            "final_numbers": finals,
            "language": final.get("language") or "en",
            "standalone": final.get("read_as") or copied["question"],
        }
        import inspect

        if "assumptions" in inspect.signature(answer_mod.write_answer).parameters:
            kwargs["assumptions"] = assumptions

        written = answer_mod.write_answer(
            copied["question"],
            answering or queries,
            llm,
            **kwargs,
        )
        labels = answer_mod.label_answer_evidence(written["answer"], answering)
        final["answer"] = labels["answer"]
        final["answer_source"] = written["source"]
        final["rejected_answer_errors"] = written["errors"]
        final["citations"] = labels["citations"]
        final["result_papers"] = labels["result_papers"]
        final["moved_inline_paper_ids"] = labels["moved_inline_paper_ids"]
        final["ai_generated_label"] = (
            "AI-generated from graph data" if written["source"] == "model" else "Written from graph query results"
        )
        agent_meta = dict(final.get("agent") or {})
        agent_meta["writer_attempts"] = written["attempts"]
        if "writer_tokens" in written:
            agent_meta["writer_tokens"] = written["writer_tokens"]
        agent_meta["writer_prompt_version"] = written.get("prompt_version", answer_mod.ANSWER_PROMPT_VERSION)
        final["agent"] = agent_meta
        copied["final"] = final
        replayed.append(copied)
    return replayed


def _git_head() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Stored payloads.jsonl (read-only)")
    parser.add_argument("--out", type=Path, required=True, help="Output directory under reports/runs/")
    parser.add_argument("--model", type=_local_url, default="http://127.0.0.1:8081")
    parser.add_argument("--model-name", default="qwen3.5-4b-q4_k_m")
    parser.add_argument("--run", type=int, default=1, help="Run number to replay (0 for all runs)")
    parser.add_argument("--cases", default="", help="Optional comma-separated case IDs")
    args = parser.parse_args(argv)

    out_dir = args.out.resolve()
    if not out_dir.is_relative_to(ROOT / "reports" / "runs") or out_dir == ROOT / "reports" / "runs":
        parser.error("--out must be a subdirectory under reports/runs")
    out_dir.mkdir(parents=True, exist_ok=True)

    case_ids = {c.strip() for c in args.cases.split(",") if c.strip()} or None
    records = _read_jsonl(args.input)
    source_sha = hashlib.sha256(args.input.read_bytes()).hexdigest()

    cfg = LLMConfig(
        base_url=f"{args.model}/v1",
        model=args.model_name,
        provider="local-llama.cpp",
        temperature=0.0,
        seed=0,
        max_tokens=1024,
        enable_thinking=False,
        cache_dir=None,
    )
    with LLMClient(cfg) as llm:
        replayed = replay_records(records, llm=llm, run_filter=args.run, case_ids=case_ids)

    payloads_out = out_dir / "payloads.jsonl"
    with payloads_out.open("w", encoding="utf-8") as stream:
        for row in replayed:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import ask_writer_metrics  # type: ignore[import-not-found]

    metrics = ask_writer_metrics.analyze_payloads(payloads_out)
    (out_dir / "writer-metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    metadata = {
        "head": _git_head(),
        "source_payloads": str(args.input),
        "source_sha256": source_sha,
        "run_filter": args.run,
        "case_filter": sorted(case_ids) if case_ids else None,
        "writer_prompt_versions": sorted({
            version for row in replayed
            if (version := (row.get("final") or {}).get("agent", {}).get("writer_prompt_version"))
        }),
        "model": args.model_name,
        "model_url": args.model,
        "turns": len(replayed),
    }
    (out_dir / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"metadata": metadata, "metrics": metrics["aggregate"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
