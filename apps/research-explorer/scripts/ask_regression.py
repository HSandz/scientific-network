"""Replay the Ask development or frozen held-out questions on a local runtime."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from ask_regression_score import aggregate, scorability, score

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
SETS = APP / "tests" / "ask-regression"


def jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def local_url(value):
    url = urlparse(value)
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise argparse.ArgumentTypeError("a local HTTP endpoint is required")
    return value.rstrip("/")


def get_json(url):
    with urlopen(url, timeout=10) as response:
        return json.load(response)


def sse_events(url, body):
    request = Request(
        url, data=json.dumps({**body, "stream": True}).encode(),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    with urlopen(request, timeout=400) as response:
        event = ""
        data = []
        for raw in response:
            line = raw.decode("utf-8").rstrip("\r\n")
            if not line:
                if data:
                    yield {"type": event, "data": json.loads("\n".join(data))}
                event = ""
                data.clear()
            elif line.startswith("event:"):
                event = line[6:].lstrip()
            elif line.startswith("data:"):
                data.append(line[5:].lstrip())
        if data:
            yield {"type": event, "data": json.loads("\n".join(data))}


def setup_in_process(model_url):
    sys.path.insert(0, str(APP))
    os.environ.update(
        EXPLORER_NEO4J_URI="bolt://127.0.0.1:7690",
        EXPLORER_LLM_BASE_URL=f"{model_url}/v1",
        EXPLORER_LLM_PROVIDER="local-llama.cpp",
        EXPLORER_LLM_MODEL="qwen3.5-4b-q4_k_m",
    )
    from backend.config import load_settings
    from backend.repositories.neo4j_repo import Neo4jRepository
    from backend.services.navigator_service import NavigatorService

    settings = load_settings()
    repository = Neo4jRepository(settings)
    service = NavigatorService(settings, repo=repository)
    return service, repository


def render_command(renderer, **command):
    renderer.stdin.write(json.dumps(command) + "\n")
    renderer.stdin.flush()
    response = renderer.stdout.readline()
    if not response:
        raise RuntimeError("frontend renderer closed its output")
    return json.loads(response)


def build_renderer(path):
    subprocess.run([
        str(APP / "frontend/node_modules/.bin/esbuild"),
        str(APP / "scripts/ask_regression_render.ts"),
        "--bundle", "--platform=node", "--format=esm", "--define:import.meta.env={}", f"--outfile={path}",
    ], check=True)


def record_turn(case, run, history, events):
    record = {
        "id": case["id"], "question": case["question"], "mode": case.get("mode", "auto"),
        "run": run, "history": history["history"], "events": [],
    }
    body = {
        "question": record["question"], "mode": record["mode"], "use_cache": False,
        "history": record["history"], "tokens_used": history["tokensUsed"],
    }
    started = time.monotonic()
    try:
        record["events"].extend(events(body))
    except Exception as error:
        record["events"].append({"type": "error", "data": {"error": str(error)}})
    record["elapsed"] = round(time.monotonic() - started, 4)
    terminal = next((ev for ev in reversed(record["events"]) if ev["type"] in {"final", "ambiguous", "error"}), None)
    record["final"] = terminal["data"] if terminal else {"error": "missing terminal event"}
    record["terminal"] = terminal["type"] if terminal else "error"
    return record


def score_recordings(input_path, cases, output_path, renderer_path, *, details):
    cases_by_id = {case["id"]: case for case in cases}
    steps_seen = set()
    previous = {}
    scores = []
    with subprocess.Popen(
        ["node", str(renderer_path)], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, encoding="utf-8",
    ) as renderer:
        for record in jsonl(input_path):
            case = cases_by_id[record["id"]]
            current = (record["run"], case["id"])
            if current in steps_seen or record["question"] != case["question"]:
                raise ValueError("recording contains repeated or mismatched turns")
            steps_seen.add(current)
            conversation = case.get("conversation")
            scope = (record["run"], conversation)
            record["render"] = render_command(renderer, reset=True, record=record)
            scores.append(score(case, record, previous.get(scope) if conversation else None))
            previous[scope] = record["final"]
        renderer.stdin.close()
        if renderer.wait():
            raise RuntimeError("frontend renderer failed")
    runs = sorted({s["run"] for s in scores})
    expected = {(run, case["id"]) for run in runs for case in cases}
    if not runs or steps_seen != expected:
        raise ValueError("recording does not contain a complete suite for every recorded run")
    summary = {
        "aggregate": aggregate(scores),
        "per_run": {run: aggregate([s for s in scores if s["run"] == run]) for run in runs},
        "prose_scored": False,
    }
    if details:
        with (output_path / "assertions.jsonl").open("x", encoding="utf-8") as out:
            for item in scores:
                print(json.dumps(item), file=out)
    with (output_path / "summary.json").open("x", encoding="utf-8") as out:
        json.dump(summary, out, indent=2)
        out.write("\n")
    print(json.dumps(summary["aggregate"], indent=2))
    return not summary["aggregate"]["outcomes"].get("error")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--api", type=local_url, help="base URL of a local Navigator API")
    source.add_argument("--check-scorability", action="store_true", help="report expectation vocabulary counts only")
    source.add_argument("--in-process", action="store_true", help="use the enriched database on 7690")
    source.add_argument("--replay", type=Path, help="re-render and score complete recorded payloads")
    parser.add_argument("--model", default="http://127.0.0.1:8081", type=local_url)
    parser.add_argument("--slots", type=int, choices=(1, 2))
    parser.add_argument("--suite", choices=("dev", "holdout"), required=True)
    parser.add_argument("--suite-version", choices=("1", "1.1"))
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--holdout-final", action="store_true", help="write holdout details for the final W8 run")
    args = parser.parse_args()
    if args.runs < 1 or (args.suite == "holdout" and args.runs != 1):
        parser.error("choose at least one run, or exactly one for holdout")
    if args.holdout_final and (args.suite != "holdout" or args.replay):
        parser.error("--holdout-final is for a new holdout run")
    version = args.suite_version or ("1.1" if args.suite == "holdout" else "1")
    cases_path = SETS / f"{args.suite}-v{version}.jsonl"
    if not cases_path.is_file():
        parser.error("suite version is unavailable")
    cases = jsonl(cases_path)
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("expected a nonempty suite with distinct IDs")
    vocabulary = scorability(cases)
    if args.check_scorability or vocabulary["unsupported"]:
        print(json.dumps(vocabulary, indent=2))
        return int(bool(vocabulary["unsupported"]))
    if not args.replay and args.slots is None:
        parser.error("recording requires the model slot count")
    if args.out is None:
        parser.error("recording and replay require --out")
    args.out = args.out.resolve()
    if not args.out.is_relative_to(ROOT / "reports" / "runs") or args.out == ROOT / "reports" / "runs":
        parser.error("the output directory must be under reports/runs")
    args.out.mkdir(parents=True, mode=0o700)
    renderer_path = args.out / "render.mjs"
    build_renderer(renderer_path)
    details = args.suite == "dev" or args.holdout_final
    suite_metadata = {
        "suite": args.suite, "suite_version": version,
        "suite_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "scorability": vocabulary,
    }
    if args.replay:
        metadata = {**suite_metadata, "source": str(args.replay)}
        (args.out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
        return 0 if score_recordings(args.replay, cases, args.out, renderer_path, details=details) else 1
    props = get_json(f"{args.model}/props")
    if props.get("total_slots") != args.slots:
        parser.error(f"model reports {props.get('total_slots')} slots, requested {args.slots}")
    metadata = {
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        **suite_metadata,
        "runs": args.runs, "slots": args.slots, "model": props.get("model_path"),
        "server_context_per_slot": (props.get("default_generation_settings") or {}).get("n_ctx"),
        "source": args.api or "in-process:7690",
    }
    service = repository = None
    if args.in_process:
        service, repository = setup_in_process(args.model)
        inventory = repository.verify_inventory()

        def events(body):
            for event in service.stream_ask_events(**body):
                yield {"type": event["event"], "data": event["data"]}
    else:
        inventory = get_json(f"{args.api}/api/health")

        def events(body):
            yield from sse_events(f"{args.api}/api/ask", body)

    payload_path = args.out / "payloads.jsonl"
    try:
        if inventory.get("graph_mode") != "enriched" or not inventory.get("database_verified"):
            parser.error("recording requires a verified enriched graph")
        metadata["graph_versions"] = inventory["observed_graph_versions"]
        with payload_path.open("x", encoding="utf-8") as out, subprocess.Popen(
            ["node", str(renderer_path)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, encoding="utf-8",
        ) as renderer:
            (args.out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
            for run in range(1, args.runs + 1):
                previous_conversation = None
                for n, case in enumerate(cases, 1):
                    conversation = case.get("conversation")
                    history = render_command(renderer, reset=not conversation or previous_conversation != conversation)
                    previous_conversation = conversation
                    record = record_turn(case, run, history, events)
                    record["render"] = render_command(renderer, record=record)
                    print(json.dumps(record, ensure_ascii=False), file=out, flush=True)
                    print(f"run {run}/{args.runs}, turn {n}/{len(cases)}", flush=True)
            renderer.stdin.close()
            if renderer.wait():
                raise RuntimeError("frontend renderer failed")
    finally:
        if service is not None:
            service.close()
            repository.close()
    return 0 if score_recordings(payload_path, cases, args.out, renderer_path, details=details) else 1


if __name__ == "__main__":
    raise SystemExit(main())
