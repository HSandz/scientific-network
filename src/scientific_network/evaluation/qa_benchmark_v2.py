"""Question-answering benchmark v2 (qa-eval-v2): new questions, references computed from the graph file.

Why a second benchmark: the agent prompt was tuned on the v1 development questions, and the v1 test
questions have been seen (``reports/final-exam/qa-eval-v1``). v2 uses the v1 templates with entities that no
v1 question names, and fixes two weaknesses of the v1 references:

* Organization questions count a paper for an organization only when an affiliation triple of that paper names
  it (``affiliation_observations``), the rule the app uses since D046. v1 counted every paper of every researcher
  affiliated with the organization.
* A ranking is asked only where the fifth place is strictly ahead of the sixth, so the reference does not depend
  on an arbitrary tie-break.

References are computed here in plain Python from the graph file, never by the system under test. Every
question is generated before any system is run on it; the receipt records the hashes.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

BENCHMARK_VERSION = "qa-benchmark-v2"
SEED = 20261201
#: template id -> (hops, intent, answer type, judging, wording, how many questions)
TEMPLATES: dict[str, tuple[str, str, str, str, str, int]] = {
    "T1a": ("1", "lookup", "set", "set_f1", "Which tasks is {method} applied to?", 3),
    "T1b": ("1", "lookup", "set", "set_f1", "Which datasets is {method} evaluated on?", 2),
    "T1c": ("1", "count", "number", "exact", "How many papers in the corpus use {method}?", 2),
    "T1d": ("1", "count", "number", "exact", "How many papers address {task}?", 2),
    "T1e": ("1", "ranking", "ranked_list", "set_f1",
            "Which five organizations does {org} collaborate with most often, by number of joint papers?", 2),
    "T1f": ("1", "lookup", "set", "set_f1", "Which datasets are used to evaluate work on {task}?", 1),
    "T1g": ("1", "first_year", "year", "exact", "In which year did the first paper that uses {dataset} appear?", 2),
    "T1h": ("1", "lookup", "set", "set_f1", "Which methods are related to {method}?", 1),
    "T2a": ("2", "lookup", "set", "set_f1", "Which datasets are used in papers that apply {method}?", 2),
    "T2b": ("2", "lookup", "set", "set_f1", "Which topics do papers addressing {task} belong to?", 2),
    "T2c": ("2", "lookup", "set", "set_f1", "Which methods are applied to tasks that are evaluated on {dataset}?", 1),
    "T2d": ("2", "lookup", "set", "set_f1",
            "Which organizations collaborate with the collaborators of {org}, excluding {org} and its direct collaborators?", 2),
    "T2e": ("2", "ranking", "ranked_list", "set_f1", "Which five researchers authored the most papers that use {method}?", 2),
    "T2f": ("2", "lookup", "set", "set_f1", "Which datasets are used in {topic} papers published in {year}?", 2),
    "T2g": ("2", "ranking", "ranked_list", "set_f1", "Which five methods are used by the most {topic} papers?", 2),
    "T2h": ("2", "lookup", "set", "set_f1", "Which tasks are addressed in {venue} {year} papers that use {method}?", 2),
    "T2i": ("2", "ranking", "ranked_list", "set_f1", "Which three topics are most associated with papers that use {dataset}?", 2),
    "T3a": ("3", "ranking", "ranked_list", "set_f1", "Which five organizations authored the most papers that use {method}?", 2),
    "T3b": ("3", "ranking", "ranked_list", "set_f1",
            "Which five organizations published the most papers addressing {task} in {year}?", 2),
    "T3c": ("3", "lookup", "set", "set_f1",
            "Which organizations that collaborate with {org} also published papers that use {method}?", 2),
    "T3d": ("3", "lookup", "set", "set_f1", "Which datasets are used in papers from {org} that apply {method}?", 2),
    "T3e": ("3", "lookup", "set", "set_f1", "Which datasets are used in papers that address tasks to which {method} is applied?", 2),
}
_VENUES = {"AAAI": "venue:aaai", "IJCAI": "venue:ijcai"}
_SET_MAX = 20


class Graph:
    """The accepted edges of a graph file, indexed for the reference queries."""

    def __init__(self, graph: dict[str, Any]) -> None:
        self.nodes = {n["id"]: n for n in graph["nodes"]}
        self.out: dict[tuple[str, str], set[str]] = defaultdict(set)  # (relation, source) -> targets
        self.inc: dict[tuple[str, str], set[str]] = defaultdict(set)  # (relation, target) -> sources
        self.collab: dict[str, dict[str, int]] = defaultdict(dict)
        for e in graph["edges"]:
            if e.get("validation_status", "accepted") != "accepted":
                continue
            rel, s, t = e["relation"], e["source_id"], e["target_id"]
            self.out[(rel, s)].add(t)
            self.inc[(rel, t)].add(s)
            if rel == "COLLABORATED_WITH":
                support = int((e.get("properties") or {}).get("support_count") or 0)
                self.collab[s][t] = support
                self.collab[t][s] = support
        self.paper_orgs: dict[str, set[str]] = defaultdict(set)
        self.org_papers: dict[str, set[str]] = defaultdict(set)
        for a in graph.get("affiliation_observations") or []:
            self.paper_orgs[a["paper_id"]].add(a["organization_id"])
            self.org_papers[a["organization_id"]].add(a["paper_id"])
        self.names: Counter = Counter((n["label"], str(n.get("name", "")).casefold()) for n in graph["nodes"])

    def name(self, node_id: str) -> str:
        return str(self.nodes[node_id].get("name", node_id))

    def year(self, paper_id: str) -> int:
        return int(self.nodes[paper_id]["properties"]["year"])

    def papers_linking(self, relation: str, entity_id: str) -> set[str]:
        return set(self.inc[(relation, entity_id)])

    def unique_name(self, node_id: str) -> bool:
        n = self.nodes[node_id]
        return self.names[(n["label"], str(n.get("name", "")).casefold())] == 1

    def venue(self, paper_id: str) -> str | None:
        found = self.out[("PUBLISHED_IN", paper_id)]
        return next(iter(found)) if found else None


_VAGUE_FIRST_WORDS = frozenset({"our", "the", "this", "that", "these", "proposed", "novel", "new", "their", "its", "a", "an"})


def _vague(name: str) -> bool:
    """An extraction artifact such as "our approach" is not an entity a person would ask about."""
    words = name.casefold().split()
    return not words or words[0] in _VAGUE_FIRST_WORDS


def _entities(g: Graph, label: str) -> list[str]:
    return sorted(i for i, n in g.nodes.items() if n["label"] == label and g.unique_name(i))


def _items(g: Graph, ids: set[str] | list[str]) -> list[dict[str, str]]:
    return [{"id": i, "name": g.name(i)} for i in sorted(ids)]


def _ranked(g: Graph, scores: dict[str, int], k: int) -> list[dict[str, Any]] | None:
    """The top k as {id, name, score}, or None when the k-th and (k+1)-th place tie or there are fewer than k."""
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    if len(ordered) < k or (len(ordered) > k and ordered[k - 1][1] == ordered[k][1]):
        return None
    return [{"id": i, "name": g.name(i), "score": s} for i, s in ordered[:k]]


def _set_or_none(g: Graph, ids: set[str]) -> list[dict[str, str]] | None:
    return _items(g, ids) if 1 <= len(ids) <= _SET_MAX else None


def _attributed(g: Graph, papers: set[str]) -> dict[str, int]:
    counts: Counter = Counter()
    for p in papers:
        counts.update(g.paper_orgs.get(p, ()))
    return dict(counts)


# Each reference function returns the answer, or None when this entity makes a poor question.
def _t1a(g, m): return _set_or_none(g, {i for i in g.out[("APPLIED_TO", m)] if g.nodes[i]["label"] == "Task"})
def _t1b(g, m): return _set_or_none(g, {i for i in g.out[("EVALUATED_ON", m)] if g.nodes[i]["label"] == "Dataset"})
def _t1c(g, m): n = len(g.papers_linking("USES_METHOD", m)); return n if 10 <= n <= 300 else None
def _t1d(g, t): n = len(g.papers_linking("ADDRESSES_TASK", t)); return n if 10 <= n <= 300 else None
def _t1e(g, o): return _ranked(g, g.collab.get(o, {}), 5)
def _t1f(g, t): return _set_or_none(g, {i for i in g.out[("EVALUATED_ON", t)] if g.nodes[i]["label"] == "Dataset"})
def _t1g(g, d):
    papers = g.papers_linking("USES_DATASET", d)
    return min(g.year(p) for p in papers) if len(papers) >= 3 else None
def _t1h(g, m): return _set_or_none(g, {i for i in g.out[("RELATED_TO", m)] | g.inc[("RELATED_TO", m)] if g.nodes[i]["label"] == "Method"})
def _t2a(g, m): return _set_or_none(g, {d for p in g.papers_linking("USES_METHOD", m) for d in g.out[("USES_DATASET", p)]})
def _t2b(g, t): return _set_or_none(g, {x for p in g.papers_linking("ADDRESSES_TASK", t) for x in g.out[("HAS_TOPIC", p)]})
def _t2c(g, d):
    tasks = {t for t in g.inc[("EVALUATED_ON", d)] if g.nodes[t]["label"] == "Task"}
    return _set_or_none(g, {m for t in tasks for m in g.inc[("APPLIED_TO", t)] if g.nodes[m]["label"] == "Method"})
def _t2d(g, o):
    direct = set(g.collab.get(o, {}))
    second = {x for d in direct for x in g.collab.get(d, {})} - direct - {o}
    return _set_or_none(g, second)
def _t2e(g, m):
    papers = g.papers_linking("USES_METHOD", m)
    counts: Counter = Counter(r for p in papers for r in g.inc[("AUTHORED", p)])
    return _ranked(g, dict(counts), 5)
def _t2f(g, topic, year):
    papers = {p for p in g.papers_linking("HAS_TOPIC", topic) if g.year(p) == year}
    return _set_or_none(g, {d for p in papers for d in g.out[("USES_DATASET", p)]})
def _t2g(g, topic):
    counts: Counter = Counter(m for p in g.papers_linking("HAS_TOPIC", topic) for m in g.out[("USES_METHOD", p)])
    return _ranked(g, dict(counts), 5)
def _t2h(g, m, venue, year):
    papers = {p for p in g.papers_linking("USES_METHOD", m) if g.year(p) == year and g.venue(p) == _VENUES[venue]}
    return _set_or_none(g, {t for p in papers for t in g.out[("ADDRESSES_TASK", p)]})
def _t2i(g, d):
    counts: Counter = Counter(t for p in g.papers_linking("USES_DATASET", d) for t in g.out[("HAS_TOPIC", p)])
    return _ranked(g, dict(counts), 3)
def _t3a(g, m): return _ranked(g, _attributed(g, g.papers_linking("USES_METHOD", m)), 5)
def _t3b(g, t, year): return _ranked(g, _attributed(g, {p for p in g.papers_linking("ADDRESSES_TASK", t) if g.year(p) == year}), 5)
def _t3c(g, o, m):
    papers = g.papers_linking("USES_METHOD", m)
    return _set_or_none(g, {x for p in papers for x in g.paper_orgs.get(p, ())} & set(g.collab.get(o, {})))
def _t3d(g, o, m):
    papers = g.papers_linking("USES_METHOD", m) & g.org_papers.get(o, set())
    return _set_or_none(g, {d for p in papers for d in g.out[("USES_DATASET", p)]})
def _t3e(g, m):
    tasks = {t for t in g.out[("APPLIED_TO", m)] if g.nodes[t]["label"] == "Task"}
    papers = {p for t in tasks for p in g.inc[("ADDRESSES_TASK", t)]}
    return _set_or_none(g, {d for p in papers for d in g.out[("USES_DATASET", p)]})


# template -> (slot names with their node label, reference function)
_SLOTS: dict[str, tuple[tuple[tuple[str, str], ...], Callable[..., Any]]] = {
    "T1a": ((("method", "Method"),), _t1a), "T1b": ((("method", "Method"),), _t1b),
    "T1c": ((("method", "Method"),), _t1c), "T1d": ((("task", "Task"),), _t1d),
    "T1e": ((("org", "Organization"),), _t1e), "T1f": ((("task", "Task"),), _t1f),
    "T1g": ((("dataset", "Dataset"),), _t1g), "T1h": ((("method", "Method"),), _t1h),
    "T2a": ((("method", "Method"),), _t2a), "T2b": ((("task", "Task"),), _t2b),
    "T2c": ((("dataset", "Dataset"),), _t2c), "T2d": ((("org", "Organization"),), _t2d),
    "T2e": ((("method", "Method"),), _t2e), "T2f": ((("topic", "Topic"), ("year", "year")), _t2f),
    "T2g": ((("topic", "Topic"),), _t2g), "T2h": ((("method", "Method"), ("venue", "venue"), ("year", "year")), _t2h),
    "T2i": ((("dataset", "Dataset"),), _t2i), "T3a": ((("method", "Method"),), _t3a),
    "T3b": ((("task", "Task"), ("year", "year")), _t3b), "T3c": ((("org", "Organization"), ("method", "Method")), _t3c),
    "T3d": ((("org", "Organization"), ("method", "Method")), _t3d), "T3e": ((("method", "Method"),), _t3e),
}
_ARG_ORDER = {"T2h": ("method", "venue", "year"), "T3c": ("org", "method"), "T3d": ("org", "method")}


def used_names(v1_questions_path: Path) -> set[str]:
    """Entity names (case-folded) that any v1 question mentions, to keep v2 entities new."""
    names: set[str] = set()
    for line in v1_questions_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            names |= {str(v).casefold() for k, v in json.loads(line).get("slots", {}).items() if k not in ("year", "venue")}
    return names


def build(graph: dict[str, Any], excluded_names: set[str], seed: int = SEED) -> tuple[list[dict], list[dict], dict[str, int]]:
    """Questions, references and how many questions each template could not fill."""
    g = Graph(graph)
    rng = random.Random(seed)
    pools = {label: [i for i in _entities(g, label)
                     if g.name(i).casefold() not in excluded_names and not _vague(g.name(i))]
             for label in ("Method", "Task", "Dataset", "Organization", "Topic")}
    questions: list[dict] = []
    references: list[dict] = []
    short: dict[str, int] = {}
    for tid, (hops, intent, answer_type, judged, wording, wanted) in TEMPLATES.items():
        slot_spec, fn = _SLOTS[tid]
        order = _ARG_ORDER.get(tid, tuple(name for name, _ in slot_spec))
        choices: list[dict[str, Any]] = []
        if any(label in pools and not pools[label] for _, label in slot_spec):
            short[tid] = wanted  # no entity of a needed kind is left
            continue
        for n in range(1, 5000):
            slots: dict[str, Any] = {}
            for name, label in slot_spec:
                if label == "year":
                    slots[name] = rng.choice([2021, 2022, 2023, 2024, 2025])
                elif label == "venue":
                    slots[name] = rng.choice(sorted(_VENUES))
                else:
                    slots[name] = rng.choice(pools[label])
            key = json.dumps(slots, sort_keys=True)
            if any(key == c["key"] for c in choices):
                continue
            args = [slots[name] for name in order]
            ids = [i for i in args]
            answer = fn(g, *ids)
            if answer is not None:
                choices.append({"key": key, "slots": slots, "answer": answer})
            if len(choices) == wanted:
                break
        short[tid] = wanted - len(choices)
        for c in choices:
            shown = {k: (g.name(v) if isinstance(v, str) and v in g.nodes else v) for k, v in c["slots"].items()}
            qid = f"qa-v2-{len(questions) + 1:03d}"
            text = wording.format(**{k: v for k, v in shown.items()})
            questions.append({"question_id": qid, "template_id": tid, "hops": hops, "intent": intent, "answer_type": answer_type,
                              "judged": judged, "text": text, "slots": {k: str(v) for k, v in shown.items()}, "split": "test"})
            references.append({"question_id": qid, "template_id": tid, "hops": hops, "intent": intent, "answer_type": answer_type,
                               "judged": judged, "text": text, "split": "test", "status": "kept",
                               "reference_answer": c["answer"], "resolved_slots": {k: v for k, v in c["slots"].items()}})
    return questions, references, short


def freeze(graph_path: Path, v1_questions_path: Path, out_dir: Path) -> dict[str, Any]:
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    questions, references, short = build(graph, used_names(v1_questions_path))
    out_dir.mkdir(parents=True, exist_ok=True)
    q_text = "".join(json.dumps(q, ensure_ascii=False, sort_keys=True) + "\n" for q in questions)
    r_text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in references)
    (out_dir / "questions.jsonl").write_text(q_text, encoding="utf-8")
    (out_dir / "references.jsonl").write_text(r_text, encoding="utf-8")
    receipt = {
        "benchmark_version": BENCHMARK_VERSION, "seed": SEED, "graph_version": graph.get("graph_version"),
        "graph_file_sha256": hashlib.sha256(graph_path.read_bytes()).hexdigest(),
        "generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "questions_sha256": hashlib.sha256(q_text.encode()).hexdigest(),
        "references_sha256": hashlib.sha256(r_text.encode()).hexdigest(),
        "counts_by_hops": dict(Counter(q["hops"] for q in questions)),
        "counts_by_template": dict(Counter(q["template_id"] for q in questions)),
        "templates_short_of_target": {k: v for k, v in short.items() if v},
        "excluded_v1_entity_names": len(used_names(v1_questions_path)),
        "reference_rules": [
            "references are computed from the accepted edges of the graph file in plain Python, not by the system under test",
            "an organization is credited for a paper only through an affiliation triple of that paper",
            "a ranking is asked only when the last place asked for is strictly ahead of the next",
            "a set answer has 1 to 20 members; a count is 10 to 300; a first year needs at least 3 papers",
            "entity names are unique within their label; no entity named by a v1 question is used; names that begin with a pronoun or \"proposed\", \"novel\", \"new\" are skipped",
        ],
        "written_before_any_system_was_run_on_v2": True,
    }
    (out_dir / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return receipt


if __name__ == "__main__":  # python -m scientific_network.evaluation.qa_benchmark_v2 GRAPH V1_QUESTIONS OUT_DIR
    import sys
    print(json.dumps(freeze(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])), indent=2))
