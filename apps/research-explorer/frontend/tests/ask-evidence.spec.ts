/**
 * D047: what Ask draws and exports comes from what each result says about itself: its columns,
 * chart description and node roles. Checked on invented results, without a browser or API.
 */
import { expect, test } from "@playwright/test";
import { answerSteps, buildGraph, buildNameIndex, buildTables, buildTurnModel, chooseChart, edgeKind, formatCell, graphEmptyText, primaryEvidenceTab, trimGraph, type GNode, type GraphModel, type SubgraphData, type TraceStep } from "../src/lib/askModel";
import { sortedOrder, tableCsv } from "../src/lib/tableData";

import { inspectWalk, layoutWalk, type WalkLayout } from "../src/lib/walkLayout";
import type { AskResult } from "../src/types/navigator";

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

test("yearly paper counts stay readable in the table and CSV", () => {
  const steps = [ranking({
    columns: [{ key: "papers_by_year", label: "Papers by year", format: "text" }],
    rows: [row(1, 8, { papers_by_year: { 2021: 4, 2022: 0, 2025: 4 } })],
    context_rows: [],
  })];
  const table = buildTables(steps, index(steps))[0];
  expect(formatCell(table.rows[0].papers_by_year, table.columns[0].format)).toBe("2021: 4, 2022: 0, 2025: 4");
  expect(tableCsv(table, [0])).toBe('Papers by year\r\n"2021: 4, 2022: 0, 2025: 4"\r\n');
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

const resultViews = [
  ["ranking", "chart", "Chart"], ["comparison", "chart", "Chart"], ["series", "chart", "Chart"],
  ["trend", "chart", "Chart"], ["growth", "chart", "Chart"], ["neighborhood", "graph", "Graph"],
  ["path", "graph", "Graph"], ["paper_list", "papers", "Papers"], ["context", "excerpts", "Excerpts"],
  ["findings", "excerpts", "Excerpts"], ["report", "excerpts", "Excerpts"], ["profile", "card", "Table"],
  ["community", "table", "Table"],
] as const;

for (const [kind, primary, tab] of resultViews) {
  test(`the selected ${kind} determines its primary evidence view`, () => {
    const lookup = ranking({ step: 1, tool: "find", result_kind: "entity" });
    const unused = ranking({ step: 2 });
    const chosen = ranking({
      step: 3, result_kind: kind,
      rows: [{ ...row(1, 90), excerpt: "A source passage" }],
      view: { primary, chart: ranking().chart, graph_layout: "layered" },
    });
    const steps = [lookup, unused, chosen];
    const result = { answer_steps: [3] } as AskResult;
    const { evidence } = buildTurnModel({
      status: "done", question: "fixture", linked: [], steps, plan: [], planArrived: true,
      subgraph, evidence: {}, answer: "", result,
    });
    expect(primaryEvidenceTab(evidence)).toBe(tab);
    expect(answerSteps(steps, result.answer_steps).map((step) => step.step)).toEqual([3]);
    expect(evidence.tables.map((table) => table.step)).toEqual([3]);
    expect(evidence.nameMatches.map((table) => table.step)).toEqual([1]);
  });
}

test("a graph with edges inside a role column changes to a force layout", () => {
  const steps = [ranking({ view: { primary: "chart", graph_layout: "layered" } })];
  const graph = buildGraph(steps, [], subgraph, index(steps), false, [1])!;
  expect(graph.layout).toBe("force");
  const { nodes } = layoutWalk(graph, 720, 640);
  expect([...nodes.values()].every((point) => Number.isFinite(point.x) && Number.isFinite(point.y))).toBe(true);
  expect(graph.edges.every((edge) => Math.abs(nodes.get(edge.source.id)!.x - nodes.get(edge.target.id)!.x) >= 1)).toBe(true);
});

test("grouped metrics retain the values and scale for each measure", () => {
  const steps = [ranking(), ranking({
    step: 2, rows: [row(1, 90, { citations: 1000 })],
    context_rows: [row(2, 70, { citations: 50 })],
    chart: { type: "bars", value: "citations", label: "Citations", format: "int" },
  })];
  const chart = chooseChart(steps, [1, 2]);
  expect(chart.kind).toBe("bars");
  if (chart.kind !== "bars") return;
  expect(chart.sourceSteps).toEqual([1, 2]);
  expect(chart.panels[0].items.map(({ name, scaleMax }) => ({ name, scaleMax })))
    .toEqual([{ name: "Papers", scaleMax: 90 }, { name: "Citations", scaleMax: 1000 }]);
});

test("complete count series keep an entity whose paper count is zero in an early year", () => {
  const years = [2021, 2022, 2023];
  const period = { year_min: years[0], year_max: years[2] };
  const yearCounts = (step: number, presentYears: number[]) => ranking({
    step, result_kind: "series", metric: "paper_count", title: `Entity ${step}`,
    args: { by: "year", filters: period }, total_count: presentYears.length,
    rows: presentYears.map((year) => ({ year, paper_count: step })),
    chart: { type: "lines", x: "year", value: "paper_count", label: "Papers", format: "int" },
  });
  const chart = chooseChart([yearCounts(1, years), yearCounts(2, years.slice(1))], [1, 2]);
  expect(chart.kind).toBe("lines");
  if (chart.kind !== "lines") return;
  expect(chart.years).toEqual(["2021", "2022", "2023"]);
  expect(chart.series.map((series) => series.values)).toEqual([[1, 1, 1], [0, 2, 2]]);
});


function occludedLink(): { model: GraphModel; layout: WalkLayout } {
  const node = (id: string, column: number): GNode => ({
    id, name: id, short: id, label: "Organization", x: 0, y: 0, r: 9, column, reveal: 1, touched: 1,
  });
  const a = node("a", 0);
  const b = node("b", 2);
  const c = node("c", 1);
  const nodes = [a, b, c];
  const model: GraphModel = {
    mode: "evidence", layout: "layered", nodes,
    edges: [{ id: "link", source: a, target: b, weight: 1, reveal: 1, title: "", relation: null }],
    width: 720, height: 640, caption: "", legend: [], steps: 1,
  };
  const points = layoutWalk(model, 720, 640);
  return { model, layout: { ...points, bends: new Map() } };
}

test("visual check measures arc clearance and catches an edge through another dot", () => {
  const { model, layout } = occludedLink();
  expect(inspectWalk(model, layout).edgeThroughNode).toBe(1);
  layout.bends.set("link", 0.35);
  expect(inspectWalk(model, layout).edgeThroughNode).toBe(0);
  const dot = layout.nodes.get("c")!;
  const a = layout.nodes.get("a")!;
  const b = layout.nodes.get("b")!;
  dot.x = (a.x + b.x) / 2;
  dot.y = (a.y + b.y) / 2 - (b.x - a.x) * 0.35 / 2;
  expect(inspectWalk(model, layout).edgeThroughNode).toBe(1);
});

test("visual check catches overlapping dots and counts same-column links by layout", () => {
  const { model, layout } = occludedLink();
  model.edges[0].target.column = model.edges[0].source.column;
  const a = layout.nodes.get("a")!;
  layout.nodes.set("c", { ...a, x: a.x + 19 });
  expect(inspectWalk(model, layout)).toMatchObject({ sameColumn: 1, overlappingNodes: 1 });
  expect(inspectWalk({ ...model, layout: "force" }, layout).sameColumn).toBe(0);
});

test("layered layout routes a line around an intervening column on desktop and phone", () => {
  const { model } = occludedLink();
  for (const width of [720, 390]) {
    const layout = layoutWalk(model, width, 640);
    expect(layout.bends.has("link")).toBe(true);
    expect(inspectWalk(model, layout)).toEqual({ sameColumn: 0, edgeThroughNode: 0, overlappingNodes: 0 });
  }
});
