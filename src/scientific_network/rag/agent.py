"""One bounded tool-use loop answers every question (D047).

Each round the model reads the message, the conversation context and the results so far,
and replies with one decision: call tools, answer, ask to clarify, or decline. The loop
checks the calls against the tool catalog, runs them read-only, and gives the results
back, until the model says the results are enough or a bound is reached. One writer then
answers from the results. Nothing here depends on what a question is about or how it is
worded; understanding it is the model's job.

The generic rules the loop enforces:

* arguments must satisfy the tool's parameters; what is wrong is reported back to the model;
* an ID must come from a tool result, the conversation or a choice the person made;
* people who share a name are never picked between: the person chooses;
* an identical call is not run twice, and rounds, calls and time are bounded.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from pathlib import Path
import re
import time
from typing import Any, Callable, Iterator

from scientific_network.rag import conversation
from scientific_network.rag.answer import (
    ANSWER_PROMPT_VERSION,
    label_answer_evidence,
    message,
    numbers_in,
    render_step_items,
    unsupported_numbers,
    write_answer,
    display_row,
)
from scientific_network.rag.catalog import (
    TOOLS,
    ToolContext,
    catalog_text,
    filed_by_kind,
    id_arguments,
    looks_like_id,
    prepare_args,
    rewrite_ids,
    tool_call_schema,
)
from scientific_network.rag.linking import SUBJECT_LABELS, linked_subject_ids
from scientific_network.rag.llm import InvalidJSONError, LLMError
from scientific_network.rag.tools import RAGToolset, ToolResult, UnsupportedRequest

logger = logging.getLogger(__name__)

AGENT_PROMPT_VERSION = "ask-agent-v1"
MAX_ROUNDS = 5
MAX_CALLS = 8
MAX_CALLS_PER_ROUND = 4
#: No further round starts after this long; the answer is written from what there is.
TIME_BUDGET_S = 120.0
DECISION_MAX_TOKENS = 600

#: What one step entry sent to the app carries.
TRACE_ROWS = 50
TRACE_IDS = 50
TRACE_EVIDENCE = 30
# A short reference can expand to the backend's largest supported neighborhood.
MAX_ENTITY_ARGUMENTS = 20_000
_OBSERVED_ROWS = 8
_OBSERVED_ROWS_EARLIER = 3
_OBSERVATION_CHARS = 5500

#: The view the app lets a person force. The tool then runs on the question whatever the model chose.
_MODE_TOOLS = {"local": "search_text", "global": "search_communities"}
_ROLE_PRIORITY = {"result": 4, "anchor": 3, "comparison": 2, "connector": 1, "evidence": 0}
#: What an entity of a step that only fed a later one is in the answer's graph.
_INTERMEDIATE_ROLE = {"result": "connector", "comparison": "evidence"}
_ROLE_FACTS = ("rank", "value", "metric", "metric_label")
_FIXED_IDS = frozenset({"venue:aaai", "venue:ijcai"})
_REF_RE = re.compile(r"^\$step(\d+)(?:\.(ids|first_id|paper_ids))?(?:\[(\d+)\])?$")

_ROW_REF = re.compile(r"^\$row([1-9]|10)$")

DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["language", "question", "action", "calls", "then", "message", "answer_steps"],
    "properties": {
        "language": {"type": "string"},
        "question": {"type": "string"},
        "action": {"type": "string", "enum": ["call_tools", "answer", "clarify", "decline"]},
        "calls": {
            "type": "array",
            "maxItems": MAX_CALLS_PER_ROUND,
            "items": tool_call_schema(),
        },
        "then": {"type": "string", "enum": ["answer", "continue"]},
        "answer_steps": {"type": "array", "maxItems": MAX_CALLS, "items": {"type": "integer", "minimum": 1}},
        "message": {"type": "string"},
    },
}


def decision_schema(retrieved: bool, *, reconsidering: bool = False, page: bool = False,
                    history: bool = False, new_subject: bool = False) -> dict[str, Any]:
    """Keep ordinary decisions unchanged and require an exact size on a replay."""
    if retrieved and not (reconsidering or page or history):
        return DECISION_SCHEMA
    properties = DECISION_SCHEMA["properties"]
    unavailable = set() if retrieved else {"answer"}
    if reconsidering:
        unavailable.add("clarify")
    actions = [a for a in properties["action"]["enum"] if a not in unavailable]
    fields = {**properties, "action": {"type": "string", "enum": actions}}
    if history:
        fields["calls"] = {**fields["calls"], "items": tool_call_schema(history=True)}
    if new_subject:
        fields["refers_back"] = {"type": "boolean"}
    if page:
        actions.extend(("replay", "replay_all"))
        fields["page_size"] = {"type": "integer", "minimum": 1, "maximum": conversation.PAGE_MAX}
    return {**DECISION_SCHEMA, "properties": fields}


def system_prompt() -> str:
    return (
        "You answer questions about AAAI and IJCAI main-track papers from 2021 to 2025 (papers, researchers, "
        "organizations, topics, methods, tasks, datasets, citations, collaborations, trends) by calling read-only "
        "tools on a graph of them. You never answer from your own knowledge.\n"
        "Reply with ONE JSON object:\n"
        '{"language": language code of the message, "question": the message as one self-contained question, '
        '"action": "call_tools"|"answer"|"clarify"|"decline", "calls": [{"tool": name, "args": {...}}], '
        '"then": "answer"|"continue", "message": text}\n'
        "- call_tools: run 'calls' in order. Include the query that answers the question in the same reply as "
        "the lookups it needs. then='answer' if the results will be enough to answer, 'continue' if you must "
        "read them before deciding what to do next.\n"
        "- answer: the results so far are enough, or show that the question cannot be answered.\n"
        "- Include answer_steps as the step numbers that directly answer the question whenever action or then "
        "is answer, or use an empty array otherwise. Exclude name lookups, abandoned attempts and steps used only as inputs. "
        "Check the restrictions in each selected step. When a call was corrected, select its replacement. "
        "If you already tried several interpretations and need to see the new results to choose, use then=continue. "
        "Put the main measure first.\n"
        "- clarify: the question cannot be run as asked; put one short question in 'message', in the user's language.\n"
        "- decline: not a request about these papers (a greeting, thanks, a question about you, an unrelated "
        "request); reply in 'message' in at most two sentences, in the user's language, stating no facts or numbers.\n"
        "Any request about research is in scope even if vague; if the tools cannot answer it, try them or say so.\n"
        "Rules:\n"
        "- Arguments named ID take whole graph IDs such as method:Q123, from results or the conversation. Get a named entity's ID with find. "
        "Never write a name where an ID goes and never make up an ID.\n"
        "- To pass a whole set, write entity_ids:[\"$step1.ids\"] (including rows not shown). Use \"$step1.ids[0]\" "
        "for just the first ID. Steps are numbered in call order within this turn.\n"
        "- Keep every restriction the question states (years, venue, subject, organization, person) in the "
        "arguments, and add none it does not state.\n"
        "- Use neighbors for collaborators and coauthors ranked by shared papers. If asked to measure something "
        "about those partners, pass the neighbor step's entire set as entity_ids:[\"$stepN.ids\"].\n"
        "- If a call fails or finds nothing, fix its arguments or try another tool. Never answer a different "
        "question instead.\n"
        "- 'question' is where you resolve the conversation: replace every reference to it (it, they, those, "
        "that one, a numbered place such as the third one, 'what about ...') with the names meant; a numbered "
        "place is that number in the latest turn's list. Keep earlier restrictions unless the message replaces "
        "them. Never ask for something the conversation already says. A message that stands alone takes nothing "
        "from the conversation. Run the earlier call shown under 'ran' again if the follow-up needs its whole set, "
        "then pass its new $stepN.ids to the next query. To change a result, rerun the call with the requested changes.\n"
        "- The collection IS the AAAI and IJCAI papers: filter by venue only when the question names one of the "
        "two and not the other.\n"
        "Example of the form, for 'How many papers of <organization> use <method>?': calls "
        '[{"tool":"find","args":{"text":"<organization>","entity_type":"Organization"}},'
        '{"tool":"find","args":{"text":"<method>","entity_type":"Method"}},'
        '{"tool":"papers","args":{"filters":{"organization_id":["$step1.ids[0]"],"method_id":["$step2.ids[0]"]}}}]'
        ', then "answer".\n'
        "Tools (* = required):\n" + catalog_text()
    )


class _Ambiguous(Exception):
    def __init__(self, mention: str, candidates: list[dict[str, Any]]) -> None:
        super().__init__(mention)
        self.mention = mention
        self.candidates = candidates


def _page_result(result: ToolResult, offset: int, limit: int, *, capped: bool) -> ToolResult:
    """Page a bounded ordered prefix and keep evidence only for the selected window."""
    rows = result.rows[offset:offset + limit]
    ids = [row["id"] for row in rows if row.get("id")]
    papers = {p for row in rows for p in row.get("paper_ids") or []} | {i for i in ids if i.startswith("paper:")}
    end = offset + len(rows)
    # ponytail: reuse bounded prefix readers until a tool needs to page beyond its existing cap.
    return result.model_copy(update={
        "rows": rows, "context_rows": [], "ids": ids,
        "paper_ids": sorted(papers)[:100], "evidence_ids": [],
        "subgraph_nodes": [], "subgraph_edges": [], "empty": not rows,
        "details": {**result.details, "page_start": offset, "page_end": end, "page_capped": capped},
        "note": f"Continued the previous query from position {offset + 1} through {end}."
                if rows else "The previous query has no further rows within the supported limit.",
    })


class _Run:
    """The state of one question: what ran, what it returned, and which IDs are known."""

    def __init__(self, context: ToolContext, history: list[dict[str, Any]]) -> None:
        self.context = context
        self.history = history
        self.known = conversation.known_entities(history, context.toolset) if history else {}
        self.names: dict[str, dict[str, str]] = dict(self.known)
        self.allowed_ids: set[str] = set(self.known) | _FIXED_IDS | set(context.chosen.values())
        if context.chosen:
            for node in context.toolset.backend.get_nodes_by_ids(list(context.chosen.values())):
                self.names[node["id"]] = {"name": node["name"], "type": node["label"]}
        self.steps: list[dict[str, Any]] = []
        self.results: list[ToolResult | None] = []
        #: ID -> the step that first returned it.
        self.provider: dict[str, int] = {}
        #: ID of one of several same-named people -> (the name asked for, the candidates).
        self.same_name: dict[str, tuple[str, list[dict[str, Any]]]] = {}
        self.seen_calls: dict[str, int] = {}
        #: Problems with calls that never ran, for the model to correct.
        self.problems: list[str] = []
        self.used_ids: list[str] = []
        self.calls_made = 0
        #: Step -> the IDs the model was shown of a result that holds more than those.
        self.shown: dict[int, set[str]] = {}
        #: What the user and the conversation have said, for restrictions that must have been stated.
        self.said = ""
        #: Assumptions stated by the planner when interpreting an underspecified question.
        self.assumptions: list[str] = []
        self.mentioned_scope: dict[str, Any] = defaultdict(list)
        self.ordinals: set[int] = set()
        self.scope = (history[-1].get("scope") or {}) if history else {}
        self.scope = {key: value for key, value in self.scope.items()
                      if value is not None and (
                          not key.endswith(("_id", "_all"))
                          or (isinstance(value, list) and all(v in self.known for v in value))
                      )}

    def mention_context(self, question: str) -> str:
        records = []
        hits = self.context.toolset.find_mentions(question)
        self.context.text_subjects = linked_subject_ids(hits)
        for hit in hits:
            matches = []
            if self.history and not hit["ambiguous"] and hit["candidates"]:
                first = hit["candidates"][0]
                kind = first["label"].casefold()
                if first["label"] in SUBJECT_LABELS or kind == "organization":
                    self.mentioned_scope[f"{kind}_id"].append(first["id"])
                elif kind == "venue":
                    self.mentioned_scope["venue"].append(first["id"].split(":", 1)[-1].upper())
            for row in hit["candidates"][:3]:
                entity_id = row["id"]
                if row["label"] == "Venue":
                    matches.append({"filters": {"venue": entity_id.split(":", 1)[-1].upper()}})
                    continue
                self.names[entity_id] = {"name": row["name"], "type": row["label"]}
                self.allowed_ids.add(entity_id)
                if hit["ambiguous"] and hit["text"].casefold() not in self.context.chosen:
                    self.same_name[entity_id] = (hit["text"], hit["candidates"])
                matches.append({"id": entity_id, "name": row["name"], "type": row["label"]})
            records.append({"mention": hit["text"], "matches": matches})
        return json.dumps(records, ensure_ascii=False, separators=(",", ":")) if records else ""

    # ── references and checks ───────────────────────────────────────────────
    def _referenced(self, value: Any) -> set[int]:
        if isinstance(value, str):
            found = _REF_RE.match(value)
            return {int(found.group(1))} if found else set()
        if isinstance(value, dict):
            value = list(value.values())
        if isinstance(value, list):
            return set().union(*(self._referenced(v) for v in value)) if value else set()
        return set()

    def _resolve(self, value: Any) -> Any:
        if isinstance(value, str):
            if row := _ROW_REF.fullmatch(value):
                position = int(row[1])
                referent = conversation.tied_position(self.history, position, self.known)
                if not referent or referent[0] not in self.known:
                    raise UnsupportedRequest(f"The previous answer has no graph entity at position {position}.")
                self.ordinals.add(position)
                return referent[0]
            found = _REF_RE.match(value)
            if not found:
                return value
            number, attribute = int(found.group(1)), found.group(2) or "ids"
            if not 1 <= number <= len(self.results):
                raise UnsupportedRequest(f"{value} does not refer to an earlier step.")
            previous = self.results[number - 1]
            if previous is None or previous.empty:
                raise LookupError(number)
            values = list(previous.paper_ids if attribute == "paper_ids" else previous.ids)
            if previous.tool == "find" and previous.ambiguous:
                raise _Ambiguous(previous.args["text"], previous.rows)
            if attribute == "first_id":
                return values[0]
            if found.group(3) is None:
                # All of what a lookup of one name returned would be every near match of it.
                return values[0] if previous.tool == "find" else values
            position = int(found.group(3))
            if position >= len(values):
                raise UnsupportedRequest(f"Step {number} returned {len(values)} result(s), so there is no number {position + 1}.")
            return values[position]
        if isinstance(value, list):
            out: list[Any] = []
            for item in value:
                resolved = self._resolve(item)
                out.extend(resolved) if isinstance(resolved, list) and isinstance(item, str) else out.append(resolved)
            return out
        if isinstance(value, dict):
            return {k: self._resolve(v) for k, v in value.items()}
        return value

    def _whole_id(self, value: str) -> str:
        """An ID written without its kind ("Q42" for "method:Q42"), when exactly one known ID ends that way."""
        if looks_like_id(value):
            return value
        matches = [known for known in self.allowed_ids if known.split(":", 1)[-1] == value]
        return matches[0] if len(matches) == 1 else value

    def _check_ids(self, tool: str, args: dict[str, Any]) -> None:
        ids = id_arguments(tool, args)
        if len(ids) > MAX_ENTITY_ARGUMENTS:
            raise UnsupportedRequest(f"Call exceeds {MAX_ENTITY_ARGUMENTS} entity IDs. Narrow the source set.")
        for parameter, value in ids:
            if not looks_like_id(value):
                raise UnsupportedRequest(f"{parameter} needs a graph ID, but {value!r} is a name. Use find first.")
            if value not in self.allowed_ids:
                raise UnsupportedRequest(f"{value!r} was not returned by any tool or the conversation. Use find first.")
        for _, value in ids:
            if value in self.same_name and value not in self.context.chosen.values() and value not in self.known:
                raise _Ambiguous(*self.same_name[value])

    def _consumed_sets(self, tool: str, args: dict[str, Any], dependencies: set[int]) -> list[dict[str, Any]]:
        """Record membership proven against the complete tool arguments before trace truncation."""
        inputs = defaultdict(set)
        filters = args.get("filters") or {}
        for key, entity_id in id_arguments(tool, args):
            if key in ("entity_ids", "node_id") or key in filters:
                inputs[key].add(entity_id)
        consumed = []
        for number in sorted(dependencies):
            if not 1 <= number <= len(self.results):
                continue
            source = self.results[number - 1]
            if source is None or source.tool == "find":
                continue
            entity_ids = set(source.ids)
            for key, entities in inputs.items():
                if entity_ids and entity_ids <= entities:
                    consumed.append({"step": number, "argument": key, "count": len(entity_ids)})
        return consumed

    def _is_found_set(self, raw: Any) -> bool:
        """Whether ``raw`` hands on the whole result of a relationship search, such as all collaborators."""
        values = raw if isinstance(raw, list) else [raw]
        if len(values) != 1 or not isinstance(values[0], str):
            return False
        found = _REF_RE.match(values[0])
        if not found or found.group(3) is not None or found.group(2) == "first_id":
            return False
        index = int(found.group(1)) - 1
        result = self.results[index] if 0 <= index < len(self.results) else None
        return result is not None and result.result_kind == "neighborhood"

    # ── repairs ─────────────────────────────────────────────────────────────
    def _whole_results(self, raw_args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """A list that is exactly the rows shown of a longer result was copied to mean all of it,
        also when the entities that result started from were added to it."""
        out, notes = dict(raw_args), []
        for key in ("entity_ids", "node_id"):
            values = out.get(key)
            if not isinstance(values, list) or len(values) < 3 or not all(isinstance(v, str) for v in values):
                continue
            for number, shown in self.shown.items():
                started_from = {v for _, v in id_arguments(self.steps[number - 1]["tool"], self.steps[number - 1]["args"])}
                extras = [v for v in values if v not in shown]
                if shown <= set(values) and set(extras) <= started_from:
                    out[key] = [f"$step{number}.ids", *extras]
                    source = self.results[number - 1]
                    notes.append(
                        f"Covers all {len(source.ids)} results of step {number} ({source.title}); "
                        f"the call listed only the {len(shown)} it had been shown."
                    )
                    break
        return out, notes

    def _stated_venues(self, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """A venue narrows the collection only if someone named it."""
        filters = args.get("filters")
        if not isinstance(filters, dict) or not filters.get("venue"):
            return args, []
        venues = filters["venue"] if isinstance(filters["venue"], list) else [filters["venue"]]
        said = self.said.casefold()
        stated = [v for v in venues if str(v).split(":")[-1].casefold() in said]
        if len(stated) == len(venues):
            return args, []
        kept = {k: v for k, v in filters.items() if k != "venue"}
        if stated:
            kept["venue"] = stated
        dropped = ", ".join(str(v) for v in venues if v not in stated)
        return {**args, "filters": kept}, [f"The venue filter {dropped} was not applied: no message names it."]

    # ── running ─────────────────────────────────────────────────────────────
    def call(
        self, tool: str, raw_args: dict[str, Any], *, page_start: int | None = None,
        page_capped: bool = False, carry_scope: bool = False,
    ) -> dict[str, Any] | None:
        """Run one call. Returns its step, or None when it could not be run as written."""
        self.calls_made += 1
        number = len(self.steps) + 1
        raw_args, repairs = self._whole_results(raw_args) if page_start is None else (raw_args, [])
        depends = self._referenced(raw_args)
        try:
            try:
                resolved = self._resolve(raw_args)
            except LookupError as missing:
                return self._record(number, tool, raw_args, depends, "skipped",
                                    f"Not run, because step {missing.args[0]} returned nothing.")
            if carry_scope and tool in TOOLS:
                resolved = conversation.merge_scope(tool, resolved, self.scope, self.mentioned_scope, followup=True)
            args = filed_by_kind(rewrite_ids(tool, prepare_args(tool, resolved), self._whole_id))
            if page_start is None:
                args, unstated = self._stated_venues(args)
                repairs += unstated
            self._check_ids(tool, args)
        except UnsupportedRequest as problem:
            self.problems.append(f"{tool} {json.dumps(raw_args, ensure_ascii=False)[:300]} was not run: {problem}")
            return None
        key = f"{tool} {json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        if key in self.seen_calls:
            self.problems.append(f"{tool} with these arguments already ran as step {self.seen_calls[key]}.")
            return None
        self.seen_calls[key] = number
        for _, value in id_arguments(tool, args):
            self.used_ids.append(value)
            if value in self.provider:
                depends.add(self.provider[value])
        try:
            tool_args = args if page_start is None else {**args, "limit": page_start + args["limit"]}
            found_set = tool == "aggregate" and self._is_found_set(raw_args.get("entity_ids"))
            if tool == "aggregate" and (found_set or page_start is not None):
                result = TOOLS[tool].run(self.context, tool_args, found_set=found_set,
                                         paged=page_start is not None)  # type: ignore[call-arg]
            else:
                result = TOOLS[tool].run(self.context, tool_args)
        except UnsupportedRequest as exc:
            return self._record(number, tool, args, depends, "unsupported", str(exc))
        except LLMError:
            raise
        except (ValueError, TypeError) as exc:
            return self._record(number, tool, args, depends, "error", str(exc))
        except Exception:
            logger.exception("tool %s failed", tool)
            return self._record(number, tool, args, depends, "error", "The query could not be run.")
        if page_start is not None:
            result = _page_result(result, page_start, args["limit"], capped=page_capped)
            args["offset"] = page_start
        if repairs:
            result.note = " ".join([*repairs, result.note]).strip()
        if (
            tool == "find"
            and not result.ambiguous
            and len(result.rows) == 1
            and result.rows[0].get("type") in SUBJECT_LABELS
        ):
            self.context.found_subjects = tuple(
                dict.fromkeys((*self.context.found_subjects, result.rows[0]["id"]))
            )
        consumed = self._consumed_sets(tool, args, depends)
        if consumed:
            usage = " ".join(f"{item['argument']} used all {item['count']} IDs from step {item['step']}." for item in consumed)
            result.note = f"{result.note} {usage}".strip()
        step = self._record(number, tool, args, depends, "empty" if result.empty else "ok", result.note, result)
        if consumed:
            step["input_sets"] = consumed
        return step

    def _record(
        self, number: int, tool: str, args: dict[str, Any], depends: set[int], status: str, note: str,
        result: ToolResult | None = None,
    ) -> dict[str, Any]:
        shown_args = dict(args)
        for key in ("entity_ids", "node_id"):
            values = shown_args.get(key)
            if isinstance(values, list) and len(values) > TRACE_IDS:
                shown_args[key] = values[:TRACE_IDS]
                shown_args[f"{key}_count"] = len(values)
        step = {
            "step": number,
            "tool": tool,
            "args": shown_args,
            "status": status,
            "empty": status != "ok",
            "note": note,
            "depends_on": sorted(d for d in depends if d < number),
            "row_count": 0, "rows": [], "paper_ids": [], "evidence_ids": [], "result_kind": "",
        }
        if result is not None:
            step.update(
                row_count=len(result.rows),
                rows=result.rows if "page_start" in result.details else result.rows[:TRACE_ROWS],
                paper_ids=result.paper_ids[:TRACE_IDS],
                evidence_ids=result.evidence_ids[:TRACE_EVIDENCE],
                source_kind=result.source_kind,
                result_kind=result.result_kind,
                metric=result.metric,
                metric_label=result.metric_label,
                total_count=result.total_count,
                population_papers=result.population_papers,
                basis=result.basis,
                caveats=result.caveats,
                context_rows=result.context_rows,
                title=result.title,
                columns=result.columns,
                chart=result.chart,
                details=result.details,
            )
            self._learn(number, result)
        step["purpose"] = step.get("title") or tool
        self.steps.append(step)
        self.results.append(result)
        return step

    def _learn(self, number: int, result: ToolResult) -> None:
        """Remember the IDs a result returned, their names, and people who share a name."""
        for entity_id in [*result.ids, *result.paper_ids, *(n["id"] for n in result.subgraph_nodes)]:
            self.allowed_ids.add(entity_id)
            self.provider.setdefault(entity_id, number)
        for row in [*result.rows, *result.context_rows]:
            for id_key, name_key in (("id", "name"), ("source", "source_name"), ("target", "target_name")):
                if row.get(id_key) and row.get(name_key):
                    entity_id = str(row[id_key])
                    self.allowed_ids.add(entity_id)
                    self.provider.setdefault(entity_id, number)
                    self.names.setdefault(entity_id, {
                        "name": str(row[name_key]), "type": entity_id.split(":", 1)[0].capitalize(),
                    })
        for node in result.subgraph_nodes:
            self.names.setdefault(node["id"], {"name": node["name"], "type": node["label"]})
        if result.tool == "find" and result.ambiguous:
            for row in result.rows:
                if row.get("type") == "Researcher":
                    self.same_name[row["id"]] = (result.args["text"], result.rows)

    # ── what the model reads ────────────────────────────────────────────────
    def observations(self) -> str:
        def describe(step: dict[str, Any], rows: int) -> str:
            args = json.dumps(step["args"], ensure_ascii=False, separators=(",", ":"))[:260]
            head = f"step {step['step']}: {step['tool']} {args} -> {step['status']}. {step['note'][:300]}"
            lines = [head]
            for row in step["rows"][:rows]:
                if "claim" in row:
                    title_part = f"{row['title']} " if row.get("title") else ""
                    lines.append(f"  - {title_part}{row['claim'][:160]}")
                    continue
                if "source_name" in row:
                    lines.append(
                        f"  - {row['source_name']} [{row['source']}] {row['relation']} {row['target_name']} [{row['target']}]")
                    continue
                cells = display_row(row, step.get("columns") or [])
                values = "; ".join(
                    f"{k}: {str(v)[:160]}" for k, v in list(cells.items())[:6]
                    if k not in ("cite", "papers") and str(v) != str(row.get("name"))
                )
                lines.append(f"  - {row.get('name')} [{row.get('id')}] {values}")
            result = self.results[step["step"] - 1]
            if result is not None and result.tool != "find" and len(result.ids) > rows:
                lines.append(f"  $step{step['step']}.ids contains {len(result.ids)} IDs, including those not shown.")
            return "\n".join(lines)

        for latest_rows, earlier_rows in ((_OBSERVED_ROWS, _OBSERVED_ROWS_EARLIER), (5, 2), (3, 1)):
            blocks = [
                describe(step, latest_rows if step["step"] > len(self.steps) - MAX_CALLS_PER_ROUND else earlier_rows)
                for step in self.steps
            ]
            text = "\n".join([*blocks, *self.problems[-4:]])
            if len(text) <= _OBSERVATION_CHARS:
                break
        self._remember_shown(
            lambda number: latest_rows if number > len(self.steps) - MAX_CALLS_PER_ROUND else earlier_rows)
        return text[:_OBSERVATION_CHARS]

    def _remember_shown(self, rows_shown: Callable[[int], int]) -> None:
        for step, result in zip(self.steps, self.results):
            if result is None or step["tool"] == "find":
                continue
            ids = {str(r["id"]) for r in step["rows"][: rows_shown(step["step"])] if r.get("id")}
            if ids and set(result.ids) > ids:
                self.shown[step["step"]] = ids

    def substantive(self) -> list[dict[str, Any]]:
        """Steps that retrieved something beyond looking a name up."""
        return [s for s in self.steps if s["status"] == "ok" and s["tool"] != "find"]

    def lookup_only(self) -> bool:
        return bool(self.steps) and not self.substantive() and any(s["status"] == "ok" for s in self.steps)

    def unresolved_name(self) -> tuple[str, list[dict[str, Any]]] | None:
        for result in self.results:
            if result is not None and result.tool == "find" and result.ambiguous:
                return result.args["text"], result.rows
        return None

    def linked(self) -> list[dict[str, Any]]:
        """The entities the queries were about."""
        out = []
        for entity_id in dict.fromkeys(self.used_ids):
            found = self.names.get(entity_id)
            if found and not entity_id.startswith("paper:"):
                out.append({"id": entity_id, "name": found["name"], "entity_type": found["type"], "text": found["name"]})
        return out[:12]

    def graph(self, answering: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if answering and answering[0]["result_kind"] == "path":
            result = self.results[answering[0]["step"] - 1]
            return (result.subgraph_nodes, result.subgraph_edges) if result is not None else ([], [])
        selected = {step["step"] for step in answering}
        nodes, edges = union_graph([
            (result, True) for step, result in zip(self.steps, self.results)
            if step["step"] in selected and result is not None
        ])
        by_id = {node["id"]: node for node in nodes}
        by_edge = {edge["edge_id"]: edge for edge in edges}
        pending = [n for step in answering for n in step["depends_on"]]
        visited = set(selected)
        while pending:
            number = pending.pop()
            if number in visited:
                continue
            visited.add(number)
            step, result = self.steps[number - 1], self.results[number - 1]
            pending.extend(step["depends_on"])
            if result is None or step["tool"] == "find":
                continue
            connectors = {
                node["id"]: node for node in result.subgraph_nodes if node.get("role") in {"anchor", "connector"}
            }
            for edge in result.subgraph_edges:
                first, second = edge["source"], edge["target"]
                if first in by_id and second in connectors:
                    by_id.setdefault(second, connectors[second])
                elif second in by_id and first in connectors:
                    by_id.setdefault(first, connectors[first])
                else:
                    continue
                by_edge.setdefault(edge["edge_id"], edge)
        return list(by_id.values()), list(by_edge.values())


def union_graph(results: list[tuple[ToolResult, bool]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """One evidence graph of several steps, each marked final (part of the answer) or not.

    Entities that only led to the answer lose their rank and value. A node keeps the
    strongest role it has anywhere, with the value and metric that came with that role.
    """
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[str, dict[str, Any]] = {}
    for result, final in results:
        for found in result.subgraph_nodes:
            node = dict(found)
            if not final and node.get("role") in _INTERMEDIATE_ROLE:
                node = {k: v for k, v in node.items() if k not in _ROLE_FACTS}
                node["role"] = _INTERMEDIATE_ROLE[found["role"]]
            current = nodes.get(node["id"])
            if current is None:
                nodes[node["id"]] = node
                continue
            if _ROLE_PRIORITY.get(node.get("role"), -1) > _ROLE_PRIORITY.get(current.get("role"), -1):
                kept = {k: v for k, v in current.items() if k not in _ROLE_FACTS}
                nodes[node["id"]] = {**kept, **node}
        for edge in result.subgraph_edges:
            current = edges.get(edge["edge_id"])
            if current is None:
                edges[edge["edge_id"]] = dict(edge)
            elif edge.get("kind") == "paper_affiliation":
                papers = sorted(set(current.get("paper_ids") or []) | set(edge.get("paper_ids") or []))
                current.update(paper_ids=papers, support_count=len(papers))
    return list(nodes.values()), list(edges.values())


def _language(code: str) -> str:
    code = str(code or "").strip().lower()
    if code.startswith("vi"):
        return "vi"
    if code.startswith("en") or not code:
        return "en"
    return code[:8]


def _same_wording(a: str, b: str) -> bool:
    def words(text: str) -> list[str]:
        return [w for w in re.findall(r"\w+", text.casefold()) if w not in ("the", "a", "an")]

    return words(a) == words(b)


def _standalone(question: str, rewritten: str, history_lines: str) -> str:
    """The model's self-contained form of the message, unless it brings in a number nobody said
    (the answer checks trust numbers in the question)."""
    text = " ".join(str(rewritten or "").split())
    if not text or len(text) > 1500:
        return question
    heard = numbers_in(f"{question}\n{history_lines}")
    if not history_lines or unsupported_numbers(text, heard) or _same_wording(text, question):
        return question
    return text


def _tokens(text: str) -> Iterator[dict[str, Any]]:
    words = text.split(" ")
    for i in range(0, len(words), 6):
        yield {"event": "token", "data": {"text": (" " if i > 0 else "") + " ".join(words[i:i + 6])}}


def _plan(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"tool": s["tool"], "args": s["args"], "purpose": s["purpose"]} for s in steps]


def _payload(run: _Run, **fields: Any) -> dict[str, Any]:
    base = {
        "status": "ok", "mode": "multi_hop", "steps": run.steps, "plan": _plan(run.steps), "linked": run.linked(),
        "answer": "", "answer_source": "results", "faithfulness_passed": True, "faithfulness_errors": [],
        "outcome": "answered", "stopped_reason": None, "stopped_at_step": None,
        "subgraph_nodes": [], "subgraph_edges": [], "paper_ids": [], "citations": [], "result_papers": [],
        "moved_inline_paper_ids": [], "evidence_labelling": "evidence-labels-v1",
        "ai_generated_label": "Written from graph query results",
    }
    return {**base, **fields}


def _disambiguation(run: _Run, question: str, language: str, mention: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return _payload(
        run, status="needs_disambiguation", outcome="ambiguous", question=question, language=language,
        disambiguation=[{"mention": mention, "candidates": candidates}], answer=message(language, "ambiguous"),
    )


def _reply(run: _Run, question: str, language: str, category: str, text: str, heard: str) -> dict[str, Any]:
    """A message that is not an answer from results: a short reply or a question back."""
    reply = " ".join(str(text).split())[:600]
    if not reply or unsupported_numbers(reply, numbers_in(heard)):
        reply = message(language, "reply")
    return _payload(
        run, mode="chat", category=category, question=question, language=language, answer=reply, answer_source="model",
        outcome=None, ai_generated_label="AI-generated reply, not based on graph data",
    )


def stream_ask(
    question: str,
    *,
    toolset: RAGToolset,
    llm: Any,
    mode: str = "auto",
    resolved_overrides: dict[str, str] | None = None,
    vector_store: Any = None,
    embed_fn: Callable[[str], Any] | None = None,
    reports_path: Path = Path("reports/final-exam/rag-v1/community-reports.json"),
    history: list[dict[str, Any]] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Iterator[dict[str, Any]]:
    """Answer one question, yielding events as work happens.

    ``stage`` -> [``understood``] -> per call ``plan``, ``step`` and ``subgraph`` ->
    ``stage`` (synthesizing) -> ``token`` chunks -> ``citations`` -> ``done``. A person who must
    be chosen yields ``disambiguate`` then ``done``; a reply or a question back yields ``done``.
    """
    context = ToolContext(
        toolset=toolset, llm=llm, vector_store=vector_store, embed_fn=embed_fn, reports_path=reports_path,
        chosen={str(k).strip().lower(): str(v) for k, v in (resolved_overrides or {}).items()},
        question=question,
    )
    history = list(history or [])[-conversation.HISTORY_MAX_TURNS:]
    run = _Run(context, history)
    earlier = conversation.history_text(history, run.known) if history else ""
    system = system_prompt()
    started = clock()
    mentions = run.mention_context(question)
    language, standalone = "en", question
    forced = _MODE_TOOLS.get(mode)
    page = conversation.ranking_page(history) if not forced else None
    position = conversation.displayed_position(question) if earlier else None
    referent = conversation.tied_position(history, position, run.known) if position else None
    linked_subjects = {v for k, ids in run.mentioned_scope.items() if conversation.scope_dimension(k) == "subject" for v in ids}
    prior_subjects = {v for k, ids in run.scope.items() if conversation.scope_dimension(k) == "subject" for v in ids}
    fresh_subject = bool(linked_subjects and not linked_subjects & prior_subjects)
    nudged = exhausted = last_round_failed = False
    reconsidered = retried_name = False
    feedback = ""
    rounds = 0
    declared_steps = None

    def can_continue() -> bool:
        return rounds < MAX_ROUNDS and run.calls_made < MAX_CALLS and clock() - started <= TIME_BUDGET_S

    def retry_after_lookup() -> bool:
        nonlocal nudged
        if nudged or not can_continue():
            return False
        nudged = True
        run.problems.append(
            "Name lookups only resolve entities. Use the matched IDs and call the query that answers the question."
        )
        return True

    def _coalesce_calls(raw_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        comm_indices = [
            idx for idx, c in enumerate(raw_calls)
            if isinstance(c, dict) and c.get("tool") == "search_communities"
            and isinstance(c.get("args"), dict) and not c["args"].get("compare_with")
            and c["args"].get("query")
        ]
        if len(comm_indices) < 2:
            return raw_calls
        i0, i1 = comm_indices[0], comm_indices[1]
        merged = {
            "tool": "search_communities",
            "args": {
                "query": str(raw_calls[i0]["args"]["query"]),
                "compare_with": str(raw_calls[i1]["args"]["query"]),
            },
        }
        out: list[dict[str, Any]] = []
        for idx, c in enumerate(raw_calls):
            if idx == i0:
                out.append(merged)
            elif idx == i1:
                continue
            else:
                out.append(c)
        return out

    t_total_start = time.monotonic()
    planner_s = 0.0
    map_batches_s = 0.0
    reduce_s = 0.0
    other_tools_s = 0.0

    yield {"event": "stage", "data": {"stage": "parsing", "mode": mode}}
    while True:
        rounds += 1
        retrying = bool(feedback)
        can_replay = page is not None and not run.steps
        parts = [
            f"Conversation so far:\n{earlier}\nFor a follow-up, keep the applied constraints from 'ran' "
            "in your calls, changing or dropping only what the new message changes."
        ] if earlier else []
        if earlier:
            parts.append("Current scope: " + json.dumps(run.scope, ensure_ascii=False, separators=(",", ":")))
            parts.append(
                "Code keeps the scope on follow-ups. Set replaced filters explicitly and use an empty list to clear a list filter. "
                "Use $rowN for the Nth previous result. $step references are only for calls in this turn. A paper's authors are incoming AUTHORED neighbors."
            )
        if referent and referent[0] in run.known:
            parts.append(f"If referring to position {position}, its ID is $row{position} ({run.known[referent[0]]['name']}).")
        if fresh_subject:
            parts.append("For a newly named subject, set refers_back=true only if the message refers to the previous answer.")
        if can_replay:
            parts.append(
                "Use action=replay and calls=[] to continue the latest list. Set page_size to exactly the requested "
                "number, or omit it for ten. Use action=replay_all only if the person asks for the entire remainder."
            )
        if mentions:
            parts.append(f"Available name matches (copy only the id field for entity ID arguments):\n{mentions}")
        parts.append(f"Message: {question}")
        for name, entity_id in context.chosen.items():
            parts.append(f"The user already chose: '{name}' means {entity_id}. Use that ID.")
        if forced:
            parts.append(f"The user asked for the {forced} view: call {forced}.")
        if run.steps or run.problems:
            parts.append(f"Results so far:\n{run.observations()}")
            parts.append(
                f"You have {MAX_CALLS - run.calls_made} more calls in {MAX_ROUNDS - rounds + 1} more replies."
            )
        if feedback:
            parts.append(feedback)
            feedback = ""
        t_plan = time.monotonic()
        try:
            decided = llm.complete(
                prompt_version=f"{AGENT_PROMPT_VERSION}-w7.3" if earlier else f"{AGENT_PROMPT_VERSION}-evidence",
                system=system, user="\n\n".join(parts),
                schema=decision_schema(bool(run.steps), reconsidering=retrying and not run.steps,
                                       page=can_replay, history=bool(earlier), new_subject=fresh_subject),
                schema_name="decision", max_tokens=DECISION_MAX_TOKENS + (120 if referent else 0),
            ).parsed
        except InvalidJSONError:
            planner_s += max(0.0, time.monotonic() - t_plan)
            if run.substantive() or run.lookup_only():
                exhausted = True
                break
            text = message(language, "not_run")
            yield from _tokens(text)
            yield {"event": "done", "data": _payload(
                run, question=question, language=language, answer=text, outcome="unsupported")}
            return
        planner_s += max(0.0, time.monotonic() - t_plan)
        if rounds == 1:
            language = _language(decided["language"])
            standalone = _standalone(question, decided["question"], earlier)
            context.question = standalone or question
            if earlier:
                run.mentioned_scope.update(conversation.rewritten_year_scope(question, standalone))
            run.said = f"{question}\n{standalone}\n{earlier}"
            if standalone != question:
                yield {"event": "understood", "data": {"question": standalone}}
        action, calls = decided["action"], list(decided.get("calls") or [])
        page_start, page_capped = None, False
        references_rows = bool(fresh_subject and re.search(r'"\$row(?:[1-9]|10)"', json.dumps(calls)))
        carry_scope = bool(earlier and (not fresh_subject or references_rows or decided.get("refers_back") is True))
        if action in ("replay", "replay_all") and can_replay:
            tool, args, page_start, total = page
            size = decided.get("page_size")
            counts = re.findall(r"(?<![\w.-])[0-9]+(?!\w|[.,]\d)", question)
            if len(counts) == 1:
                size = int(counts[0])
            if action == "replay_all" and not counts:
                wanted = total - page_start
            else:
                wanted = max(1, size or 10)
            available = max(0, min(total, conversation.PAGE_TOOLS[tool]) - page_start)
            limit = min(wanted, available)
            page_capped = available < min(wanted, total - page_start)
            if limit == 0:
                text = ("Đã đạt giới hạn kết quả của công cụ." if language == "vi"
                        else "The tool limit has been reached. Narrow the current scope to see other results.")
                result = _payload(run, question=question, language=language, answer=text,
                                  outcome="partial", answer_source="results")
                yield from _tokens(result["answer"])
                yield {"event": "done", "data": result}
                return
            calls = [{"tool": tool, "args": {**args, "limit": limit}}]
            action, decided["then"], decided["answer_steps"] = "call_tools", "answer", []
            carry_scope = False
        if forced and rounds == 1 and action in ("call_tools", "answer"):
            if not any(c["tool"] == forced for c in calls):
                calls = [{"tool": forced, "args": {"query": standalone}}, *calls]
            action = "call_tools"

        if action == "call_tools" and calls:
            calls = _coalesce_calls(calls)
            assumption = " ".join(str(decided.get("message") or "").split())[:300] if retrying else ""
            if unsupported_numbers(assumption, numbers_in(f"{question}\n{earlier}")):
                assumption = ""
            if assumption and assumption not in run.assumptions:
                run.assumptions.append(assumption)
            yield {"event": "stage", "data": {"stage": "retrieving", "mode": mode}}
            problems_before = len(run.problems)
            ran: list[dict[str, Any]] = []
            ambiguous: _Ambiguous | None = None
            for call in calls[:MAX_CALLS_PER_ROUND]:
                if run.calls_made >= MAX_CALLS:
                    break
                t_tool = time.monotonic()
                try:
                    step = run.call(call["tool"], call["args"], page_start=page_start,
                                    page_capped=page_capped, carry_scope=carry_scope)
                except _Ambiguous as found:
                    other_tools_s += max(0.0, time.monotonic() - t_tool)
                    ambiguous = found
                    break
                tool_dt = max(0.0, time.monotonic() - t_tool)
                if step is None:
                    other_tools_s += tool_dt
                    continue
                step_map_s = float((step.get("details") or {}).get("map_batches_s") or 0.0)
                if step_map_s > 0.0:
                    map_batches_s += step_map_s
                    other_tools_s += max(0.0, tool_dt - step_map_s)
                else:
                    other_tools_s += tool_dt
                if assumption and step["status"] == "ok" and step["tool"] != "find":
                    step["note"] = f"{message(language, 'assumption')} {assumption} {step['note']}".strip()
                ran.append(step)
                nodes, edges = run.graph(conversation.select_answer_steps(run.steps))
                yield {"event": "plan", "data": {"mode": mode, "plan": _plan(run.steps), "linked": run.linked()}}
                yield {"event": "step", "data": step}
                yield {"event": "subgraph", "data": {"nodes": nodes, "edges": edges}}
            if ambiguous is not None:
                result = _disambiguation(run, question, language, ambiguous.mention, ambiguous.candidates)
                yield {"event": "disambiguate", "data": result}
                yield {"event": "done", "data": result}
                return
            last_round_failed = len(run.problems) > problems_before or any(s["status"] != "ok" for s in ran)
            if (language != "en" and not retried_name and not run.substantive()
                    and any(s["tool"] == "find" and s["status"] == "empty" for s in ran) and can_continue()):
                retried_name = True
                feedback = (
                    "The name lookup found nothing. Try one lookup using the likely canonical English name, "
                    "then run the query using its result. Ask for clarification only if no reasonable match remains."
                )
                continue
            # Looking names up answers nothing by itself, so only a round that also queried can end the loop.
            if decided["then"] == "answer" and not last_round_failed and any(s["tool"] != "find" for s in ran):
                declared_steps = decided.get("answer_steps")
                break
            if decided["then"] == "answer" and run.lookup_only():
                if retry_after_lookup():
                    continue
                break
            if not can_continue():
                exhausted = True
                break
            continue

        if action in ("clarify", "decline") and not run.substantive():
            same_name = run.unresolved_name()
            if same_name:
                result = _disambiguation(run, question, language, *same_name)
                yield {"event": "disambiguate", "data": result}
                yield {"event": "done", "data": result}
                return
            if run.lookup_only():
                break
            if not run.steps and not reconsidered and can_continue():
                reconsidered = True
                feedback = (
                    "For any research request, run the most likely interpretation now and put any assumption in "
                    "'message'. Look up an uncertain name. An entity named without details can get a profile, and an "
                    "underspecified ranking can use publication count. Ask after trying if real ambiguity remains. "
                    "Keep 'decline' with no tools for greetings, questions about the assistant, or unrelated requests."
                )
                continue
            category = "clarify" if action == "clarify" else "out_of_scope"
            result = _reply(run, question, language, category, decided["message"], f"{question}\n{earlier}")
            yield from _tokens(result["answer"])
            yield {"event": "done", "data": result}
            return
        if run.lookup_only():
            if retry_after_lookup():
                continue
            break
        if not run.steps and rounds < MAX_ROUNDS:
            run.problems.append("Nothing has been retrieved yet. Call a tool, or use clarify or decline.")
            continue
        if action == "answer":
            declared_steps = decided.get("answer_steps")
        break

    same_name = run.unresolved_name()
    if same_name and not run.substantive():
        result = _disambiguation(run, question, language, *same_name)
        yield {"event": "disambiguate", "data": result}
        yield {"event": "done", "data": result}
        return
    if not run.steps:
        text = message(language, "not_run")
        yield from _tokens(text)
        yield {"event": "done", "data": _payload(run, question=question, language=language, answer=text, outcome="unsupported")}
        return

    queries = [step for step in run.steps if step["tool"] != "find"]
    if run.lookup_only() or not queries:
        matched = run.lookup_only()
        text = message(language, "lookup_only" if matched else "nothing")
        final = _payload(
            run, question=question, language=language, answer=text, answer_steps=[],
            outcome="partial" if matched else "not_found",
            stopped_reason="partial" if matched else "empty_step",
            agent={"rounds": rounds, "tool_calls": run.calls_made},
        )
        yield from _tokens(text)
        yield {"event": "done", "data": final}
        return

    invalid_answer_steps: list[int] = []
    answering = conversation.select_answer_steps(run.steps, declared_steps, invalid=invalid_answer_steps)
    finals = {s["step"] for s in answering}
    for step in answering:
        step["view"] = conversation.evidence_view(step)
    yield {"event": "stage", "data": {"stage": "synthesizing", "mode": mode}}
    if len(answering) == 1 and "page_start" in (answering[0].get("details") or {}):
        step = answering[0]
        lead = "Các kết quả tiếp theo" if language == "vi" else "More results from the same query"
        body = [f"{lead} [step {step['step']}].", *render_step_items(step, language)]
        written = {"answer": "\n".join(body), "source": "results", "errors": [], "attempts": 0}
    else:
        written = write_answer(
            question, answering or queries, llm, final_numbers=finals, language=language,
            standalone=standalone, assumptions=run.assumptions,
        )
    for ref_position in sorted(run.ordinals | ({position} if position else set())):
        chosen = conversation.tied_position(history, ref_position, run.known)
        if chosen is None:
            continue
        target, names = chosen
        if len(names) > 1 and any(
            value == target for step in answering for _, value in id_arguments(step["tool"], step["args"])
        ):
            tie_note = "Đồng hạng" if language == "vi" else "Tied at the referenced rank"
            written["answer"] += f"\n{tie_note}: {', '.join(names)}."
    if any((step.get("details") or {}).get("page_capped") for step in answering):
        limit_note = ("Đã đạt giới hạn kết quả của công cụ." if language == "vi"
                      else "The tool limit has been reached. More results match this scope.")
        written["answer"] += f"\n{limit_note}"
    labels = label_answer_evidence(written["answer"], answering)
    nodes, edges = run.graph(answering)
    paper_ids = list(dict.fromkeys(p for s in answering for p in s["paper_ids"]))
    outcome = _outcome(run, answering=answering, unfinished=exhausted or last_round_failed)
    searched = {s["tool"] for s in answering}
    shown_mode = (
        "global" if searched == {"search_communities"} else "local" if searched == {"search_text"} else "multi_hop"
    )
    failed = next((s["step"] for s in run.steps if s["status"] != "ok"), None)
    final = _payload(
        run, question=question, language=language, mode=shown_mode, outcome=outcome,
        answer_steps=[s["step"] for s in answering],
        stopped_reason={"answered": None, "partial": "partial", "empty": "empty_step", "not_found": "empty_step",
                        "unsupported": "unsupported", "error": "tool_error"}[outcome],
        stopped_at_step=None if outcome == "answered" else failed,
        answer=labels["answer"], answer_source=written["source"],
        # The checks describe the text shown: rows laid out from the results make no claim of their own.
        faithfulness_passed=True, faithfulness_errors=[], rejected_answer_errors=written["errors"],
        subgraph_nodes=nodes, subgraph_edges=edges, paper_ids=paper_ids,
        citations=labels["citations"], result_papers=labels["result_papers"],
        moved_inline_paper_ids=labels["moved_inline_paper_ids"],
        ai_generated_label="AI-generated from graph data" if written["source"] == "model" else "Written from graph query results",
        agent={
            "rounds": rounds,
            "tool_calls": run.calls_made,
            "writer_attempts": written["attempts"],
            "writer_tokens": written.get("writer_tokens", 0),
            "writer_prompt_version": written.get("prompt_version", ANSWER_PROMPT_VERSION),
            "stage_timings_s": {
                "planner_s": round(planner_s, 4),
                "map_batches_s": round(map_batches_s, 4),
                "reduce_s": round(reduce_s, 4),
                "writer_s": float(written.get("writer_s") or 0.0),
                "other_tools_s": round(other_tools_s, 4),
                "total_s": round(max(0.0, time.monotonic() - t_total_start), 4),
            },
        },
        **({"assumptions": list(run.assumptions)} if run.assumptions else {}),
    )
    if invalid_answer_steps:
        final["invalid_answer_steps"] = invalid_answer_steps
    if standalone != question:
        final["read_as"] = standalone
    yield from _tokens(labels["answer"])
    yield {"event": "citations", "data": {
        "paper_ids": paper_ids, "citations": labels["citations"], "result_papers": labels["result_papers"],
        "evidence_labelling": labels["labelling_version"],
    }}
    yield {"event": "done", "data": final}


def _outcome(run: _Run, *, answering: list[dict[str, Any]], unfinished: bool) -> str:
    if answering:
        return "partial" if unfinished else "answered"
    attempted = [s for s in run.steps if s["tool"] != "find"]
    statuses = {s["status"] for s in attempted}
    if "unsupported" in statuses:
        return "unsupported"
    if "error" in statuses:
        return "error"
    if any(s["tool"] == "find" and s["status"] == "empty" for s in run.steps) and not (statuses - {"skipped"}):
        return "not_found"
    return "empty"


def run_ask(question: str, **kwargs: Any) -> dict[str, Any]:
    """The final result of ``stream_ask``."""
    final: dict[str, Any] = {}
    for event in stream_ask(question, **kwargs):
        if event["event"] == "done":
            final = event["data"]
    return final
