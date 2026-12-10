"""Small multi-hop check for Ask: build references from the raw graph, run the questions in parallel, score.

References are counted here from the graph's edges and per-paper affiliation triples, never through Ask's
tools. ``run`` needs an OpenAI-compatible server and the public graph file, no Neo4j. One JSON line is written
per answer, so a stopped run keeps what it has.

    uv run python apps/research-explorer/scripts/ask_multihop_eval.py build
    PYTHONPATH=src python apps/research-explorer/scripts/ask_multihop_eval.py run --label new --out DIR
    uv run python apps/research-explorer/scripts/ask_multihop_eval.py score DIR/*.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GRAPH = ROOT / "data/processed/enriched-graph-v3-public/graph.json"
CASES = ROOT / "data/manifests/multihop-check-v1/cases.jsonl"
CASES_V2 = ROOT / "data/manifests/multihop-check-v2/cases.jsonl"
CASES_V3 = ROOT / "data/manifests/multihop-check-v3/cases.jsonl"
CASES_V4 = ROOT / "data/manifests/multihop-check-v4/cases.jsonl"
CASES_V5 = ROOT / "data/manifests/multihop-check-v5/cases.jsonl"
ALL_CASES = [CASES, CASES_V2, CASES_V3, CASES_V4, CASES_V5]

ORG = {"pku": "I20231570", "zju": "I76130692", "nus": "I165932596", "mit": "I63966007", "cmu": "I74973139",
       "kaist": "I157485424", "oxford": "I40120149", "tsinghua": "I99065089"}
GNN, DIFFUSION, BERT, LLM = "method:Q107750691", "method:Q114617315", "method:917c667e8cb4dec5", "method:Q3621696"
MULTIMODAL, CONTRASTIVE = "topic:multimodal", "method:3b092cae8d3d0380"

#: Organizations with institutes or campuses of their own among their stored partners. Ask leaves those out as the same
#: institution and the raw edges do not, so a question starting from one has two defensible answers.
OWN_INSTITUTES = {
    "Chinese Academy of Sciences", "Zhejiang University", "Tsinghua University", "Peking University",
    "National University of Singapore", "Nanjing University", "Fudan University", "Huawei Technologies (China)",
    "Centre National de la Recherche Scientifique", "Beijing University of Posts and Telecommunications",
    "East China Normal University", "Microsoft (United States)", "Hong Kong University of Science and Technology",
    "Massachusetts Institute of Technology"}

#: The same, among the smaller organizations v3 starts from.
MORE_OWN_INSTITUTES = {
    "Sichuan University", "Agency for Science, Technology and Research", "The University of Tokyo",
    "Institut national de recherche en sciences et technologies du numérique", "UNSW Sydney", "Cornell University",
    "RIKEN", "New York University", "Université d'Artois"}


class Facts:
    def __init__(self, graph: dict) -> None:
        self.name = {n["id"]: n["name"] for n in graph["nodes"]}
        self.kind = {n["id"]: n["label"] for n in graph["nodes"]}
        self.org_papers, self.links, self.citations = defaultdict(set), defaultdict(set), Counter()
        self.shared: dict[str, Counter] = defaultdict(Counter)
        for o in graph["affiliation_observations"]:
            self.org_papers[o["organization_id"]].add(o["paper_id"])
        for e in graph["edges"]:
            a, b, rel = e["source_id"], e["target_id"], e["relation"]
            if rel == "COLLABORATED_WITH":
                self.shared[a][b] = self.shared[b][a] = e["properties"]["support_count"]
            elif rel == "CITES":
                self.citations[b] += 1
            elif rel in ("USES_METHOD", "ADDRESSES_TASK", "USES_DATASET", "HAS_TOPIC"):
                self.links[b].add(a)

    def partners(self, org: str) -> set[str]:
        return set(self.shared[org])

    def union(self, orgs) -> set[str]:
        return set().union(*(self.org_papers[o] for o in orgs))

    def subjects(self, kind: str, papers: set[str]) -> Counter:
        return Counter({s: len(p & papers) for s, p in self.links.items() if self.kind[s] == kind and p & papers})

    def orgs(self, papers: set[str], among=None) -> Counter:
        return Counter({o: len(self.org_papers[o] & papers) for o in (among or self.org_papers)
                        if self.org_papers[o] & papers})


def year(paper: str) -> int:
    return int(paper.split(":")[2])


def best(scores) -> tuple[list[str], float]:
    top = max(scores.values())
    return [k for k, v in scores.items() if v == top], top


def share_growth(f: Facts, orgs, method: str, after: int) -> dict[str, float]:
    """Change in share, for organizations with at least 10 later papers, 2 of them on the subject (the app's floor)."""
    out = {}
    for org in orgs:
        post = {p for p in f.org_papers[org] if year(p) > after}
        pre = f.org_papers[org] - post
        subject = f.links[method]
        if pre and len(post) >= 10 and len(post & subject) >= 2:
            out[org] = len(post & subject) / len(post) - len(pre & subject) / len(pre)
    return out


def build(graph_path: Path) -> None:
    raw = graph_path.read_bytes()
    f = Facts(json.loads(raw))
    o = {k: f"organization:{v}" for k, v in ORG.items()}
    cases = []

    def add(question: str, hops: int, gold, dropped=None, *, split: str = "test", parts=()) -> None:
        ids, value = gold
        if dropped is not None:
            assert dropped != gold, f"the broken chain gives the same answer: {question}"
        cases.append({"id": f"mh-{len(cases) + 1:02d}", "split": split, "hops": hops, "question": question,
                      "answer_ids": ids, "answer_names": [f.name.get(i, i) for i in ids], "value": value,
                      "parts": list(parts)})

    def topic_of(orgs):
        return best(f.subjects("Topic", f.union(orgs)))

    def on(method):
        return f.links[method]

    add("Which topic do the organizations that collaborate with Peking University publish on most?", 2,
        topic_of(f.partners(o["pku"])), topic_of([o["pku"]]))
    add("Trong các tổ chức hợp tác với Zhejiang University, tổ chức nào có nhiều bài báo dùng graph neural networks nhất?", 2,
        best(f.orgs(on(GNN), f.partners(o["zju"]))), best(f.orgs(on(GNN), [o["zju"]])))
    add("Which collaborator of Carnegie Mellon University has received the most citations from papers in the collection?", 2,
        best({p: sum(f.citations[x] for x in f.org_papers[p]) for p in f.partners(o["cmu"])}))
    nus = f.partners(o["nus"])
    add("How many papers by the organizations that collaborate with the National University of Singapore use BERT?", 2,
        (["#"], len(f.union(nus) & on(BERT))), (["#"], len(f.org_papers[o["nus"]] & on(BERT))))
    add("Among the partners of Zhejiang University, which one increased its share of diffusion models papers the most after 2022?", 2,
        best(share_growth(f, f.partners(o["zju"]), DIFFUSION, 2022)))
    (leader,), _ = best(f.orgs(on("topic:causal-inference")))
    add("Find the organization with the most papers on causal inference. Which organization does it collaborate with most?", 2,
        best(f.shared[leader]))
    (leader,), _ = best(f.orgs(on(CONTRASTIVE)))
    add("Tổ chức có nhiều bài báo nhất về contrastive learning thường nghiên cứu nhiệm vụ (task) nào nhiều nhất?", 2,
        best(f.subjects("Task", f.org_papers[leader])))
    (partner,), _ = best(f.shared[o["oxford"]])
    add("Which method is used most by the top collaborator of the University of Oxford?", 2,
        best(f.subjects("Method", f.org_papers[partner])), best(f.subjects("Method", f.org_papers[o["oxford"]])))
    (leader,), _ = best(f.orgs(on(MULTIMODAL)))
    add("Take the organization with the most papers on multimodal learning. Among the organizations it collaborates with, "
        "which has the most papers using large language models?", 3,
        best(f.orgs(on(LLM), f.partners(leader))))
    # Controls: one hop, or separate parts that must not be turned into a chain.
    add("Which organization has published the most papers using diffusion models?", 1, best(f.orgs(on(DIFFUSION))))
    add("How many papers does KAIST have, and which organization does it collaborate with most?", 1,
        best(f.shared[o["kaist"]]), parts=[len(f.org_papers[o["kaist"]])])
    mit = {p for p in f.org_papers[o["mit"]] if year(p) == 2024}
    add("Năm 2024, Massachusetts Institute of Technology có bao nhiêu bài báo?", 1, (["#"], len(mit)))
    add("Which organizations collaborating with Tsinghua University increased their share of LLM papers after 2022?", 2,
        best(share_growth(f, f.partners(o["tsinghua"]), LLM, 2022)), split="demo")

    CASES.parent.mkdir(parents=True, exist_ok=True)
    CASES.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    (CASES.parent / "receipt.json").write_text(json.dumps({
        "cases_sha256": hashlib.sha256(CASES.read_bytes()).hexdigest(),
        "graph_sha256": hashlib.sha256(raw).hexdigest(), "author": "claude-opus-5-5 (AI-written questions)",
    }, indent=2) + "\n")
    for c in cases:
        print(c["id"], c["hops"], c["answer_names"], c["value"], c["parts"])


def build_v2(graph_path: Path) -> None:
    """A wider set: each question shape over several starting entities. A case is kept only when its answer is
    unique and differs from what the broken chain (measuring the starting entity itself) would give."""
    raw = graph_path.read_bytes()
    f = Facts(json.loads(raw))
    v1 = {f"organization:{v}" for v in ORG.values()}
    names = Counter(f.name[o] for o in f.org_papers)
    starts = [o for o, _ in Counter({o: len(p) for o, p in f.org_papers.items()}).most_common(250)
              if o not in v1 and f.name[o] not in OWN_INSTITUTES and names[f.name[o]] == 1 and len(f.partners(o)) >= 10]
    methods = [m for m, _ in Counter({m: len(p) for m, p in f.links.items() if f.kind[m] == "Method"}).most_common(25)]
    topics = [t for t in f.links if f.kind[t] == "Topic"]
    cases, seen = [], set()

    def add(shape: str, hops: int, questions: tuple[str, str], gold, dropped=None, parts=(), overall=None) -> bool:
        ids, value = gold
        alike = sum(c["shape"] == shape and c["answer_ids"] == ids for c in cases) if ids != ["#"] else 0
        if alike >= 2 or (overall and overall[0] == ids):
            return False  # a repeated answer, or the one a question without its first hop would get
        vietnamese = len(cases) % 3 == 2
        question = questions[vietnamese]
        if len(ids) != 1 or value <= 0 or dropped == gold or (dropped and dropped[0] == ids != ["#"]) or question in seen:
            return False
        seen.add(question)
        cases.append({"id": f"m2-{len(cases) + 1:02d}", "split": "test", "shape": shape, "hops": hops, "question": question,
                      "answer_ids": ids, "answer_names": [f.name.get(i, i) for i in ids], "value": value, "parts": list(parts)})
        return True

    def top(scores):
        return best(scores) if scores else ([], 0)

    def fill(shape: str, count: int, candidates) -> None:
        made = 0
        for hops, questions, gold, dropped, parts, *overall in candidates:
            made += add(shape, hops, questions, gold, dropped, parts, *overall)
            if made == count:
                return
        raise ValueError(f"{shape}: only {made} cases")

    def pairs(offset: int):
        for i, o in enumerate(starts[offset:]):
            yield o, f.name[o], methods[(i * 7 + offset) % len(methods)]

    def method_word(m):
        return f.name[m]

    fill("partners-method-top", 8, (
        (2, (f"Which collaborator of {n} has published the most papers using {method_word(m)}?",
             f"Trong các tổ chức hợp tác với {n}, tổ chức nào có nhiều bài báo dùng {method_word(m)} nhất?"),
         top(f.orgs(f.links[m], f.partners(o))), top(f.orgs(f.links[m], [o])), (), top(f.orgs(f.links[m]))) for o, n, m in pairs(0)))
    fill("partners-growth", 8, (
        (2, (f"Which organizations collaborating with {n} increased their share of {method_word(m)} papers after 2022?",
             f"Những tổ chức nào hợp tác với {n} đã tăng tỷ trọng bài báo dùng {method_word(m)} sau năm 2022?"),
         top({k: round(v, 12) for k, v in share_growth(f, f.partners(o), m, 2022).items()}), None, ()) for o, n, m in pairs(1)))
    fill("partners-count", 6, (
        (2, (f"How many papers by the organizations that collaborate with {n} use {method_word(m)}?",
             f"Các tổ chức hợp tác với {n} có tổng cộng bao nhiêu bài báo dùng {method_word(m)}?"),
         (["#"], len(f.union(f.partners(o)) & f.links[m])), (["#"], len(f.org_papers[o] & f.links[m])), ())
        for o, n, m in pairs(2)))
    cited = top({o: sum(f.citations[x] for x in p) for o, p in f.org_papers.items()})
    fill("partners-cited", 6, (
        (2, (f"Among the partners of {n}, which organization's papers are cited most in the collection?",
             f"Trong các đối tác của {n}, bài báo của tổ chức nào được trích dẫn nhiều nhất trong bộ dữ liệu?"),
         top({p: sum(f.citations[x] for x in f.org_papers[p]) for p in f.partners(o)}), None, (), cited) for o, n, _ in pairs(3)))
    partner = {o: top(f.shared[o]) for o in starts}
    fill("top-partner-subject", 8, (
        (2, (f"What topic does the top collaborator of {n} publish on most?",
             f"Đối tác hợp tác nhiều nhất của {n} công bố nhiều nhất về chủ đề nào?"),
         top(f.subjects("Topic", f.org_papers[partner[o][0][0]])), top(f.subjects("Topic", f.org_papers[o])), ())
        for o, n, _ in pairs(4) if len(partner[o][0]) == 1))
    leaders = [(t, top(f.orgs(f.links[t]))) for t in [*topics, *methods]]
    leaders = [(t, ids[0]) for t, (ids, _) in leaders
               if len(ids) == 1 and f.name[ids[0]] not in OWN_INSTITUTES]
    fill("leader-partner", 5, (
        (2, (f"Which organization collaborates most with the organization that has the most papers on {f.name[t]}?",
             f"Tổ chức nào hợp tác nhiều nhất với tổ chức có nhiều bài báo nhất về {f.name[t]}?"),
         top(f.shared[o]), None, ()) for t, o in leaders[::2]))
    fill("leader-partners-method", 3, (
        (3, (f"Take the organization with the most papers on {f.name[t]}. Which of its collaborators has the most papers "
             f"using {f.name[m]}?",
             f"Lấy tổ chức có nhiều bài báo nhất về {f.name[t]}. Trong các tổ chức hợp tác với tổ chức đó, tổ chức nào có "
             f"nhiều bài báo dùng {f.name[m]} nhất?"),
         top(f.orgs(f.links[m], f.partners(o))), top(f.orgs(f.links[m], [o])), (), top(f.orgs(f.links[m])))
        for j in range(6) for i, (t, o) in enumerate(leaders[1::2])
        for m in [methods[(i + 4 * j) % len(methods)]] if t != m))
    fill("control-top", 5, (
        (1, (f"Which organization has the most papers using {f.name[m]}?", f"Tổ chức nào có nhiều bài báo dùng {f.name[m]} nhất?"),
         top(f.orgs(f.links[m])), None, ()) for m in methods[3:]))
    fill("control-two-parts", 6, (
        (1, (f"How many papers does {n} have, and which organization does it collaborate with most?",
             f"{n} có bao nhiêu bài báo, và hợp tác nhiều nhất với tổ chức nào?"),
         partner[o], None, (len(f.org_papers[o]),)) for o, n, _ in pairs(6)))
    fill("control-count", 5, (
        (1, (f"How many papers does {n} have in 2024?", f"Năm 2024, {n} có bao nhiêu bài báo?"),
         (["#"], len({p for p in f.org_papers[o] if year(p) == 2024})), None, ()) for o, n, _ in pairs(12)))

    CASES_V2.parent.mkdir(parents=True, exist_ok=True)
    CASES_V2.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    (CASES_V2.parent / "receipt.json").write_text(json.dumps({
        "cases_sha256": hashlib.sha256(CASES_V2.read_bytes()).hexdigest(), "graph_sha256": hashlib.sha256(raw).hexdigest(),
        "cases": len(cases), "author": "claude-opus-5-5 (AI-written templates, references counted from the graph)",
    }, indent=2) + "\n")
    for c in cases:
        print(c["id"], c["shape"], c["question"], "=>", c["answer_names"], round(c["value"], 4), c["parts"])


def build_v3(graph_path: Path, out: Path = CASES_V3, prefix: str = "m3", earlier=(CASES, CASES_V2), shift: int = 0) -> None:
    """``out``, ``prefix``, ``earlier`` and ``shift`` (which subject goes with which organization) make v4 the same way.

    Fresh questions after v1 and v2 were used: other starting organizations, "partner organization" instead of the
    ambiguous "collaborator", and shapes v2 did not have. Unique answers that a shortcut would not give."""
    raw = graph_path.read_bytes()
    f = Facts(json.loads(raw))
    asked = " ".join(c["question"] for file in earlier for c in read(file))
    orgs = [o for o, _ in Counter({o: len(p) for o, p in f.org_papers.items()}).most_common(200 if not shift else 400)
            if f.name[o] not in OWN_INSTITUTES | MORE_OWN_INSTITUTES and f.name[o] not in asked and len(f.partners(o)) >= 8]
    methods = [m for m, _ in Counter({m: len(p) for m, p in f.links.items() if f.kind[m] == "Method"}).most_common(22)]
    tasks = [t for t, _ in Counter({t: len(p) for t, p in f.links.items() if f.kind[t] == "Task"}).most_common(14)]
    if shift:  # v3 came out without two organizations of one name; v4 makes sure of it
        names = Counter(f.name[o] for o in f.org_papers)
        orgs = [o for o in orgs if names[f.name[o]] == 1]
    cases: list[dict] = []

    def top(scores):
        return best(scores) if scores else ([], 0)

    def recent(papers, after=2023):
        return {p for p in papers if year(p) >= after}

    def fill(shape, count, hops, make) -> None:
        made, answers = 0, Counter()
        for i, o in enumerate(orgs):
            if made == count:
                return
            if any(f.name[o] in c["question"] for c in cases):
                continue
            questions, (ids, value), shortcuts, parts = make(i, o, f.name[o])
            key = tuple(ids)
            if len(ids) != 1 or value <= 0 or any(s == (ids, value) if ids == ["#"] else s[0] == ids for s in shortcuts):
                continue
            if ids != ["#"] and answers[key] >= 2:
                continue
            answers[key] += 1
            made += 1
            cases.append({"id": f"{prefix}-{len(cases) + 1:02d}", "split": "test", "shape": shape, "hops": hops,
                          "question": questions[len(cases) % 2], "answer_ids": ids,
                          "answer_names": [f.name.get(x, x) for x in ids], "value": value, "parts": parts,
                          "skip": [o] if shape == "second-step" else []})
        if made < count:
            raise ValueError(f"{shape}: only {made} cases")

    def partner_method(i, o, n):
        m = methods[(i + shift) % len(methods)]
        return ((f"Which partner organization of {n} has the most papers using {f.name[m]}?",
                 f"Tổ chức đối tác nào của {n} có nhiều bài báo dùng {f.name[m]} nhất?"),
                top(f.orgs(f.links[m], f.partners(o))), [top(f.orgs(f.links[m])), top(f.orgs(f.links[m], [o]))], [])

    def partner_task_count(i, o, n):
        t = tasks[(i + shift) % len(tasks)]
        return ((f"How many papers have the partner organizations of {n} published on {f.name[t]}?",
                 f"Các tổ chức đối tác của {n} đã công bố bao nhiêu bài báo về {f.name[t]}?"),
                (["#"], len(f.union(f.partners(o)) & f.links[t])),
                [(["#"], len(f.org_papers[o] & f.links[t])), (["#"], len(f.links[t]))], [])

    def partner_recent(i, o, n):
        ranked = {p: len(recent(f.org_papers[p], 2025)) for p in f.partners(o)}
        return ((f"Among the partner organizations of {n}, which one published the most papers in 2025?",
                 f"Trong các tổ chức đối tác của {n}, tổ chức nào công bố nhiều bài báo nhất năm 2025?"),
                top(ranked), [top({x: len(recent(p, 2025)) for x, p in f.org_papers.items()})], [])

    def partner_growth(i, o, n):
        m = methods[(i + 3 + shift) % len(methods)]
        grown = {k: round(v, 12) for k, v in share_growth(f, f.partners(o), m, 2022).items()}
        everyone = {k: round(v, 12) for k, v in share_growth(f, f.org_papers, m, 2022).items()}
        return ((f"Which partner organization of {n} increased its share of {f.name[m]} papers the most after 2022?",
                 f"Tổ chức đối tác nào của {n} tăng tỷ trọng bài báo dùng {f.name[m]} nhiều nhất sau năm 2022?"),
                top(grown), [top(everyone)], [])

    def closest_partner_method(i, o, n):
        ids, _ = top(f.shared[o])
        gold = top(f.subjects("Method", f.org_papers[ids[0]])) if len(ids) == 1 else ([], 0)
        return ((f"Which method appears most often in papers by the closest partner organization of {n}?",
                 f"Phương pháp nào xuất hiện nhiều nhất trong các bài báo của đối tác thân thiết nhất của {n}?"),
                gold, [top(f.subjects("Method", f.org_papers[o]))], [])

    def second_step(i, o, n):
        ids, _ = top(f.shared[o])
        gold = top({k: v for k, v in f.shared[ids[0]].items() if k != o}) if len(ids) == 1 else ([], 0)
        if len(ids) == 1 and f.name[ids[0]] in OWN_INSTITUTES | MORE_OWN_INSTITUTES:
            gold = ([], 0)
        return ((f"Take the closest partner organization of {n}. Apart from {n}, who is that organization's closest partner?",
                 f"Xét đối tác thân thiết nhất của {n}. Ngoài {n}, đối tác thân thiết nhất của tổ chức đó là ai?"),
                gold, [top(f.shared[o])], [])

    def two_parts(i, o, n):
        return ((f"How many papers did {n} publish in 2025, and who is its closest partner organization?",
                 f"Năm 2025 {n} công bố bao nhiêu bài báo, và đối tác thân thiết nhất là tổ chức nào?"),
                top(f.shared[o]), [], [len(recent(f.org_papers[o], 2025))])

    def own_method(i, o, n):
        return ((f"Which method does {n} use in the most papers?", f"{n} dùng phương pháp nào trong nhiều bài báo nhất?"),
                top(f.subjects("Method", f.org_papers[o])), [], [])

    for shape, count, hops, make in (
            ("partner-method", 6, 2, partner_method), ("partner-task-count", 5, 2, partner_task_count),
            ("partner-recent", 5, 2, partner_recent), ("partner-growth", 6, 2, partner_growth),
            ("closest-partner-method", 5, 2, closest_partner_method), ("second-step", 3, 2, second_step),
            ("control-two-parts", 5, 1, two_parts), ("control-own-method", 5, 1, own_method)):
        fill(shape, count, hops, make)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    (out.parent / "receipt.json").write_text(json.dumps({
        "cases_sha256": hashlib.sha256(out.read_bytes()).hexdigest(), "graph_sha256": hashlib.sha256(raw).hexdigest(),
        "cases": len(cases), "author": "claude-opus-5-5 (AI-written templates, references counted from the graph)",
    }, indent=2) + "\n")
    for c in cases:
        print(c["id"], c["shape"], c["question"], "=>", c["answer_names"], round(c["value"], 4), c["parts"])


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run(args) -> None:
    from scientific_network.rag import agent
    from scientific_network.rag.llm import LLMClient, LLMConfig
    from scientific_network.rag.tools import InMemoryGraphBackend, RAGToolset

    class ThinkingClient(LLMClient):
        """The model reasons before each reply. The reply's own token limit stays; the reasoning gets room of its own."""

        thought, replies, tokens = 0, 0, 0

        def _body(self, messages, schema, schema_name, max_tokens):
            return super()._body(messages, schema, schema_name, (max_tokens or self.config.max_tokens) + THINKING_TOKENS)

        def _post(self, body):
            payload = super()._post(body)
            self.replies += 1
            self.thought += bool((payload["choices"][0]["message"].get("reasoning_content") or "").strip())
            self.tokens += int((payload.get("usage") or {}).get("completion_tokens") or 0)
            return payload

    agent.TIME_BUDGET_S = 600.0  # parallel questions wait for each other; the same for every version compared
    graph = json.loads(args.graph.read_text(encoding="utf-8"))
    toolset = RAGToolset(InMemoryGraphBackend(graph), analysis_dir=ROOT / "reports/final-exam/analysis-v2",
                         rag_dir=ROOT / "reports/final-exam/rag-v1", graph_path=None)
    toolset.find_mentions("warm up")
    cases = [c for file in args.cases for c in read(file) if not args.split or c["split"] == args.split]
    # A fixed shuffle, demo first: if time runs out, what is missing is spread over the shapes.
    cases.sort(key=lambda c: (c["split"] != "demo", hashlib.sha256(c["id"].encode()).hexdigest()))
    if args.only:
        cases = [c for c in cases if c["id"] in args.only.split(",")]
    part, parts = map(int, args.shard.split("/"))
    cases = cases[part - 1::parts]
    jobs = [(c, n) for c in cases for n in range(args.demo_runs if c["split"] == "demo" else 1)]
    args.out.mkdir(parents=True, exist_ok=True)
    path, lock, started = args.out / f"{args.label}.jsonl", threading.Lock(), time.monotonic()

    def one(job) -> None:
        case, attempt = job
        left = args.limit_s - (time.monotonic() - started)
        record = {"id": case["id"], "run": attempt, "label": args.label, "model": args.model}
        if left <= 0:
            record["error"] = "not run: time limit"
        else:
            t = time.monotonic()
            config = LLMConfig(base_url=args.url, model=args.model, seed=attempt, max_tokens=1200, timeout=left,
                               enable_thinking=args.thinking)
            llm = (ThinkingClient if args.thinking else LLMClient)(config)
            try:
                got = agent.run_ask(case["question"], toolset=toolset, llm=llm)
                record.update({k: got.get(k) for k in ("outcome", "answer", "answer_steps", "agent", "language")})
                record["steps"] = [{k: s.get(k) for k in (
                    "step", "tool", "args", "status", "depends_on", "note", "total_count", "input_sets")}
                    | {"rows": s["rows"][:5]} for s in got["steps"]]
            except Exception as problem:  # noqa: BLE001 - one failed question must not lose the others
                record["error"] = f"{type(problem).__name__}: {problem}"[:300]
            record["seconds"] = round(time.monotonic() - t, 1)
            if args.thinking:
                record["thinking"] = {"replies": llm.replies, "with_reasoning": llm.thought, "tokens": llm.tokens}
        with lock, path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(args.label, case["id"], record.get("outcome"), record.get("seconds"), record.get("error", ""), flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(one, jobs))
    print(f"{args.label}: {len(jobs)} questions in {time.monotonic() - started:.0f} s", flush=True)


#: Room for the reasoning of one reply; the server stops it there (``--reasoning-budget``).
THINKING_TOKENS = 1024
VALUE_KEYS = ("paper_count", "support_count", "citations", "value", "share_delta")


#: An answer that tells the reader the data is missing is not right, whatever its step holds. Added after the v4 run,
#: where four answers counted as right said this.
DENIES = re.compile(
    r"(?-i:INCOMPLETE:)|(?:results?|data|steps?)[^.]{0,80}(?:do(?:es)? not|did not) (?:contain|include|provide|show|specify|list|identify|say)"
    r"|not (?:provided|identified|specified|explicitly|available) in the|impossible to determine|cannot be determined"
    r"|không (?:chứa|cung cấp|có thông tin|thể xác định|bao gồm)", re.I)


def correct(case: dict, record: dict) -> bool:
    """The right entity leads a step the answer rests on, with the reference value, and the text names it."""
    answer = record.get("answer") or ""
    if DENIES.search(answer):
        return False
    numbers = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", answer)}
    if not set(map(float, case["parts"])) <= numbers:
        return False
    if case["answer_ids"] == ["#"]:
        return float(case["value"]) in numbers
    for step in record.get("steps") or []:
        if step["step"] not in (record.get("answer_steps") or []) or not step["rows"]:
            continue
        row = next((r for r in step["rows"] if r.get("id") not in case.get("skip", [])), {})
        values = [row[k] for k in VALUE_KEYS if isinstance(row.get(k), (int, float))]
        # 0.5%: the tools leave out a partner's own branches (3 of 222 for Tsinghua), the raw edges do not.
        allowed = max(0.006, 0.005 * case["value"]) if case["value"] > 200 else 0.006
        if row.get("id") in case["answer_ids"] and any(abs(v - case["value"]) < allowed for v in values):
            return str(row["name"]).casefold() in answer.casefold()
    return False


def score(paths: list[Path]) -> None:
    cases = {c["id"]: c for file in ALL_CASES if file.exists() for c in read(file)}
    for path in paths:
        records = read(path)
        marks = [(cases[r["id"]], correct(cases[r["id"]], r)) for r in records]
        print(f"\n{path.name}: " + ", ".join(
            f"{name} {sum(ok for _, ok in group)}/{len(group)}" for name, group in (
                ("multi-hop", [m for m in marks if m[0]["split"] == "test" and m[0]["hops"] > 1]),
                ("controls", [m for m in marks if m[0]["split"] == "test" and m[0]["hops"] == 1]),
                ("demo", [m for m in marks if m[0]["split"] == "demo"]))))
        for r, (case, ok) in sorted(zip(records, marks), key=lambda x: (x[0]["id"], x[0]["run"])):
            a = r.get("agent") or {}
            print(f"  {'ok ' if ok else 'NO '} {r['id']} {r.get('outcome')} rounds={a.get('rounds')} "
                  f"rechecked={a.get('chain_rechecked')} {r.get('seconds')}s {r.get('error', '')}")


def compare(old: Path, new: Path, prefix: str = "") -> None:
    """Paired result on the questions both versions finished."""
    cases = {c["id"]: c for file in ALL_CASES if file.exists() for c in read(file)}
    marks = [{(r["id"], r["run"]): (correct(cases[r["id"]], r), r) for r in read(path) if "error" not in r and r["id"].startswith(prefix)} for path in (old, new)]
    shared = sorted(set(marks[0]) & set(marks[1]))
    print(f"\n{old.stem} -> {new.stem}: {len(shared)} answered by both")
    groups = defaultdict(list)
    for key in shared:
        case, pair = cases[key[0]], (marks[0][key][0], marks[1][key][0])
        group = "demo" if case["split"] == "demo" else "multi-hop" if case["hops"] > 1 else "controls"
        groups[group].append(pair)
        if group != "demo":
            groups["  " + case.get("shape", "v1")].append(pair)
    for group, pairs in sorted(groups.items(), key=lambda g: (g[0].startswith(" "), g[0])):
        print(f"{group:28} {sum(a for a, _ in pairs)}/{len(pairs)} -> {sum(b for _, b in pairs)}/{len(pairs)}  "
              f"better {sum(b > a for a, b in pairs)}, worse {sum(b < a for a, b in pairs)}")
    for name, mark in zip(("old", "new"), marks):
        records = [mark[k][1] for k in shared]
        print(name, "median s", sorted(r["seconds"] for r in records)[len(records) // 2], "mean rounds",
              round(sum((r.get("agent") or {}).get("rounds", 0) for r in records) / len(records), 2), "rechecked",
              sum(bool((r.get("agent") or {}).get("chain_rechecked")) for r in records))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    b = commands.add_parser("build")
    b.add_argument("--graph", type=Path, default=GRAPH)
    b.add_argument("--set", choices=("v1", "v2", "v3", "v4", "v5"), default="v1")
    r = commands.add_parser("run")
    r.add_argument("--graph", type=Path, default=GRAPH)
    r.add_argument("--cases", type=Path, nargs="+", default=ALL_CASES)
    r.add_argument("--url", default="http://127.0.0.1:8080/v1")
    r.add_argument("--model", default="qwen3.5-4b-q4_k_m")
    r.add_argument("--label", required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--split", choices=("test", "demo"))
    r.add_argument("--demo-runs", type=int, default=3)
    r.add_argument("--workers", type=int, default=8)
    r.add_argument("--thinking", action="store_true", help="let the model reason before each reply")
    r.add_argument("--only", default="", help="comma-separated question IDs, to finish a run that was cut off")
    r.add_argument("--shard", default="1/1", help="part of the questions to run, such as 1/2")
    r.add_argument("--limit-s", type=float, default=240.0)
    s = commands.add_parser("score")
    s.add_argument("paths", type=Path, nargs="+")
    c = commands.add_parser("compare")
    c.add_argument("old", type=Path)
    c.add_argument("new", type=Path)
    c.add_argument("--prefix", default="", help="question ids to compare, such as m3")
    args = parser.parse_args()
    if args.command == "build":
        {"v1": build, "v2": build_v2, "v3": build_v3, "v4": lambda graph: build_v3(
            graph, CASES_V4, "m4", (CASES, CASES_V2, CASES_V3), shift=5),
         "v5": lambda graph: build_v3(graph, CASES_V5, "m5", (CASES, CASES_V2, CASES_V3, CASES_V4), shift=11)}[args.set](args.graph)
    elif args.command == "run":
        run(args)
    elif args.command == "compare":
        compare(args.old, args.new, args.prefix)
    else:
        score(args.paths)


if __name__ == "__main__":
    main()
