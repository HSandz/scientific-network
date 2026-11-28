/**
 * A path answer is drawn from the question's source to its target. Path rows keep the direction
 * the graph stores (src/scientific_network/rag/executor.py passes the tool's rows through), so
 * their `source` and `target` say nothing about the order of the walk. No browser or API.
 */
import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { buildGraph, orderPath, type Row, type TraceStep } from "../src/lib/askModel";
import { layoutWalk } from "../src/lib/walkLayout";

const recorded = JSON.parse(readFileSync(new URL("./fixtures/path-walk-stream.json", import.meta.url), "utf8"));

const org = (k: string) => `organization:test:${k}`;
/** One stored relationship, as the path tool returns it. */
const row = (source: string, target: string): Row => ({ edge_id: `edge:${source}${target}`, source: org(source), target: org(target), relation: "COLLABORATED_WITH", support_count: 1, evidence_ids: [] });

function draw(rows: Row[], from: string, to: string) {
  const steps: TraceStep[] = [{ step: 1, tool: "path", args: { source_id: org(from), target_id: org(to), max_len: 4 }, rows, row_count: rows.length }];
  return buildGraph(steps, [], null, new Map())!;
}
const order = (ids: string[]) => ids.map((id) => id.replace("organization:test:", "")).join(" ");
const ends = (g: ReturnType<typeof draw>) => order(g.nodes.filter((n) => n.strong).map((n) => n.id));

for (const [name, rows, from, to, want] of [
  ["2 hops, the first row stored against the walk", [row("b", "a"), row("b", "c")], "a", "c", "a b c"],
  ["2 hops, both rows stored against the walk", [row("b", "a"), row("c", "b")], "a", "c", "a b c"],
  ["3 hops, every row stored against the walk", [row("b", "a"), row("c", "b"), row("d", "c")], "a", "d", "a b c d"],
  ["3 hops, the source is not in the first row", [row("c", "b"), row("d", "c"), row("b", "a")], "a", "d", "a b c d"],
  ["3 hops asked from the other end", [row("b", "a"), row("c", "b"), row("d", "c")], "d", "a", "d c b a"],
] as const)
  test(`path order: ${name}`, () => {
    const graph = draw([...rows], from, to);
    expect(order(graph.nodes.map((n) => n.id))).toBe(want);
    expect(graph.incomplete).toBe(false);
    expect(graph.nodes.filter((n) => n.strong).map((n) => n.id)).toEqual([org(from), org(to)]);
    // The links are listed along the walk and still point the way the graph stores them.
    expect(graph.edges.map((e) => `${e.source.id}>${e.target.id}`).sort()).toEqual(rows.map((r) => `${r.source}>${r.target}`).sort());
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

for (const [name, rows] of [
  ["a gap", [row("a", "b"), row("c", "d")]],
  ["a fork", [row("a", "b"), row("a", "c"), row("b", "d")]],
  ["a link left over", [row("a", "d"), row("b", "c")]],
  ["a loop back", [row("a", "b"), row("b", "c"), row("c", "a")]],
] as const)
  test(`path order: ${name} is marked incomplete, with no invented order`, () => {
    expect(orderPath([...rows], org("a"), org("d"))).toBeNull();
    const graph = draw([...rows], "a", "d");
    expect(graph.incomplete).toBe(true);
    expect(graph.caption).toContain("Incomplete walk");
    // The rows' own listing, and only the question's names stand out.
    expect(graph.nodes.map((n) => n.id)).toEqual([...new Set(rows.flatMap((r) => [r.source, r.target]))]);
    expect(ends(graph).split(" ").sort()).toEqual(graph.nodes.map((n) => n.id.slice(-1)).filter((k) => k === "a" || k === "d").sort());
  });

test("the recorded Megvii stream draws Megvii, Peking University, Zhejiang University", () => {
  const graph = buildGraph([recorded.step], recorded.parsed.linked, recorded.subgraph, new Map(recorded.subgraph.nodes.map((n: any) => [n.id, { name: n.name, label: n.label }])))!;
  expect(graph.nodes.map((n) => n.name)).toEqual(["Megvii (China)", "Peking University", "Zhejiang University"]);
  expect(graph.nodes.filter((n) => n.strong).map((n) => n.name)).toEqual(["Megvii (China)", "Zhejiang University"]);
  expect(graph.incomplete).toBe(false);
});
