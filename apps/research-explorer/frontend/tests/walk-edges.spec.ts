/**
 * What the walk draws, checked on every recorded demo answer without a browser or API: a link's
 * relation comes from the data or is marked as Ask's own, and every node has a name.
 */
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { buildTurnModel, edgeKind, graphModelToCanvasSubgraph, type AskTurnLike, type GraphModel } from "../src/lib/askModel";

// Read only: the recorded answers are never rewritten. Both recordings must keep drawing: the
// first holds results saved before D046, the second the current result shape.
const recorded: Array<{ demo_id: string; question: string; result: any }> = ["demo-cache.json", "demo-cache-v2.json"].flatMap((file) => {
  const cache = JSON.parse(readFileSync(new URL(`../../../../reports/final-exam/rag-v1/${file}`, import.meta.url), "utf8"));
  const demos: Array<{ demo_id: string; question: string; result: any }> = Array.isArray(cache.demos) ? cache.demos : Object.values(cache.demos);
  return demos.map((d) => ({ ...d, demo_id: `${file.replace(".json", "")}/${d.demo_id}` }));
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
    parsed: result.parsed || null,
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
  const expected = ["demo-01-worked-example", "demo-03-method-task-cooccurrence", "demo-05-causal-lift", "demo-07-local-gnn"];
  expect(withWalk).toEqual(expect.arrayContaining(["demo-cache", "demo-cache-v2"].flatMap((file) => expected.map((id) => `${file}/${id}`))));
});

test("RELATED_TO is drawn only for the link whose row says so; a link with no relation is Ask's own", () => {
  const rows = [
    { source: "method:a", target: "method:b", relation: "RELATED_TO", edge_id: "edge:1", source_id: "method:a", target_id: "method:b" },
    { source: "method:b", target: "method:c" },
  ];
  const steps = [{ step: 1, tool: "path", args: {}, rows, total: 2 }];
  const graph = buildTurnModel(turn({ steps, linked: [], plan: [] }, "How are they connected?", steps, false)).evidence.graph!;
  expect(graph.edges.map((e) => e.relation)).toEqual(["RELATED_TO", null]);
  expect(graphModelToCanvasSubgraph(graph, "test-version").edges.map((e) => e.relation)).toEqual(["RELATED_TO", "ASK_WALK"]);
});
