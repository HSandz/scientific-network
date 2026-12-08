"""Render Ask request bodies and replay recorded calls without generation."""

import argparse
import copy
import json
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

from ask_capability_eval import assess
from ask_regression import ROOT, SETS, jsonl, setup_in_process
from scientific_network.rag import agent, answer, conversation
from scientific_network.rag.catalog import TOOLS, ToolContext
from scientific_network.rag.linking import SUBJECT_LABELS

try:
    from scientific_network.rag.constraints import apply_scope, missing_scope, scope_sentence
except ModuleNotFoundError as error:
    if error.name != "scientific_network.rag.constraints":
        raise
    apply_scope = None


class Captured(Exception):
    """Stop execution as soon as the request is assembled."""


class Render:
    def __init__(self, client):
        self.client = client
        self.request = None

    def complete(self, *, prompt_version, system, user, schema=None, schema_name="answer", max_tokens=None):
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        body = self.client._body(messages, schema, schema_name, max_tokens)
        self.request = json.dumps([prompt_version, body], ensure_ascii=False, separators=(",", ":"))
        raise Captured


def first_request(record, service):
    render = Render(service._get_llm())
    try:
        list(agent.stream_ask(
            record["question"], history=record.get("history"), mode=record.get("mode", "auto"),
            toolset=service._get_toolset(), llm=render,
        ))
    except Captured:
        return render.request
    raise AssertionError(f"No first planner request for {record['id']}")


def writer_request(record, steps, selected, service, *, capability=False):
    if not steps or not capability and "writer_attempts" not in record["final"].get("agent", {}):
        return None
    render = Render(service._get_llm())
    final = record["final"]
    try:
        answer.write_answer(
            record["question"], selected or [s for s in steps if s["tool"] != "find"], render,
            final_numbers={s["step"] for s in selected}, language=final.get("language", "en"),
            standalone=final.get("read_as"), assumptions=final.get("assumptions"),
        )
    except Captured:
        return render.request
    raise AssertionError(f"No writer request for {record['id']}")


def call_args(step, results):
    args = copy.deepcopy(step["args"])
    sets = {item["argument"]: item for item in step.get("input_sets", ())}
    for key in ("entity_ids", "node_id"):
        count = args.pop(f"{key}_count", None)
        if count is None:
            continue
        source = sets.get(key)
        if source is None:
            raise ValueError(f"step {step['step']} has a truncated {key} with no recorded source")
        ids = results[source["step"] - 1].ids
        if len(ids) != count or ids[:len(args[key])] != args[key]:
            raise ValueError(f"step {step['step']} source no longer matches the recorded {key}")
        args[key] = ids
    # R22b captured executed calls. Only undo injections whose values were recorded.
    for key in ("country", "sector"):
        if key in step.get("scope_rewrites", {}):
            args.get("filters", {}).pop(key, None)
    return args


def render_planner_step(record, run, service, *, earlier: str, mentions: str, round_number: int) -> str:
    render = Render(service._get_llm())
    forced = agent._MODE_TOOLS.get(record.get("mode", "auto"))
    parts = [
        f"Conversation so far:\n{earlier}\nFor a follow-up, keep the applied constraints from 'ran' "
        "in your calls, changing or dropping only what the new message changes."
    ] if earlier else []
    if mentions:
        parts.append(f"Available name matches (copy only the id field for entity ID arguments):\n{mentions}")
    parts.append(f"Message: {record['question']}")
    if forced:
        parts.append(f"The user asked for the {forced} view: call {forced}.")
    if run.steps or run.problems:
        parts.append(f"Results so far:\n{run.observations()}")
        calls_used = len(run.steps)
        parts.append(
            f"You have {agent.MAX_CALLS - calls_used} more calls in {agent.MAX_ROUNDS - round_number + 1} more replies."
        )
    try:
        render.complete(
            prompt_version=f"{agent.AGENT_PROMPT_VERSION}-evidence",
            system=agent.system_prompt(),
            user="\n\n".join(parts),
            schema=agent.decision_schema(bool(run.steps)),
            schema_name="decision",
            max_tokens=agent.DECISION_MAX_TOKENS,
        )
    except Captured:
        return render.request
    raise AssertionError(f"No planner request rendered for {record['id']} round {round_number}")


def replay(record, service, *, capability=False):
    final = record["final"]
    context = ToolContext(
        toolset=service._get_toolset(), llm=Render(service._get_llm()),
        question=final.get("read_as") or record["question"],
    )
    history = list(record.get("history") or [])[-conversation.HISTORY_MAX_TURNS:]
    run = agent._Run(context, history)
    earlier = conversation.history_text(history, run.known) if history else ""
    mentions = run.mention_context(record["question"])
    conditions = getattr(run, "conditions", None)
    detected = {} if conditions is None else {
        **conditions.filters,
        **({"grouping": conditions.grouping} if conditions.grouping else {}),
        **({"unsupported": conditions.unsupported} if conditions.unsupported else {}),
    }
    if capability and conditions.unsupported:
        # The stored R22b guard returned before making a call. Exercise the current
        # guard with a scripted decision, while still assembling the real request.
        scripted = SimpleNamespace(complete=lambda **_: SimpleNamespace(parsed=None))
        guarded = agent.run_ask(record["question"], toolset=context.toolset, llm=scripted)
        return {"detected": detected, "guarded": guarded}

    snapshots = []
    planner_rounds = []
    for old in final.get("steps", ()):
        tool = old["tool"]
        if tool == "search_communities" or old["status"] in {"skipped", "unsupported", "error"}:
            # A community finding includes generative map/reduce output. Failed
            # attempts may omit validated input. Use the exact recorded observation.
            snapshots.append(old["step"])
            run.steps.append(old)
            run.results.append(None)
            if not capability:
                planner_rounds.append(
                    render_planner_step(
                        record, run, service,
                        earlier=earlier, mentions=mentions, round_number=len(planner_rounds) + 2,
                    )
                )
            continue
        if tool == "search_text":
            context.vector_store = service._get_vector_store()
            context.embed_fn = service._get_embed_fn()
        args = call_args(old, run.results)
        rewrites = {}
        if apply_scope:
            tool, args, rewrites = apply_scope(conditions, tool, args)
            if old.get("scope_rewrites", {}).get("by") == args.get("by") and "by" in old.get("scope_rewrites", {}):
                # Keep the stored grouping if its pre-rewrite spelling was not captured.
                rewrites.setdefault("by", args["by"])
            if old.get("scope_rewrites", {}).get("output") == "paper_total":
                rewrites.setdefault("output", "paper_total")
        flags = {}
        if tool == "aggregate" and any(r["argument"] == "entity_ids" for r in old.get("input_sets", ())):
            flags["found_set"] = True
        result = TOOLS[tool].run(context, args, **flags)
        if tool == "find" and not result.ambiguous and len(result.rows) == 1 and result.rows[0].get("type") in SUBJECT_LABELS:
            context.found_subjects = (*context.found_subjects, result.rows[0]["id"])
        step = run._record(
            old["step"], tool, args, set(old.get("depends_on", ())),
            "empty" if result.empty else "ok", result.note, result,
        )
        if rewrites:
            step["scope_rewrites"] = rewrites
        if not capability:
            planner_rounds.append(
                render_planner_step(
                    record, run, service,
                    earlier=earlier, mentions=mentions, round_number=len(planner_rounds) + 2,
                )
            )
    selected = conversation.select_answer_steps(run.steps, final.get("answer_steps"))
    if capability:
        if missing_scope(conditions, selected):
            selected = []
        return {
            "detected": detected, "steps": selected, "scopes": scope_sentence(selected, "en"),
            "writer": (writer_request(record, run.steps, selected, service, capability=True)
                       if selected and not conditions.paper_total else None),
            "no_stored_calls": not final.get("steps"),
        }
    return {
        "detected": detected, "snapshots": snapshots,
        "planner_rounds": planner_rounds,
        "writer": writer_request(record, run.steps, selected, service),
    }


def capability_result(case, evidence):
    if "guarded" in evidence:
        return assess(case, evidence["guarded"])
    steps = evidence["steps"]
    nums = {step["step"] for step in steps}
    return assess(case, {
        "answer": answer.render_results(steps, nums, "en") if steps else "",
        "steps": steps, "answer_steps": sorted(nums),
    })


def run_checks(args, service):
    baseline_cap_path = args.records / "r22/baseline-cap/payloads.jsonl"
    baseline_cap = {record["id"]: record for record in jsonl(baseline_cap_path)} if apply_scope else {}
    specs = [
        ("dev", SETS / "dev-v1.1.jsonl", args.records / "r18/a-retry-dev/payloads.jsonl"),
        ("conversation", SETS / "conv-dev-v1.1.jsonl", args.records / "r22b/baseline-conv/payloads.jsonl"),
        ("global", ROOT / "data/manifests/global-dev-v1/ask-suite.jsonl", None),
        ("capability", SETS / "capability-dev-v1.jsonl", args.records / "r22b/retry-cap/payloads.jsonl"),
    ]
    evidence = {}
    for group, suite, receipts in specs:
        cases = jsonl(suite)
        records = jsonl(receipts) if receipts else cases
        if group == "capability" and apply_scope is None:
            records = cases
        rows = []
        for case, record in zip(cases, records, strict=True):
            if (case["id"], case["question"]) != (record["id"], record["question"]):
                raise ValueError(f"{group} record does not match {case['id']}")
            row = {"id": case["id"], "question": case["question"], "planner": first_request(record, service)}
            if group in {"dev", "conversation"} or group == "capability" and apply_scope:
                if group == "capability" and not case["expect"].get("unsupported") and not record["final"].get("steps"):
                    record = baseline_cap[case["id"]]
                    if record["question"] != case["question"]:
                        raise ValueError(f"Baseline capability record does not match {case['id']}")
                    row["replay_source"] = "r22/baseline-cap"
                try:
                    evaluated = replay(record, service, capability=group == "capability")
                    row.update(evaluated)
                    if group == "capability":
                        row.update(capability_result(case, evaluated))
                except ValueError as error:
                    row["replay_error"] = str(error)
            rows.append(row)
        print(group, len(rows), flush=True)
        evidence[group] = rows
    return evidence


def compare(base, candidate):
    report = {}
    for group, rows in candidate.items():
        original = base[group]
        pairs = list(zip(original, rows, strict=True))
        if any(a["id"] != b["id"] for a, b in pairs):
            raise ValueError(f"Different case IDs in {group}")
        findings = {"planner_count": len(rows),
                    "planner_differences": [b["id"] for a, b in pairs if a["planner"] != b["planner"]]}
        if group in {"dev", "conversation"}:
            unchanged = [(a, b) for a, b in pairs if not b.get("detected") and "replay_error" not in b and "replay_error" not in a]
            round_diffs = []
            for a, b in unchanged:
                ar = a.get("planner_rounds") or []
                br = b.get("planner_rounds") or []
                if len(ar) != len(br):
                    round_diffs.append({"id": b["id"], "reason": "count", "base": len(ar), "cand": len(br)})
                else:
                    for idx, (ra, rb) in enumerate(zip(ar, br), start=2):
                        if ra != rb:
                            round_diffs.append({"id": b["id"], "round": idx})
            findings.update(
                firings=[{k: b[k] for k in ("id", "question", "detected")} for _, b in pairs if b.get("detected")],
                planner_round_count=sum(len(b.get("planner_rounds") or []) for _, b in unchanged),
                planner_round_differences=round_diffs,
                writer_count=sum(a.get("writer") is not None or b.get("writer") is not None for a, b in unchanged),
                no_writer_count=sum(a.get("writer") is None and b.get("writer") is None for a, b in unchanged),
                writer_differences=[b["id"] for a, b in unchanged if a.get("writer") != b.get("writer")],
                replay_errors={b["id"]: b.get("replay_error") or a.get("replay_error")
                               for a, b in pairs if "replay_error" in a or "replay_error" in b},
                snapshot_cases=[b["id"] for _, b in pairs if b.get("snapshots")],
            )
        if group == "capability":
            findings.update(
                passed=sum(row.get("passed", False) for row in rows),
                failed=[row["id"] for row in rows if not row.get("passed") and not row.get("no_stored_calls")],
                substitutions=[row["id"] for row in rows if row.get("substituted")],
                no_stored_calls=[row["id"] for row in rows if row.get("no_stored_calls")],
                baseline_plan_cases=[row["id"] for row in rows if row.get("replay_source") == "r22/baseline-cap"],
            )
        report[group] = findings
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    with ExitStack() as stack:
        service, repository = setup_in_process("http://127.0.0.1:8081")
        stack.callback(repository.close)
        stack.callback(service.close)
        assert repository.verify_inventory()["database_verified"]
        evidence = run_checks(args, service)
    args.out.write_text(json.dumps(evidence, ensure_ascii=False) + "\n")
    if args.baseline:
        report = compare(json.loads(args.baseline.read_bytes()), evidence)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if any(v["planner_differences"] or v.get("planner_round_differences") or v.get("writer_differences")
               or v.get("replay_errors") or v.get("failed") or v.get("substitutions")
               for v in report.values()):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
