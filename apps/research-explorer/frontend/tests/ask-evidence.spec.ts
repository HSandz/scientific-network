/**
 * D047: what Ask draws and exports comes from what each result says about itself: its columns,
 * chart description and node roles. Checked on invented results, without a browser or API.
 */
import { expect, test } from "@playwright/test";
import { buildGraph, buildNameIndex, buildTables, chooseChart, edgeKind, graphEmptyText, trimGraph, type SubgraphData, type TraceStep } from "../src/lib/askModel";
import { sortedOrder, tableCsv } from "../src/lib/tableData";

const org = (i: number) => `organization:T${i}`;
const row = (i: number, papers: number, extra: Record<string, unknown> = {}) => ({ id: org(i), name: `Org ${i}`, type: "Organization", paper_count: papers, rank: i, paper_ids: [`paper:t:${i}`], ...extra });

function ranking(overrides: Partial<TraceStep> = {}): TraceStep {
  return {
    step: 1,
    tool: "aggregate",
    args: { by: "organization", metric: "paper_count", limit: 1 },
    title: "Papers by organization: the whole corpus",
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
    columns: [
      { key: "rank", label: "Rank", format: "int" },
      { key: "name", label: "Organization", format: "text" },
      { key: "paper_count", label: "Papers", format: "int" },
    ],
    chart: { type: "bars", value: "paper_count", label: "Papers", format: "int" },
    ...overrides,
  };
}

const measured = { metric: "paper_count", metric_label: "Papers" };
const subgraph: SubgraphData = {
  nodes: [
    { id: org(1), label: "Organization", name: "Org 1", role: "result", rank: 1, value: 90, ...measured },
    { id: org(2), label: "Organization", name: "Org 2", role: "comparison", rank: 2, value: 70, ...measured },
    { id: "researcher:T1", label: "Researcher", name: "Ada Marsh", role: "connector" },
    { id: "paper:t:1", label: "Paper", name: "A study", role: "evidence" },
    { id: "method:T1", label: "Method", name: "graphs", role: "anchor" },
  ],
  edges: [
    { edge_id: "a", relation: "AFFILIATED_WITH", source: "researcher:T1", target: org(1), kind: "paper_affiliation", support_count: 1, paper_ids: ["paper:t:1"] },
    { edge_id: "w", relation: "AUTHORED", source: "researcher:T1", target: "paper:t:1", kind: "graph" },
    { edge_id: "c", relation: "SHARED_PAPERS", source: org(1), target: "method:T1", kind: "computed", support_count: 9, joint_with: [org(2)] },
    { edge_id: "s", relation: "COLLABORATED_WITH", source: org(1), target: org(2), kind: "graph", support_count: null, scope: "whole_corpus" },
    { edge_id: "x", relation: "AUTHORED", source: "researcher:T1", target: "paper:not-sent", kind: "graph" },
  ],
};

const index = (steps: TraceStep[]) => buildNameIndex([], steps, subgraph);
const draw = (sg: SubgraphData, steps: TraceStep[] = [ranking()]) => buildGraph(steps, [], sg, index(steps))!;

test("a graph holds only what the result sent, and says what kind of link each one is", () => {
  const graph = draw(subgraph);
  expect(graph.mode).toBe("evidence");
  expect(graph.nodes.map((n) => n.id).sort()).toEqual(subgraph.nodes.map((n) => n.id).sort());
  const sent = new Set(subgraph.edges.map((e) => `${e.source}>${e.target}>${e.relation}`));
  for (const e of graph.edges) expect(sent.has(`${e.source.id}>${e.target.id}>${e.relation}`)).toBe(true);
  expect(graph.edges).toHaveLength(4);
  const edge = (id: string) => graph.edges.find((e) => e.id === id)!;
  expect(edge("c").title).toContain("9 papers counted by this query, which also match Org 2");
  expect(edgeKind(edge("c").relation)).toBe("computed");
  // An affiliation read from the shown papers is not the stored "ever affiliated" link.
  expect(edge("a").title).toContain("Ada Marsh listed Org 1 on 1 paper shown here");
  expect(edge("a").graphEdge).toBeUndefined();
  expect(edge("s").title).toContain("over the whole corpus");
  expect(edge("w").graphEdge).toMatchObject({ from: "researcher:T1", to: "paper:t:1" });
  const answer = graph.nodes.find((n) => n.id === org(1))!;
  const next = graph.nodes.find((n) => n.id === org(2))!;
  expect([answer.highlight, answer.context, next.context]).toEqual([true, undefined, true]);
  expect(answer.r).toBeGreaterThan(next.r);
  expect(next.meaning).toContain("not part of the answer");
});

test("values of different measures keep their own labels and are not sized against each other", () => {
  const sg: SubgraphData = {
    nodes: [
      { id: org(1), label: "Organization", name: "Org 1", role: "result", value: 90, ...measured },
      { id: org(2), label: "Organization", name: "Org 2", role: "result", value: 0.002, metric: "pagerank", metric_label: "PageRank" },
    ],
    edges: [{ edge_id: "s", relation: "COLLABORATED_WITH", source: org(1), target: org(2), kind: "graph" }],
  };
  const graph = draw(sg);
  expect(graph.nodes.map((n) => [n.value, n.meaning])).toEqual([["90", "papers 90"], ["2.0e-3", "pagerank 2.0e-3"]]);
  expect(graph.nodes[0].r).toBe(graph.nodes[1].r);
  expect(graph.caption).toContain("Values measure different things");
});

test("a large graph keeps the answer joined to what it is about, and drops loose examples first", () => {
  type N = { id: string; role: string };
  const nodes: N[] = [{ id: "subject", role: "anchor" }, { id: "bridge", role: "connector" }];
  const edges: SubgraphData["edges"] = [{ source: "subject", target: "bridge" }];
  for (let i = 0; i < 6; i++) {
    nodes.push({ id: `r${i}`, role: "result" });
    edges.push({ source: "bridge", target: `r${i}` });
    for (let j = 0; j < 20; j++) {
      nodes.push({ id: `p${i}-${j}`, role: "evidence" });
      edges.push({ source: `r${i}`, target: `p${i}-${j}` });
    }
  }
  nodes.push({ id: "loose", role: "evidence" });
  const cut = trimGraph(nodes, edges, 20, 12);
  const kept = new Set(cut.nodes.map((n) => n.id));
  for (const id of ["subject", "bridge", "r0", "r5"]) expect(kept.has(id), id).toBe(true);
  expect(kept.has("loose")).toBe(false);
  // Every drawn node is reachable from the subject along drawn links.
  const reach = new Set(["subject"]);
  for (let grew = true; grew; ) {
    grew = false;
    for (const e of cut.edges)
      for (const [a, b] of [[e.source, e.target], [e.target, e.source]])
        if (reach.has(a) && !reach.has(b)) {
          reach.add(b);
          grew = true;
        }
  }
  expect([...kept].filter((id) => !reach.has(id))).toEqual([]);
});

test("a chart is the one the result describes, with the next entries set apart", () => {
  const chart = chooseChart([ranking()]);
  expect(chart.kind).toBe("bars");
  if (chart.kind !== "bars") return;
  expect(chart.panels[0].items.map((i) => [i.name, i.value, !!i.muted])).toEqual([["Org 1", 90, false], ["Org 2", 70, true], ["Org 3", 65, true]]);
  expect(chart.caption).toContain("The first 1 of 40");
  expect(chooseChart([ranking({ chart: {} })]).kind).toBe("none");
});

test("series, yearly points and before-and-after charts come from the chart description", () => {
  const series = chooseChart([ranking({
    result_kind: "series", context_rows: [],
    rows: [2024, 2025].flatMap((year) => [row(1, year - 2000, { year }), row(2, 1, { year })]),
    chart: { type: "lines", x: "year", value: "paper_count", series: "name", label: "Papers", format: "int" },
  })]);
  expect(series.kind === "lines" && [series.years, series.series.map((s) => s.values)]).toEqual([["2024", "2025"], [[24, 25], [1, 1]]]);

  const points = chooseChart([ranking({
    result_kind: "trend", context_rows: [], rows: [row(1, 3, { share_by_year: { "2024": 0.01, "2025": 0.02 } })],
    chart: { type: "lines", points: "share_by_year", label: "Share of papers", format: "share" },
  })]);
  expect(points.kind === "lines" && [points.unit, points.series[0].values]).toEqual(["pct", [1, 2]]);

  const change = chooseChart([ranking({
    context_rows: [], rows: [row(1, 3, { pre_share: 0.1, post_share: 0.2 }), row(2, 3, { pre_share: null, post_share: 0.3 })],
    chart: { type: "change", from: "pre_share", to: "post_share", from_label: "Up to 2022", to_label: "After 2022", label: "Share" },
  })]);
  expect(change.kind === "dumbbell" && change.items).toEqual([{ name: "Org 1", from: 0.1, to: 0.2 }]);
});

test("one value alone is not drawn as a one-bar chart", () => {
  expect(chooseChart([ranking({ context_rows: [], total_count: 1 })]).kind).toBe("none");
});

test("a table uses the result's columns, sorts on raw values and exports safely", () => {
  const steps = [ranking({ rows: [row(1, 9, { name: "=SUM(A1)" }), row(2, 100, { name: 'Quoted "Org", Ltd' })], context_rows: [row(3, 5)] })];
  const table = buildTables(steps, index(steps))[0];
  expect(table.title).toBe("Papers by organization: the whole corpus");
  expect(table.columns.map((c) => c.label)).toEqual(["Rank", "Organization", "Papers"]);
  expect(table.note).toContain("only when an author listed it");
  const order = sortedOrder(table, { key: "paper_count", dir: "ascending" });
  expect(order.map((i) => table.rows[i].paper_count)).toEqual([5, 9, 100]);
  const csv = tableCsv(table, order);
  expect(csv).toContain("'=SUM(A1)");
  expect(csv).toContain('"Quoted ""Org"", Ltd"');
  expect(csv).toContain("Part of the answer");
  expect(csv.split("\r\n")[1].endsWith(",no")).toBe(true);
});

test("a result saved without columns or a chart still has a table", () => {
  const steps = [ranking({ columns: undefined, chart: undefined, context_rows: [] })];
  const table = buildTables(steps, index(steps))[0];
  expect(table.columns.map((c) => c.key)).toContain("paper_count");
  expect(table.rows[0].name).toBe("Org 1");
  expect(chooseChart(steps).kind).toBe("none");
});

test("an answer without a graph says why for its outcome", () => {
  const base = { status: "done" as const };
  expect(graphEmptyText({ ...base, steps: [], result: { outcome: "not_found" } as any })).toContain("matches nothing");
  expect(graphEmptyText({ ...base, steps: [ranking({ rows: [] })], result: { outcome: "empty" } as any })).toContain("No records matched");
  expect(graphEmptyText({ ...base, steps: [ranking()], result: null })).toContain("no links between entities");
});
