"""The tiered runner must not lose a browser spec, and its reports must say what did not run."""

import importlib.util
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "apps" / "research-explorer" / "frontend"

_spec = importlib.util.spec_from_file_location("run_tests", ROOT / "apps" / "research-explorer" / "scripts" / "run_tests.py")
runner = importlib.util.module_from_spec(_spec)
sys.modules["run_tests"] = runner
_spec.loader.exec_module(runner)


def test_every_browser_spec_is_in_exactly_one_group():
    on_disk = sorted(p.name.removesuffix(".spec.ts") for p in (FRONTEND / "tests").glob("*.spec.ts"))
    grouped = [*runner.CONTRACT_SPECS, *runner.ENRICHED_SPECS, *runner.V4_SPECS]
    assert sorted(grouped) == on_disk, "add a new spec to one group in run_tests.py"
    assert len(grouped) == len(set(grouped))


def test_contract_group_matches_the_browser_free_config():
    config = (FRONTEND / "playwright.contracts.config.ts").read_text(encoding="utf-8")
    listed = re.search(r"testMatch:\s*\[([^\]]*)\]", config).group(1)
    assert sorted(re.findall(r'"([a-z0-9-]+)\.spec\.ts"', listed)) == sorted(runner.CONTRACT_SPECS)


def test_a_test_that_calls_the_model_is_tagged_for_the_live_tier():
    assert runner.TIER_SPECS["live"] == ("navigator",)


def test_browser_tiers_start_their_own_servers_and_keep_the_model_out(tmp_path):
    step = runner.steps_for("browser", ["conversation"], tmp_path, 3)[-1]
    assert step.env["PLAYWRIGHT_REUSE_SERVERS"] == "0"
    assert step.env["EXPLORER_LLM_BASE_URL"] == runner.NO_MODEL
    assert step.env["EXPLORER_LLM_PROVIDER"] == "" and step.env["EXPLORER_PRODUCTION"] == ""
    assert step.command[-2:] == ["--grep-invert", "@live"]
    live = runner.steps_for("live", ["navigator"], tmp_path, 3)[0]
    assert live.env["PLAYWRIGHT_WORKERS"] == "1" and live.fail_on_skip
    assert live.env["EXPLORER_LLM_BASE_URL"] == live.env["NAVIGATOR_LLM_URL"] == f"{runner.LLM_URL}/v1"


def test_quick_tier_points_no_test_at_a_database(tmp_path):
    for step in runner.steps_for("quick", list(runner.CONTRACT_SPECS), tmp_path, 1):
        if "pytest" in step.command:
            assert step.env["EXPLORER_NEO4J_URI"] == step.env["EXPLORER_ENRICHED_NEO4J_URI"] == runner.NOWHERE


def test_report_lists_every_tier_and_spec_that_did_not_run():
    text = "\n".join(runner.not_run(["browser"], ["conversation"], {}))
    for tier in ("quick", "live", "v4"):
        assert f"tier {tier}:" in text
    assert "left out by --only" in text and "walk-canvas" in text and "conversation" not in text.split("left out by --only")[1].split("\n")[0]
    blocked = runner.not_run(list(runner.TIERS), [], {"v4": ["Neo4j v4 on 7689"]})
    assert blocked == ["tier v4: requested, but Neo4j v4 on 7689 did not answer"]


def test_counts_are_read_from_both_test_tools():
    playwright = "  1) failure text\n\n  1 failed\n    [chromium] x\n  2 skipped\n  6 passed (47.8s)\n"
    assert runner.read_counts(playwright) == {"failed": 1, "skipped": 2, "passed": 6}
    assert runner.read_counts("....\n811 passed, 1 skipped, 1 warning in 26.38s\n") == {"passed": 811, "skipped": 1}
    assert runner.read_counts("vite build\n") == {}
