/**
 * A path answer is drawn from the question's source to its target. The server numbers each
 * node's place along the path; stored links keep their own direction. No browser or API.
 */
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { buildGraph, type SubgraphData, type TraceStep } from "../src/lib/askModel";
import { layoutWalk } from "../src/lib/walkLayout";

const org = (k: string) => `organization:test:${k}`;
const order = (ids: string[]) => ids.map((id) => id.replace("organization:test:", "")).join(" ");

/** The path tool's result: nodes numbered along the walk, listed here in another order. */
function pathResult(walk: string[], stored: Array<[string, string]>) {
  const steps: TraceStep[] = [{ step: 1, tool: "path", args: {}, rows: stored.map(([a, b]) => ({ source: org(a), target: org(b), relation: "COLLABORATED_WITH" })), row_count: stored.length, status: "ok", result_kind: "path" }];
  const subgraph: SubgraphData = {
    nodes: walk.map((k, position) => ({ id: org(k), label: "Organization", name: k, position, role: position === 0 || position === walk.length - 1 ? "anchor" : "connector" })).reverse(),
    edges: stored.map(([a, b]) => ({ edge_id: `edge:${a}${b}`, source: org(a), target: org(b), relation: "COLLABORATED_WITH", kind: "graph" })),
  };
  return { steps, subgraph };
}

for (const [name, walk, stored] of [
  ["2 hops, the first link stored against the walk", ["a", "b", "c"], [["b", "a"], ["b", "c"]]],
  ["3 hops, every link stored against the walk", ["a", "b", "c", "d"], [["b", "a"], ["c", "b"], ["d", "c"]]],
  ["3 hops asked from the other end", ["d", "c", "b", "a"], [["b", "a"], ["c", "b"], ["d", "c"]]],
] as Array<[string, string[], Array<[string, string]>]>)
  test(`path order: ${name}`, () => {
    const { steps, subgraph } = pathResult(walk, stored);
    const graph = buildGraph(steps, [], subgraph, new Map())!;
    expect(graph.mode).toBe("path");
    expect(order(graph.nodes.map((n) => n.id))).toBe(walk.join(" "));
    expect(graph.nodes.filter((n) => n.strong).map((n) => n.id)).toEqual([org(walk[0]), org(walk[walk.length - 1])]);
    // The links still point the way the graph stores them.
    expect(graph.edges.map((e) => `${e.source.id}>${e.target.id}`).sort()).toEqual(stored.map(([a, b]) => `${org(a)}>${org(b)}`).sort());
    for (const edge of graph.edges) expect(edge.graphEdge).toMatchObject({ from: edge.source.id, to: edge.target.id });
    // Top to bottom in walking order, on a wide canvas and stacked on a phone.
    for (const width of [1200, 360]) {
      const layout = layoutWalk(graph, width, 700);
      expect(layout.stacked).toBe(width === 360);
      const ys = graph.nodes.map((n) => layout.nodes.get(n.id)!.y);
      expect(ys).toEqual([...ys].sort((a, b) => a - b));
      expect(new Set(ys).size).toBe(ys.length);
    }
  });

test("a path recorded before nodes were numbered still draws every name and link", () => {
  const recorded = JSON.parse(readFileSync(new URL("./fixtures/path-walk-stream.json", import.meta.url), "utf8"));
  const subgraph = { ...recorded.subgraph, nodes: recorded.subgraph.nodes.map(({ position, role, ...node }: any) => node) };
  const graph = buildGraph([recorded.step], recorded.plan.linked, subgraph, new Map())!;
  expect(graph.nodes.map((n) => n.name).sort()).toEqual(["Megvii", "Peking University", "Zhejiang University"]);
  expect(graph.edges).toHaveLength(recorded.subgraph.edges.length);
});
