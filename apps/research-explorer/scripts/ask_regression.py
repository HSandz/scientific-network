"""Replay Ask regressions locally or record the approved OpenRouter dev diagnostic."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime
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
from ask_regression_openrouter import (
    BASE_URL, KEY_ENV, MODEL, PROVIDER_SLUG, SERVICE_TIER, TOKEN_CAP, OpenRouterRecorder, RecordingStopped,
)

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parents[1]
SETS = APP / "tests" / "ask-regression"
FROZEN_COMMIT = "fc7ef31"
RUNTIME_PATHS = ("src", "apps/research-explorer/backend", "apps/research-explorer/frontend/src", "configs/rag-v1.yaml")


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


def setup_in_process(model_url, *, remote=None):
    sys.path.insert(0, str(APP))
    os.environ.update(
        EXPLORER_NEO4J_URI="bolt://127.0.0.1:7690",
        EXPLORER_LLM_BASE_URL=BASE_URL if remote else f"{model_url}/v1",
        EXPLORER_LLM_PROVIDER="openrouter" if remote else "local-llama.cpp",
        EXPLORER_LLM_MODEL=MODEL if remote else "qwen3.5-4b-q4_k_m",
    )
    from backend.config import load_settings
    from backend.repositories.neo4j_repo import Neo4jRepository
    from backend.services.navigator_service import NavigatorService

    settings = load_settings()
    repository = Neo4jRepository(settings)
    service = NavigatorService(settings, repo=repository)
    if remote:
        from scientific_network.rag.llm import LLMConfig

        config = LLMConfig(**{**service._llm_runtime_spec(), "api_key_env": KEY_ENV},
                           extra_body={"reasoning": {"effort": "none"}})
        service._llm_client = OpenRouterRecorder(config, **remote)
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


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--api", type=local_url, help="base URL of a local Navigator API")
    source.add_argument("--check-scorability", action="store_true", help="report expectation vocabulary counts only")
    source.add_argument("--in-process", action="store_true", help="use the enriched database on 7690")
    source.add_argument("--replay", type=Path, help="re-render and score complete recorded payloads")
    parser.add_argument("--model", default="http://127.0.0.1:8081", type=local_url)
    parser.add_argument("--slots", type=int, choices=(1, 2))
    parser.add_argument("--provider", choices=("local", "openrouter"), default="local")
    parser.add_argument("--remote-model", choices=(MODEL,))
    parser.add_argument("--resume", action="store_true", help="resume an interrupted OpenRouter dev recording in --out")
    parser.add_argument("--suite", choices=("dev", "holdout"), required=True)
    parser.add_argument("--suite-version", choices=("1", "1.1"))
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--dev-prefix", type=int, help="use the first N dev cases in frozen suite order")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--holdout-final", action="store_true", help="write holdout details for the final W8 run")
    args = parser.parse_args(argv)
    if args.runs < 1 or (args.suite == "holdout" and args.runs != 1):
        parser.error("choose at least one run, or exactly one for holdout")
    if args.dev_prefix is not None and (args.suite != "dev" or args.dev_prefix < 1):
        parser.error("--dev-prefix requires a positive count on the dev suite")
    if args.holdout_final and (args.suite != "holdout" or args.replay):
        parser.error("--holdout-final is for a new holdout run")
    if args.provider == "openrouter":
        if not (args.in_process and args.suite == "dev" and args.runs == 1 and args.remote_model == MODEL
                and args.suite_version in (None, "1.1") and args.slots is None):
            parser.error(f"OpenRouter requires --in-process --suite dev --runs 1 --remote-model {MODEL} and no --slots")
    elif args.remote_model or args.resume:
        parser.error("--remote-model and --resume require --provider openrouter")
    return parser, args


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def remote_source():
    if git("status", "--porcelain", "--", *RUNTIME_PATHS):
        raise RecordingStopped("commit or clear Ask runtime edits before recording")
    baseline = git("rev-parse", FROZEN_COMMIT).decode().strip()
    runtime = git("ls-tree", "-r", "HEAD", "--", *RUNTIME_PATHS)
    if runtime != git("ls-tree", "-r", baseline, "--", *RUNTIME_PATHS):
        raise RecordingStopped("Ask runtime source differs from the R20 freeze")
    return {
        "provider": "openrouter", "model": MODEL, "frozen_commit": baseline,
        "provider_slug": PROVIDER_SLUG, "service_tier": SERVICE_TIER, "token_cap": TOKEN_CAP,
        "source_sha256": hashlib.sha256(runtime).hexdigest(),
    }


def recorded_prefix(payload_path, cases):
    records = jsonl(payload_path)
    if len(records) > len(cases) or any(
        (row["id"], row["question"], row["run"]) != (case["id"], case["question"], 1)
        for row, case in zip(records, cases)
    ):
        raise RecordingStopped("resume requires a matching prefix of dev turns")
    return records


def main(argv=None):
    parser, args = parse_args(argv)
    remote = args.provider == "openrouter"
    version = args.suite_version or "1.1"
    cases_path = SETS / f"{args.suite}-v{version}.jsonl"
    if not cases_path.is_file():
        parser.error("suite version is unavailable")
    cases = jsonl(cases_path)
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("expected a nonempty suite with distinct IDs")
    if args.dev_prefix is not None:
        if args.dev_prefix > len(cases):
            parser.error("--dev-prefix exceeds the frozen development suite")
        cases = cases[:args.dev_prefix]
    vocabulary = scorability(cases)
    if args.check_scorability or vocabulary["unsupported"]:
        print(json.dumps(vocabulary, indent=2))
        return int(bool(vocabulary["unsupported"]))
    if not remote and not args.replay and args.slots is None:
        parser.error("recording requires the model slot count")
    if args.out is None:
        parser.error("recording and replay require --out")
    args.out = args.out.resolve()
    if not args.out.is_relative_to(ROOT / "reports" / "runs") or args.out == ROOT / "reports" / "runs":
        parser.error("the output directory must be under reports/runs")
    args.out.mkdir(parents=True, mode=0o700, exist_ok=args.resume)
    renderer_path = args.out / "render.mjs"
    build_renderer(renderer_path)
    details = args.suite == "dev" or args.holdout_final
    suite_metadata = {
        "suite": args.suite, "suite_version": version,
        "suite_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "scorability": vocabulary,
    }
    if args.dev_prefix is not None:
        suite_metadata["dev_prefix"] = args.dev_prefix
    if args.replay:
        metadata = {**suite_metadata, "source": str(args.replay)}
        (args.out / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
        return 0 if score_recordings(args.replay, cases, args.out, renderer_path, details=details) else 1
    props = {} if remote else get_json(f"{args.model}/props")
    if not remote and props.get("total_slots") != args.slots:
        parser.error(f"model reports {props.get('total_slots')} slots, requested {args.slots}")
    metadata = {
        "head": git("rev-parse", "HEAD").decode().strip(),
        **suite_metadata,
        "runs": args.runs, "slots": args.slots, "model": props.get("model_path"),
        "server_context_per_slot": (props.get("default_generation_settings") or {}).get("n_ctx"),
        "source": args.api or "in-process:7690",
    }
    metadata_path = args.out / "metadata.json"
    payload_path = args.out / "payloads.jsonl"
    with ExitStack() as stack:
        connection = None
        completed = []
        previous = {}
        if remote:
            from decimal import Decimal
            from dotenv import dotenv_values

            metadata.update(remote_source())
            key = dotenv_values(ROOT / ".env").get(KEY_ENV)
            if not key:
                raise RecordingStopped(f"{KEY_ENV} is missing from the repository .env")
            os.environ[KEY_ENV] = key
            ledger_path = args.out / "llm-calls.jsonl"
            if args.resume:
                previous = json.loads(metadata_path.read_text(encoding="utf-8"))
                if previous.get("state") not in {"recording", "interrupted"} or any(
                    previous.get(k) != v for k, v in metadata.items() if k != "graph_versions"
                ):
                    raise RecordingStopped("resume requires the same interrupted run and measured commit")
                completed = recorded_prefix(payload_path, cases)
                if len(completed) == len(cases):
                    raise RecordingStopped("all turns are already recorded; replay the payloads offline")
            receipts = jsonl(ledger_path) if args.resume else []
            ledger = stack.enter_context(ledger_path.open("a" if args.resume else "x", encoding="utf-8"))
            connection = {"key": key, "ledger": ledger, "previous": receipts}

        if args.in_process:
            service, repository = setup_in_process(args.model, remote=connection)
            stack.callback(repository.close)
            stack.callback(service.close)
            inventory = repository.verify_inventory()

            def events(body):
                for event in service.stream_ask_events(**body):
                    yield {"type": event["event"], "data": event["data"]}
        else:
            inventory = get_json(f"{args.api}/api/health")

            def events(body):
                yield from sse_events(f"{args.api}/api/ask", body)

        if inventory.get("graph_mode") != "enriched" or not inventory.get("database_verified"):
            parser.error("recording requires a verified enriched graph")
        metadata["graph_versions"] = inventory["observed_graph_versions"]
        client = service._get_llm() if remote else None
        encode = client.safe_json if client else lambda row: json.dumps(row, ensure_ascii=False)
        if client:
            starting_usage = client.key_usage()
            initial_usage = Decimal(previous["key_usage_before_usd"]) if args.resume else starting_usage
            client.cost_floor = max(Decimal(0), starting_usage - initial_usage - client.cost)
            if args.resume and previous["graph_versions"] != metadata["graph_versions"]:
                raise RecordingStopped("verified graph changed since the interrupted run")
            metadata.update(
                date=previous.get("date") or datetime.now().astimezone().isoformat(timespec="seconds"),
                key_usage_before_usd=str(initial_usage), state="recording",
            )

        def save_metadata():
            if client:
                metadata.update(
                    billed_usd=str(client.cost), resume_cost_reserve_usd=str(client.cost_floor),
                    total_tokens=client.tokens, outstanding_token_reserve=sum(client.pending_tokens.values()),
                    served_providers=sorted({r["served_provider"] for r in client.receipts if r.get("served_provider")}),
                    served_models=sorted({r["served_model"] for r in client.receipts if r.get("served_model")}),
                )
            metadata_path.write_text(encode(metadata) + "\n", encoding="utf-8")

        with payload_path.open("a" if args.resume else "x", encoding="utf-8") as out, subprocess.Popen(
            ["node", str(renderer_path)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, encoding="utf-8",
        ) as renderer:
            save_metadata()
            try:
                for run in range(1, args.runs + 1):
                    previous_conversation = None
                    for n, case in enumerate(cases, 1):
                        conversation = case.get("conversation")
                        history = render_command(renderer, reset=not conversation or previous_conversation != conversation)
                        previous_conversation = conversation
                        if n <= len(completed):
                            render_command(renderer, record=completed[n - 1])
                            continue
                        if client:
                            client.turn = case["id"]
                            receipt_start = len(client.receipts)
                        record = record_turn(case, run, history, events)
                        if client:
                            if client.stopped:
                                raise client.stopped
                            record["provider_calls"] = client.receipts[receipt_start:]
                            record = json.loads(encode(record))
                        record["render"] = render_command(renderer, record=record)
                        print(encode(record), file=out, flush=True)
                        print(f"run {run}/{args.runs}, turn {n}/{len(cases)}", flush=True)
            except RecordingStopped as error:
                metadata.update(state="interrupted" if error.resumable else "stopped", stop_reason=str(error))
                save_metadata()
                raise
            finally:
                renderer.stdin.close()
            if renderer.wait():
                raise RuntimeError("frontend renderer failed")
            if client:
                metadata["state"] = "complete"
                save_metadata()
    return 0 if score_recordings(payload_path, cases, args.out, renderer_path, details=details) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RecordingStopped as error:
        print(error, file=sys.stderr)
        raise SystemExit(75 if error.resumable else 1) from None
