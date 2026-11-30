/**
 * What the walk draws, checked on every recorded demo answer without a browser or API: a link's
 * relation comes from the data or is marked as Ask's own, and every node has a name.
 */
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { buildTurnModel, edgeKind, graphModelToCanvasSubgraph, type AskTurnLike, type GraphModel } from "../src/lib/askModel";

// Read only: the recorded answers are never rewritten. Every recording must keep drawing: the
// first holds results saved before D046, the second D046 results, the third the current shape (D047).
const FILES = ["demo-cache", "demo-cache-v2", "demo-cache-v3"];
// The fewest walks each file must still draw. The first recording's rankings came without links.
const DRAWN: Record<string, number> = { "demo-cache": 2, "demo-cache-v2": 4, "demo-cache-v3": 4 };
const recorded: Array<{ demo_id: string; question: string; result: any }> = FILES.flatMap((file) => {
  const cache = JSON.parse(readFileSync(new URL(`../../../../reports/final-exam/rag-v1/${file}.json`, import.meta.url), "utf8"));
  const demos: Array<{ demo_id: string; question: string; result: any }> = Array.isArray(cache.demos) ? cache.demos : Object.values(cache.demos);
  return demos.map((d) => ({ ...d, demo_id: `${file}/${d.demo_id}` }));
});
// The cache stores the subgraph as two lists; the API serves them as `subgraph`.
const demos = recorded.map((d) => ({ ...d, result: { ...d.result, subgraph: { nodes: d.result.subgraph_nodes || [], edges: d.result.subgraph_edges || [] } } }));

/** Every relation the answer's own data names, in its step rows or subgraph. */
function relationsIn(value: unknown, found = new Set<string>()): Set<string> {
  if (Array.isArray(value)) value.forEach((v) => relationsIn(v, found));
  else if (value && typeof value === "object")
    for (const [key, v] of Object.entries(value)) {
      if (key === "relation" && typeof v === "string" && v) found.add(v);
      else relationsIn(v, found);
    }
  return found;
}

function turn(result: any, question: string, steps: any[], running: boolean): AskTurnLike {
  const ambiguous = !running && result.ambiguous?.length && !steps.length;
  return {
    id: "t",
    question,
    mode: result.mode || "auto",
    status: running ? "running" : ambiguous ? "ambiguous" : "done",
    stage: null,
    linked: result.linked || [],
    plan: result.plan || [],
    planArrived: true,
    steps,
    subgraph: running ? null : result.subgraph || null,
    answer: running ? "" : result.answer || "",
    evidence: running ? {} : result,
    result: running ? null : result,
  };
}

function checkWalk(graph: GraphModel, data: Set<string>, label: string) {
  for (const node of graph.nodes) {
    expect(node.name.trim(), `${label}: node ${node.id} has a name`).not.toBe("");
    expect((node.short || node.name).trim(), `${label}: node ${node.id} has a label`).not.toBe("");
  }
  for (const edge of graph.edges) if (edge.relation != null) expect([...data], `${label}: ${edge.id} says ${edge.relation}`).toContain(edge.relation);
  const canvas = graphModelToCanvasSubgraph(graph, "test-version");
  for (const [i, edge] of canvas.edges.entries()) {
    const source = graph.edges[i].relation;
    expect(edge.relation, `${label}: ${edge.edge_id}`).toBe(source ?? "ASK_WALK");
    if (edgeKind(source) !== "graph") expect(edge.validation_status, `${label}: ${edge.edge_id}`).toBe("not a graph edge");
  }
}

test("no recorded demo draws a relation its data does not name, and every walk node has a name", () => {
  const withWalk: string[] = [];
  for (const demo of demos) {
    const steps: any[] = demo.result.steps || [];
    const data = relationsIn([steps, demo.result.subgraph]);
    // As it grows, one step at a time, and as it settles.
    for (let n = 1; n <= steps.length; n++) {
      const growing = buildTurnModel(turn(demo.result, demo.question, steps.slice(0, n), true)).evidence.graph;
      if (growing) checkWalk(growing, data, `${demo.demo_id} at step ${n}`);
    }
    const graph = buildTurnModel(turn(demo.result, demo.question, steps, false)).evidence.graph;
    if (!graph) continue;
    withWalk.push(demo.demo_id);
    checkWalk(graph, data, demo.demo_id);
    if (!data.has("RELATED_TO")) expect(graph.edges.map((e) => e.relation), demo.demo_id).not.toContain("RELATED_TO");
  }
  // The check means nothing if the walks stop being built.
  for (const file of FILES) expect(withWalk.filter((id) => id.startsWith(`${file}/`)).length, `${file}: ${withWalk.join(", ")}`).toBeGreaterThanOrEqual(DRAWN[file]);
});

test("RELATED_TO is drawn only for the link that says so; no link gains a relation", () => {
  const nodes = ["method:a", "method:b", "method:c"].map((id) => ({ id, label: "Method", name: id.slice(-1), role: "connector" }));
  const subgraph = {
    nodes,
    edges: [
      { source: "method:a", target: "method:b", relation: "RELATED_TO", edge_id: "edge:1" },
      { source: "method:b", target: "method:c" },
    ],
  };
  const graph = buildTurnModel(turn({ subgraph, steps: [], linked: [], plan: [] }, "How are they connected?", [], false)).evidence.graph!;
  expect(graph.edges.map((e) => e.relation)).toEqual(["RELATED_TO", null]);
  expect(graphModelToCanvasSubgraph(graph, "test-version").edges.map((e) => e.relation)).toEqual(["RELATED_TO", "ASK_WALK"]);
});
