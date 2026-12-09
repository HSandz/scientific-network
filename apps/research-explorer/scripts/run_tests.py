#!/usr/bin/env python3
"""Tiered test runner for the repository and the Research Explorer.

    quick    no services    Python tests, frontend build, browser-free contracts (steps run together)
    browser  Bolt 7690      enriched backend tests and browser suites, without the language model
    live     7690 + 8081    the browser tests tagged @live, which call the local model
    v4       Bolt 7689      v4 backend integration tests and browser suites

Every run ends with what was not run. The runner starts its own API and frontend on free ports,
never reuses a server that is already running, and never starts or stops a container.

    uv run python apps/research-explorer/scripts/run_tests.py quick browser
    uv run python apps/research-explorer/scripts/run_tests.py browser --only walk-canvas chat-memory
    uv run python apps/research-explorer/scripts/run_tests.py --list
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import urllib.request

REPO = Path(__file__).resolve().parents[3]
APP = REPO / "apps" / "research-explorer"
FRONTEND = APP / "frontend"

# Every browser spec belongs to exactly one group; tests/test_test_tiers.py holds that.
CONTRACT_SPECS = ("contracts", "design-tokens", "routes", "walk-edges", "path-walk", "ask-evidence")
ENRICHED_SPECS = (
    "analysis-pages", "api-guards", "chat-memory", "conversation", "explore-mode",
    "navigator", "node-card", "phone", "walk-canvas",
)
V4_SPECS = ("analytics-layout", "dashboard", "explorer", "focus-labels", "reproducibility", "visual")

TIERS = {
    "quick": (),
    "browser": ("enriched",),
    "live": ("enriched", "llm"),
    "v4": ("v4",),
}
LIVE_TAG = "@live"
# Browser tests in the browser and v4 tiers run this many at once. Each tier passed twice in a row
# at this setting on a 32-thread, 12 GB machine (WORK-2026-11-29-004). The live tier always uses 1.
DEFAULT_WORKERS = 4


def live_specs() -> tuple[str, ...]:
    """The enriched specs that hold a test tagged @live."""
    return tuple(s for s in ENRICHED_SPECS if f'tag: "{LIVE_TAG}"' in (FRONTEND / "tests" / f"{s}.spec.ts").read_text(encoding="utf-8"))


TIER_SPECS = {"quick": CONTRACT_SPECS, "browser": ENRICHED_SPECS, "live": live_specs(), "v4": V4_SPECS}

# 8081 because 8080 is often taken. LLM_PORT, which ops/llm/compose.yaml also reads, overrides it.
LLM_PORT = os.environ.get("LLM_PORT") or "8081"
LLM_URL = f"http://127.0.0.1:{LLM_PORT}"
SERVICES = {
    "enriched": ("Neo4j enriched on 7690", "docker start scientific-network-neo4j-enriched-1"),
    "v4": ("Neo4j v4 on 7689", "docker start scientific-network-neo4j-five-year-1"),
    "llm": (f"local language model on {LLM_PORT}", "docker start sn-llm"),
}
PORTS = {"enriched": 7690, "v4": 7689}
NOWHERE = "bolt://127.0.0.1:1"  # a database address that never answers
NO_MODEL = "http://127.0.0.1:9/v1"  # a test that reaches for the model outside the live tier fails


@dataclass
class Step:
    name: str
    command: list[str]
    cwd: Path
    env: dict[str, str] = field(default_factory=dict)
    #: A skip means the step did not test what it is for.
    fail_on_skip: bool = False


@dataclass
class Outcome:
    step: Step
    ok: bool
    counts: dict[str, int]
    seconds: float
    log: Path


def available(service: str) -> bool:
    try:
        if service == "llm":
            with urllib.request.urlopen(f"{LLM_URL}/health", timeout=5) as response:
                return response.status == 200
        with socket.create_connection(("127.0.0.1", PORTS[service]), timeout=3):
            return True
    except OSError:
        return False


def free_ports(count: int) -> list[int]:
    sockets = [socket.socket() for _ in range(count)]
    for sock in sockets:
        sock.bind(("127.0.0.1", 0))
    ports = [sock.getsockname()[1] for sock in sockets]
    for sock in sockets:
        sock.close()
    return ports


def python() -> str:
    venv = REPO / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def pytest_step(name: str, targets: list[str], *, v4: str = NOWHERE, enriched: str = NOWHERE, backend: bool = True) -> Step:
    env = {"EXPLORER_NEO4J_URI": v4, "EXPLORER_ENRICHED_NEO4J_URI": enriched, "PYTHONDONTWRITEBYTECODE": "1"}
    if backend:
        env["PYTHONPATH"] = f"{APP}{os.pathsep}{REPO / 'src'}"
    command = [python(), "-m", "pytest", "-q", "-p", "no:cacheprovider", *targets]
    return Step(name, command, APP if backend else REPO, env)


def playwright_step(name: str, specs: list[str], run_dir: Path, workers: int, *, database: str, model: str, extra: tuple[str, ...] = ()) -> Step:
    api_port, ui_port = free_ports(2)
    env = {
        "PLAYWRIGHT_API_PORT": str(api_port),
        "PLAYWRIGHT_UI_PORT": str(ui_port),
        "PLAYWRIGHT_REUSE_SERVERS": "0",
        "PLAYWRIGHT_WORKERS": str(workers),
        "PLAYWRIGHT_OUTPUT_DIR": str(run_dir / f"{name}-results"),
        "PLAYWRIGHT_BASE_URL": "",
        "EXPLORER_NEO4J_URI": database,
        "EXPLORER_PRODUCTION": "",
        # Set, even when empty, so that a .env file cannot point a test run at a hosted model.
        "EXPLORER_LLM_BASE_URL": model,
        "EXPLORER_LLM_MODEL": "",
        "EXPLORER_LLM_PROVIDER": "",
        "EXPLORER_LLM_API_KEY_ENV": "",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    command = ["npx", "playwright", "test", *[f"tests/{spec}.spec.ts" for spec in specs], *extra]
    return Step(name, command, FRONTEND, env)


def steps_for(tier: str, specs: list[str], run_dir: Path, workers: int) -> list[Step]:
    enriched, v4 = f"bolt://127.0.0.1:{PORTS['enriched']}", f"bolt://127.0.0.1:{PORTS['v4']}"
    if tier == "quick":
        steps = [
            pytest_step("quick-pytest", [], backend=False),
            pytest_step("quick-backend", ["backend/tests"]),
            Step("quick-cli", [python(), "-m", "scientific_network.cli", "validate", "--input", "tests/fixtures/synthetic_graph.json"], REPO, {"PYTHONPATH": str(REPO / "src"), "PYTHONDONTWRITEBYTECODE": "1"}),
            Step("quick-build", ["npm", "run", "build"], FRONTEND),
        ]
        if specs:
            command = ["npx", "playwright", "test", "-c", "playwright.contracts.config.ts", *[f"tests/{s}.spec.ts" for s in specs]]
            steps.append(Step("quick-contracts", command, FRONTEND, {"PLAYWRIGHT_OUTPUT_DIR": str(run_dir / "contracts-results")}))
        return steps
    if tier == "browser":
        steps = [
            pytest_step("browser-backend", ["backend/tests"], enriched=enriched),
            pytest_step("browser-rag-tools", ["tests/test_rag_tools.py"], enriched=enriched, backend=False),
        ]
        if specs:
            steps.append(playwright_step("browser-suites", specs, run_dir, workers, database=enriched, model=NO_MODEL, extra=("--grep-invert", LIVE_TAG)))
        return steps
    if tier == "live":
        if not specs:
            return []
        step = playwright_step("live-browser", specs, run_dir, 1, database=enriched, model=f"{LLM_URL}/v1", extra=("--grep", LIVE_TAG))
        step.env["NAVIGATOR_LLM_URL"] = f"{LLM_URL}/v1"  # the spec checks this address before it skips
        step.fail_on_skip = True
        return [step]
    steps = [pytest_step("v4-backend", ["backend/tests/test_integration.py"], v4=v4)]
    if specs:
        steps.append(playwright_step("v4-suites", specs, run_dir, workers, database=v4, model=NO_MODEL))
    return steps


def read_counts(output: str) -> dict[str, int]:
    """Test counts from a pytest or Playwright summary; empty for other commands."""
    plain = re.sub(r"\x1b\[[0-9;]*m", "", output)
    counts: dict[str, int] = {}
    for number, kind in re.findall(r"^\s+(\d+) (passed|failed|flaky|skipped|did not run|interrupted)\b", plain, re.M):
        counts[kind] = int(number)
    if counts:
        return counts
    summaries = [line for line in plain.splitlines() if re.search(r"\b(passed|failed|skipped|error)s?\b.* in [\d.]+s", line)]
    if summaries:
        for number, kind in re.findall(r"(\d+) (passed|failed|skipped|errors?)", summaries[-1]):
            counts[kind] = int(number)
    return counts


def run(step: Step, run_dir: Path) -> Outcome:
    log = run_dir / f"{step.name}.log"
    started = time.monotonic()
    with log.open("w", encoding="utf-8") as handle:
        code = subprocess.run(step.command, cwd=step.cwd, env={**os.environ, **step.env}, stdout=handle, stderr=subprocess.STDOUT, check=False).returncode
    counts = read_counts(log.read_text(encoding="utf-8", errors="replace"))
    ok = code == 0 and not (step.fail_on_skip and counts.get("skipped"))
    return Outcome(step, ok, counts, time.monotonic() - started, log)


def describe(outcome: Outcome) -> str:
    counts = ", ".join(f"{value} {key}" for key, value in outcome.counts.items())
    return f"  {'pass' if outcome.ok else 'FAIL'}  {outcome.step.name:18} {outcome.seconds:6.0f}s  {counts}"


def chosen_specs(tier: str, only: list[str]) -> list[str]:
    return [spec for spec in TIER_SPECS[tier] if not only or spec in only]


def not_run(requested: list[str], only: list[str], blocked: dict[str, list[str]]) -> list[str]:
    lines = []
    for tier in TIERS:
        what = f"browser tests tagged {LIVE_TAG} (they call the language model)" if tier == "live" else ", ".join(TIER_SPECS[tier])
        if tier not in requested:
            lines.append(f"tier {tier}: {what}" + ("" if tier == "live" else ", and its other steps"))
        elif tier in blocked:
            lines.append(f"tier {tier}: requested, but {' and '.join(blocked[tier])} did not answer")
        elif only:
            left_out = [spec for spec in TIER_SPECS[tier] if spec not in only]
            if left_out:
                lines.append(f"tier {tier}, left out by --only: {', '.join(left_out)}")
    return lines


def list_tiers() -> None:
    for tier, needs in TIERS.items():
        print(f"{tier:8} needs: {', '.join(SERVICES[n][0] for n in needs) or 'nothing'}")
        suffix = f" (only tests tagged {LIVE_TAG})" if tier == "live" else ""
        print(f"         specs: {', '.join(TIER_SPECS[tier])}{suffix}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tiers", nargs="*", help=f"any of: {', '.join(TIERS)}, all")
    parser.add_argument("--only", nargs="+", default=[], metavar="SPEC", help="run only these browser specs within the chosen tiers")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help=f"browser tests run in parallel in the browser and v4 tiers (default {DEFAULT_WORKERS}; use 1 to rule out parallelism after a failure)")
    parser.add_argument("--list", action="store_true", help="show the tiers and exit")
    args = parser.parse_args(argv)
    if args.list:
        list_tiers()
        return 0
    requested = list(TIERS) if "all" in args.tiers else args.tiers
    unknown = [t for t in requested if t not in TIERS]
    if not requested or unknown:
        parser.error(f"name at least one tier ({', '.join(TIERS)}, all)" + (f"; unknown: {', '.join(unknown)}" if unknown else ""))
    requested = [t for t in TIERS if t in requested]
    only = [name.removesuffix(".spec.ts") for name in args.only]
    selectable = {spec for tier in requested for spec in TIER_SPECS[tier]}
    if set(only) - selectable:
        parser.error(f"--only names specs outside the chosen tiers: {', '.join(sorted(set(only) - selectable))}")

    run_dir = REPO / "reports" / "runs" / "tests" / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    run_dir.mkdir(parents=True, exist_ok=True)
    outcomes: list[Outcome] = []
    blocked: dict[str, list[str]] = {}
    started = time.monotonic()
    for tier in requested:
        missing = [need for need in TIERS[tier] if not available(need)]
        if missing:
            blocked[tier] = [SERVICES[need][0] for need in missing]
            print(f"{tier}: cannot run. Start first: {'; '.join(SERVICES[need][1] for need in missing)}", flush=True)
            continue
        specs = chosen_specs(tier, only)
        if tier == "live" and not specs:
            continue  # --only chose no spec with a live test; not_run() reports it
        print(f"{tier}:", flush=True)
        steps = steps_for(tier, specs, run_dir, args.workers)
        if tier == "quick":
            with ThreadPoolExecutor(max_workers=len(steps)) as pool:
                finished = list(pool.map(lambda s: run(s, run_dir), steps))
            for outcome in finished:
                print(describe(outcome), flush=True)
        else:
            finished = []
            for step in steps:
                finished.append(run(step, run_dir))
                print(describe(finished[-1]), flush=True)
        outcomes += finished

    failed = [o for o in outcomes if not o.ok]
    summary = [f"\n{len(outcomes) - len(failed)} of {len(outcomes)} steps passed in {time.monotonic() - started:.0f}s"]
    summary += [f"failed: {o.step.name}, see {o.log.relative_to(REPO)}" for o in failed]
    skipped = [f"{o.step.name} {o.counts['skipped']}" for o in outcomes if o.counts.get("skipped")]
    if skipped:
        summary.append(f"tests skipped inside steps that ran: {', '.join(skipped)}")
    missed = not_run(requested, only, blocked)
    summary.append("not run:" if missed else "not run: nothing")
    summary += [f"  - {line}" for line in missed]
    text = "\n".join(summary)
    print(text)
    (run_dir / "summary.txt").write_text("\n".join(describe(o) for o in outcomes) + "\n" + text + "\n", encoding="utf-8")
    return 1 if failed or blocked or not outcomes else 0


if __name__ == "__main__":
    sys.exit(main())
