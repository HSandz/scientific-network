/**
 * D046: what Ask draws and exports comes from the result's own metric, roles and kind. Checked
 * on invented results, without a browser or API.
 */
import { expect, test } from "@playwright/test";
import { buildGraph, buildNameIndex, buildTables, chooseChart, edgeKind, graphEmptyText, type TraceStep } from "../src/lib/askModel";
import { sortedOrder, tableCsv } from "../src/lib/tableData";

const org = (i: number) => `organization:T${i}`;
const row = (i: number, papers: number, extra: Record<string, unknown> = {}) => ({ group_key: org(i), label: `Org ${i}`, paper_count: papers, rank: i, paper_ids: [`paper:t:${i}`], ...extra });

function ranking(overrides: Partial<TraceStep> = {}): TraceStep {
  return {
    step: 1,
    tool: "aggregate",
    args: { entity_ids: [], by: "organization", metric: "paper_count", limit: 1 },
    rows: [row(1, 90)],
    row_count: 1,
    status: "ok",
    result_kind: "ranking",
    metric: "paper_count",
    metric_label: "Papers",
    total_count: 40,
    context_rows: [row(2, 70), row(3, 65)],
    basis: "paper_affiliation",
    depends_on: [],
    ...overrides,
  };
}

const subgraph = {
  nodes: [
    { id: org(1), label: "Organization", name: "Org 1", role: "result", role_step: 1, rank: 1, value: 90 },
    { id: org(2), label: "Organization", name: "Org 2", role: "comparison", role_step: 1, rank: 2, value: 70 },
    { id: "researcher:T1", label: "Researcher", name: "Ada Marsh", role: "connector", role_step: 1 },
    { id: "paper:t:1", label: "Paper", name: "A study", role: "evidence", role_step: 1 },
    { id: "method:T1", label: "Method", name: "graphs", role: "anchor", role_step: 1 },
  ],
  edges: [
    { edge_id: "a", relation: "AFFILIATED_WITH", source: "researcher:T1", target: org(1), kind: "graph", support_count: 3 },
    { edge_id: "w", relation: "AUTHORED", source: "researcher:T1", target: "paper:t:1", kind: "graph" },
    { edge_id: "c", relation: "SHARED_PAPERS", source: org(1), target: "method:T1", kind: "computed", support_count: 9 },
    { edge_id: "x", relation: "AUTHORED", source: "researcher:T1", target: "paper:not-sent", kind: "graph" },
  ],
};

const index = (steps: TraceStep[]) => buildNameIndex([], steps, subgraph);

test("a ranking's graph holds only what the result sent, with counted links marked", () => {
  const steps = [ranking()];
  const graph = buildGraph(steps, [], subgraph, index(steps))!;
  expect(graph.mode).toBe("evidence");
  const drawn = new Set(graph.nodes.map((n) => n.id));
  expect([...drawn].sort()).toEqual(subgraph.nodes.map((n) => n.id).sort());
  // Every link drawn was sent, in the same direction; one to a node that is not there is not.
  const sent = new Set(subgraph.edges.map((e) => `${e.source}>${e.target}>${e.relation}`));
  for (const e of graph.edges) expect(sent.has(`${e.source.id}>${e.target.id}>${e.relation}`)).toBe(true);
  expect(graph.edges).toHaveLength(3);
  expect(graph.edges.filter((e) => edgeKind(e.relation) === "computed")).toHaveLength(1);
  const answer = graph.nodes.find((n) => n.id === org(1))!;
  const next = graph.nodes.find((n) => n.id === org(2))!;
  expect([answer.highlight, answer.context, next.context]).toEqual([true, undefined, true]);
  expect(answer.r).toBeGreaterThan(next.r);
  expect(next.meaning).toContain("not part of the answer");
  expect(graph.caption).toContain("larger dots for more papers");
  expect(graph.caption).not.toContain("higher papers");
});

test("a chart follows the result's metric and sets the next entries apart", () => {
  const steps = [ranking()];
  const chart = chooseChart(steps, buildTables(steps, index(steps)), index(steps));
  expect(chart.kind).toBe("bars");
  if (chart.kind !== "bars") return;
  expect(chart.panels[0].items.map((i) => [i.name, i.value, !!i.muted])).toEqual([["Org 1", 90, false], ["Org 2", 70, true], ["Org 3", 65, true]]);
  expect(chart.caption).toContain("the leader of 40");

  const central = [ranking({
    tool: "rank", args: { network: "N2", measure: "betweenness" }, metric: "betweenness", metric_label: "Betweenness centrality",
    rows: [{ id: org(1), name: "Org 1", label: "Organization", betweenness: 5000.2, rank: 1 }, { id: org(2), name: "Org 2", label: "Organization", betweenness: 12.5, rank: 2 }],
    context_rows: [], total_count: 2, basis: null,
  })];
  const other = chooseChart(central, buildTables(central, index(central)), index(central));
  expect(other.kind === "bars" && other.panels[0].items.map((i) => i.value)).toEqual([5000.2, 12.5]);
  expect(other.kind === "bars" && other.caption).toContain("Betweenness centrality");
});

test("one value alone is not drawn as a one-bar chart", () => {
  const steps = [ranking({ context_rows: [], total_count: 1 })];
  expect(chooseChart(steps, buildTables(steps, index(steps)), index(steps)).kind).toBe("none");
});

test("a table names its metric, sorts on raw values and exports safely", () => {
  const steps = [ranking({ rows: [row(1, 9, { label: "=SUM(A1)" }), row(2, 100, { label: 'Quoted "Org", Ltd' })], context_rows: [row(3, 5)] })];
  const table = buildTables(steps, index(steps))[0];
  expect(table.title).toContain("Organizations by number of papers");
  expect(table.note).toContain("only when an author listed it");
  const papers = table.columns.find((c) => c.key === "metric")!;
  const order = sortedOrder(table, { key: papers.key, dir: "ascending" });
  expect(order.map((i) => table.rows[i].metric)).toEqual([5, 9, 100]);
  const csv = tableCsv(table, order);
  expect(csv).toContain("'=SUM(A1)");
  expect(csv).toContain('"Quoted ""Org"", Ltd"');
  expect(csv).toContain("Part of the answer");
  expect(csv.split("\r\n")[1].endsWith(",no")).toBe(true);
});

test("an answer without a graph says why for its own kind of result", () => {
  const base = { mode: "multi_hop", status: "done" as const };
  const trend: TraceStep = { step: 1, tool: "trend", args: {}, rows: [{ name: "x" }], status: "ok", result_kind: "trend" };
  expect(graphEmptyText({ ...base, steps: [trend], result: null })).toContain("share of papers over time");
  expect(graphEmptyText({ ...base, steps: [], result: { outcome: "not_found" } as any })).toContain("matches nothing");
  expect(graphEmptyText({ ...base, steps: [ranking({ rows: [] })], result: { outcome: "empty" } as any })).toContain("No records matched");
  for (const text of [trend].map(() => graphEmptyText({ ...base, steps: [trend], result: null }))) expect(text).not.toContain("one ranked table");
});
