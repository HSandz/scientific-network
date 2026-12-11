/**
 * Presentation model for Ask: turns the SSE trace (plan → step → subgraph → token → citations →
 * final) into plain-language plan steps, tables, a chart and a graph, all drawn from what each
 * result says about itself (columns, chart, node roles), and numbered footnotes. Nothing here changes the data:
 * values are formatted for reading and every identifier is replaced by its name.
 */
import { displayName, kindFromId, orgName, plural, shortOrg } from "./names";
import type {
  AskCitationsEvent,
  AskContext,
  AskResult,
} from "../types/navigator";
import type {
  GraphEdge,
  GraphNode,
  NodeLabel,
} from "../types/explorer";

export type AskGraphMode = "auto" | "local" | "global";

export type Row = Record<string, unknown>;

export type EvidencePrimary = "chart" | "graph" | "table" | "papers" | "excerpts" | "card";
export type GraphLayout = "layered" | "path" | "radial" | "force";

interface StepChart {
  type?: "bars" | "lines" | "change";
  measure?: string;
  value?: string;
  label?: string;
  format?: string;
  x?: string;
  series?: string;
  points?: string;
  from?: string;
  to?: string;
  from_label?: string;
  to_label?: string;
}

export interface TraceStep {
  step: number;
  tool: string;
  args?: Record<string, any>;
  rows: Row[];
  row_count?: number;
  note?: string;
  paper_ids?: string[];
  source_kind?: string;
  empty?: boolean;
  error?: string;
  purpose?: string;
  /** ok, empty, unsupported, error or skipped (absent on results recorded before D046). */
  status?: string;
  /** ranking, comparison, series, paper_list, neighborhood, path, trend, community, report, entity. */
  result_kind?: string;
  metric?: string | null;
  metric_label?: string | null;
  /** How many entries match in all, however many are listed. */
  total_count?: number | null;
  population_papers?: number | null;
  /** "paper_affiliation" when organization counts come from per-paper affiliation records. */
  basis?: string | null;
  caveats?: string[];
  /** Entries just after a short ranking: shown for comparison, not part of the result. */
  context_rows?: Row[];
  depends_on?: number[];
  title?: string;
  /** How the rows read as a table (absent on results saved before D047). */
  columns?: Array<{ key: string; label: string; format: string; meaning?: string }>;
  /** How the rows read as a chart; empty when there is nothing to plot. */
  chart?: StepChart;
  view?: { primary: EvidencePrimary; chart?: StepChart; graph_layout?: GraphLayout };
  details?: { summary?: string };
}

export interface LinkedEntity {
  text?: string;
  entity_type?: string | null;
  id?: string | null;
  name?: string | null;
  paper_count?: number;
  kind_choices?: Array<{ id: string; label: string; name: string; paper_count?: number }>;
  alternatives?: Array<{ id: string; label: string; name: string; paper_count?: number }>;
}

export interface SubgraphNode {
  id: string;
  label?: string;
  name?: string;
  hop?: number;
  /** result, comparison, anchor, connector or evidence. */
  role?: string;
  rank?: number;
  value?: number;
  /** What the value measures; one graph may hold several measures. */
  metric?: string;
  metric_label?: string;
  /** Place along a path, from its start. */
  position?: number;
  year?: number;
}

export interface SubgraphData {
  nodes: SubgraphNode[];
  /**
   * kind "graph" is a stored relationship, "paper_affiliation" is read from the shown papers and
   * "computed" is a count made by the query.
   */
  edges: Array<{ source: string; target: string; relation?: string; support_count?: number | null; edge_id?: string; kind?: string; evidence_kind?: string; scope?: string; joint_with?: string[]; paper_ids?: string[] }>;
}

export interface NamedEntity {
  name: string;
  label: string | null;
}

/* ---------------------------------------------------------------------------------------- */
/* Names                                                                                     */
/* ---------------------------------------------------------------------------------------- */

const str = (x: unknown): string => (typeof x === "string" ? x : x == null ? "" : String(x));
const num = (x: unknown): number | null => (typeof x === "number" && Number.isFinite(x) ? x : null);

/** Every id → name we can learn from the trace, so no raw id ever reaches the screen. */
export function buildNameIndex(linked: LinkedEntity[], steps: TraceStep[], subgraph?: SubgraphData | null): Map<string, NamedEntity> {
  const idx = new Map<string, NamedEntity>();
  const put = (id: unknown, name: unknown, label?: unknown) => {
    const i = str(id);
    const n = str(name);
    if (!i || !n || idx.has(i)) return;
    const l = str(label) || kindFromId(i);
    idx.set(i, { name: displayName(n, l), label: l });
  };
  for (const l of linked) {
    put(l.id, l.name, l.entity_type);
    for (const a of l.alternatives || []) put(a.id, a.name, a.label);
    for (const a of l.kind_choices || []) put(a.id, a.name, a.label);
  }
  for (const n of subgraph?.nodes || []) put(n.id, n.name, n.label);
  for (const s of steps) {
    for (const r of s.rows || []) {
      put(r.id, r.name, r.label);
      put(r.neighbor_id, r.neighbor_name, r.neighbor_label);
      put(r.entity_id, r.entity_name, "Organization");
      put(r.group_key, r.label, null);
      put(r.community_id, r.title, "Community");
      put(r.source, r.source_name, null);
      put(r.target, r.target_name, null);
    }
  }
  return idx;
}

export function nameOf(idx: Map<string, NamedEntity>, id: unknown, fallback = "this entity"): string {
  const i = str(id);
  return idx.get(i)?.name || fallback;
}

/* ---------------------------------------------------------------------------------------- */
/* Plan steps in plain language                                                              */
/* ---------------------------------------------------------------------------------------- */

const LABEL_PLURAL: Record<string, string> = {
  Organization: "organizations",
  Researcher: "researchers",
  Method: "methods",
  Task: "tasks",
  Dataset: "datasets",
  Topic: "topics",
  Paper: "papers",
};
const NETWORK_WORD: Record<string, string> = {
  N1: "co-authorship network",
  N2: "organization collaboration network",
  N3: "citation network",
  N4: "full knowledge graph",
};

/** A filter value, which may be one value or a list. */
function filterIds(value: unknown): string[] {
  return (Array.isArray(value) ? value : [value]).filter((v): v is string => typeof v === "string" && !!v);
}

const SUBJECT_FILTERS = ["method_id", "task_id", "dataset_id", "topic_id", "subject_id"];

/** Up to three names, or how many there are. */
function namesOf(ids: string[], idx: Map<string, NamedEntity>, many: string): string {
  return ids.length > 3 ? `${ids.length} ${many}` : ids.map((i) => nameOf(idx, i, "an entity")).join(" and ");
}

/** The restrictions of a step in words: " on graph neural networks, at AAAI, in 2024". */
export function scopeText(f: Record<string, any> | undefined, idx: Map<string, NamedEntity>): string {
  if (!f) return "";
  const parts: string[] = [];
  const subjects = SUBJECT_FILTERS.flatMap((k) => filterIds(f[k]));
  if (subjects.length) parts.push(`on ${namesOf(subjects, idx, "subjects")}`);
  if (f.query_text) parts.push(`matching “${str(f.query_text)}”`);
  for (const [key, many] of [["organization_id", "organizations"], ["researcher_id", "researchers"]]) {
    const ids = filterIds(f[key]);
    if (ids.length) parts.push(`from ${namesOf(ids, idx, many)}`);
  }
  const venues = filterIds(f.venue).map((v) => v.replace(/^venue:/, "").toUpperCase());
  if (venues.length === 1) parts.push(`at ${venues[0]}`);
  const lo = f.year_min ?? f.year;
  const hi = f.year_max ?? f.year;
  if (lo != null && lo === hi) parts.push(`in ${lo}`);
  else if (lo != null && hi != null) parts.push(`from ${lo} to ${hi}`);
  else if (lo != null) parts.push(`from ${lo} on`);
  else if (hi != null) parts.push(`up to ${hi}`);
  return parts.length ? ` ${parts.join(", ")}` : "";
}

const METRIC_WORD: Record<string, string> = {
  paper_count: "number of papers",
  citations: "citations inside the corpus",
  share: "share of papers",
  share_growth: "change in share",
  count_growth: "change in papers per year",
  pagerank: "PageRank",
  betweenness: "betweenness centrality",
  eigenvector: "eigenvector centrality",
  degree: "number of network neighbours",
  strength: "weighted degree",
  lift: "specialisation (lift)",
  rca: "revealed comparative advantage",
  ppr_score: "personalized PageRank",
};

export interface PlainStep {
  key: string;
  title: string;
  result?: string;
  state: "pending" | "active" | "done" | "empty" | "error" | "skipped" | "unsupported";
  call?: { tool: string; args?: Row; purpose?: string };
  execution?: TraceStep;
  stepNumber?: number;
}

/** What each tool does, filled in with its arguments. */
export function describeStep(tool: string, args: Record<string, any> = {}, idx: Map<string, NamedEntity>): string {
  const f = (args.filters || {}) as Record<string, any>;
  const entity = (value: unknown, fallback: string) => {
    const ids = filterIds(value);
    return ids.length ? namesOf(ids, idx, "entities") : fallback;
  };
  switch (tool) {
    case "find":
      return `Look up “${str(args.text) || "the name"}” in the graph`;
    case "papers":
      return `Find and count the papers${scopeText(f, idx) || " in the corpus"}`;
    case "aggregate": {
      const by = str(args.by || "year");
      const measure = METRIC_WORD[str(args.metric)] || METRIC_WORD.paper_count;
      const named = filterIds(args.entity_ids);
      const about = named.length ? ` for ${namesOf(named, idx, "entities")}` : "";
      const cutoff = str(args.metric).endsWith("_growth") && args.after_year ? ` before and after ${args.after_year}` : "";
      const group = by === "organization_year" ? "organization and year" : by;
      return `Count the ${measure} by ${group}${cutoff}${about}${scopeText(f, idx)}`;
    }
    case "neighbors": {
      const targets = filterIds(args.target_labels).map((t) => LABEL_PLURAL[t] || t.toLowerCase());
      const center = String(args.node_id || "").startsWith("$step") ? "the entities found above" : entity(args.node_id, "the starting point");
      return `Follow the links of ${center}${targets.length ? ` to ${targets.join(" and ")}` : ""}${scopeText(f, idx)}`;
    }
    case "path":
      return `Find the shortest connection between ${entity(args.source_id, "the first")} and ${entity(args.target_id, "the second")}`;
    case "rank": {
      const measure = METRIC_WORD[str(args.measure)] || str(args.measure) || "influence";
      const where = args.scope ? ` within ${entity(args.scope, str(args.scope).split(":").pop() || "the subject")}` : ` in the ${NETWORK_WORD[str(args.network)] || "network"}`;
      return `Rank by ${measure}${where}`;
    }
    case "trend": {
      const subject = str(args.subject_or_kind);
      const period = Array.isArray(args.period) && args.period.length === 2 ? `, ${args.period[0]} to ${args.period[1]}` : "";
      if (LABEL_PLURAL[subject]) return `Compare how ${args.trend_class ? `${args.trend_class} ` : ""}${LABEL_PLURAL[subject]} changed by year${period}`;
      return `Look up ${entity(subject, "the subject")} by year${period}`;
    }
    case "search_text":
      return `Search abstracts and descriptions for “${str(args.query)}”`;
    case "search_communities":
      return "Read the summaries of the research communities";
    case "community":
      return `Find the community of ${entity(args.node_or_community_id, "this entity")}`;
    case "community_report":
      return "Read the community report";
    default:
      return "Run a graph query";
  }
}

export function describeResult(step: TraceStep): string {
  const n = step.row_count ?? step.rows.length;
  const total = step.total_count ?? null;
  if (step.status === "skipped") return step.note || "The query was skipped";
  if (step.status === "unsupported") return step.note || "The graph tools cannot answer this part";
  if (step.status === "error" || step.error) return "This query failed to run";
  if (step.status === "empty" || step.empty || n === 0) return "No matching records";
  if (step.tool === "find") return plural(n, "match", "matches");
  if (step.result_kind === "path") return `Connected in ${plural(n, "link")}`;
  const noun: [string, string] = step.result_kind === "findings" || step.result_kind === "report" ? ["finding", "findings"] : ["row", "rows"];
  return total != null && total > n ? `${total.toLocaleString("en")} in all; ${n.toLocaleString("en")} listed` : plural(n, noun[0], noun[1]);
}

export function recognisedText(linked: LinkedEntity[]): string {
  const names = linked
    .filter((l) => l.name || l.text)
    .filter((l) => l.id)
    .map((l) => `${displayName(l.name || l.text || "", l.entity_type)} (${(l.entity_type || "name").toLowerCase()})`);
  const parts = names;
  return parts.join(", ");
}

/* ---------------------------------------------------------------------------------------- */
/* Tables                                                                                    */
/* ---------------------------------------------------------------------------------------- */

export type CellFormat = "text" | "int" | "pct" | "pp" | "x" | "score";
export interface TableColumn {
  key: string;
  label: string;
  format: CellFormat;
  numeric?: boolean;
}
export interface StepTable {
  step: number;
  title: string;
  columns: TableColumn[];
  rows: Array<Record<string, unknown>>;
  /** Paper ids behind each row, if any (for footnotes). */
  rowPapers: Array<string[]>;
  /** Entity id behind each row, for links. */
  rowIds: Array<string | null>;
  totalRows: number;
  /** A sentence about what the rows count and what they leave out. */
  note?: string;
}

/** A network score: large values (betweenness) as whole numbers, tiny ones in e-notation. */
export function formatScore(n: number): string {
  const size = Math.abs(n);
  if (size >= 1000) return Math.round(n).toLocaleString("en");
  if (Number.isInteger(n)) return String(n);
  if (size > 0 && size < 0.01) return n.toExponential(1);
  return n.toFixed(3);
}

export function formatCell(v: unknown, f: CellFormat): string {
  const n = num(v);
  if (v == null && f !== "text") return "—";
  switch (f) {
    case "int":
      return n == null ? str(v) : n.toLocaleString("en");
    case "pct":
      return n == null ? str(v) : `${(n * 100).toFixed(1)}%`;
    case "pp":
      return n == null ? str(v) : `${n >= 0 ? "+" : "−"}${Math.abs(n * 100).toFixed(1)} points`;
    case "x":
      return n == null ? str(v) : `${n.toFixed(1)}×`;
    case "score":
      return n == null ? str(v) : formatScore(n);
    default:
      if (Array.isArray(v)) return v.map((value) => formatCell(value, "text")).join(", ");
      if (v && typeof v === "object") {
        return Object.entries(v).map(([key, value]) => `${key}: ${formatCell(value, "text")}`).join(", ");
      }
      return str(v);
  }
}

const RELATION_WORD: Record<string, string> = {
  AUTHORED: "wrote",
  COAUTHORED_WITH: "co-authored with",
  AFFILIATED_WITH: "is affiliated with",
  COLLABORATED_WITH: "collaborated with",
  CITES: "cites",
  PUBLISHED_IN: "published in",
  HAS_TOPIC: "is about",
  USES_METHOD: "uses",
  ADDRESSES_TASK: "addresses",
  USES_DATASET: "uses",
  APPLIED_TO: "is applied to",
  EVALUATED_ON: "is evaluated on",
  COOCCURS_IN_PAPERS: "appears with",
  SUBTOPIC_OF: "is a subtopic of",
  RESEARCHES_TOPIC: "researches",
  CONTRIBUTES_TO_TOPIC: "contributes to",
  PART_OF: "is part of",
  MEMBER_OF: "is a member of",
  RELATED_TO: "is related to",
};

/** The format each column of the result contract names, and how it is drawn here. */
const CONTRACT_FORMAT: Record<string, CellFormat> = {
  text: "text", int: "int", number: "score", share: "pct", share_change: "pp", times: "x",
};
const METRIC_FORMAT: Record<string, CellFormat> = {
  paper_count: "int", citations: "int", in_citations: "int", in_corpus_citations: "int", degree: "int",
  support_count: "int", total_papers: "int", share: "pct", share_delta: "pp", share_change: "pp",
  count_change: "int", lift: "x", rca: "x",
};

const rowId = (r: Row): string => str(r.id || r.group_key || r.entity_id || r.neighbor_id);

/** A row's name for reading, whichever kind of thing it is. */
function rowName(r: Row): string {
  const id = rowId(r);
  const raw = str(r.name || r.entity_name || r.neighbor_name || r.label || r.title || (r.claim ? cleanCommunityRefs(str(r.claim)) : ""));
  const kind = str(r.type) || (id.includes(":") ? kindFromId(id) : "");
  return displayName(raw, kind);
}

const rowPaperIds = (r: Row): string[] =>
  Array.isArray(r.paper_ids) ? (r.paper_ids as string[]) : rowId(r).startsWith("paper:") ? [rowId(r)] : [];

/** Columns for a result saved without any: the name and every number the rows hold. */
function columnsFromRows(rows: Row[]): Array<{ key: string; label: string; format: string }> {
  const numeric = [...new Set(rows.flatMap((r) => Object.keys(r).filter((k) => typeof r[k] === "number")))];
  return [
    { key: "name", label: "Name", format: "text" },
    ...numeric.slice(0, 5).map((k) => ({ key: k, label: capital(k.replace(/_/g, " ")), format: Number.isInteger(rows[0][k]) ? "int" : "number" })),
  ];
}

/** One table per step with rows, as the step's own column definitions describe it. */
export function buildTables(steps: TraceStep[], idx: Map<string, NamedEntity>): StepTable[] {
  return steps.filter((s) => s.rows?.length).map((s) => {
    const rows = [...s.rows, ...(s.context_rows || [])];
    const context = new Set(s.context_rows || []);
    const columns: TableColumn[] = (s.columns?.length ? s.columns : columnsFromRows(rows)).map((c) => {
      const format = CONTRACT_FORMAT[c.format] || "text";
      return { key: c.key, label: c.label, format, numeric: format !== "text" || undefined };
    });
    const cell = (r: Row, key: string): unknown => {
      if (key === "name") return rowName(r);
      if (key === "claim") return cleanCommunityRefs(str(r.claim));
      if (key === "relation") return RELATION_WORD[str(r.relation)] || str(r.relation).toLowerCase().replace(/_/g, " ");
      return r[key];
    };
    const notes = [
      context.size ? "Faded rows come next in the ranking and are not part of the answer." : "",
      s.basis === "paper_affiliation" ? "A paper counts for an organization only when an author listed it on that paper." : "",
    ];
    return {
      step: s.step,
      title: s.title || describeStep(s.tool, s.args, idx),
      columns,
      rows: rows.map((r) => ({ ...Object.fromEntries(columns.map((c) => [c.key, cell(r, c.key)])), name: rowName(r), _context: context.has(r) || undefined })),
      rowPapers: rows.map(rowPaperIds),
      rowIds: rows.map((r) => (rowId(r).includes(":") ? rowId(r) : null)),
      totalRows: s.total_count ?? s.row_count ?? s.rows.length,
      note: notes.filter(Boolean).join(" ") || undefined,
    };
  });
}

/** "Community N1:87 focuses on …" → "A co-authorship community focuses on …" (no raw ids). */
export function cleanCommunityRefs(text: string): string {
  const word = (net: string) =>
    ({ N1: "a co-authorship community", N2: "an organization collaboration community", research: "a research community", L0: "a research community", L1: "a research community" } as Record<string, string>)[net] ||
    "a research community";
  const head = text.match(/^\*\*(?:Research )?[Cc]ommunity (?:research:)?(N1|N2|L0|L1):\d+(?::\d+)?\*\*:?\s*(?:[Ff]ocuses|[Ff]ocused) on (.*)$/);
  if (head) {
    const w = word(head[1]);
    return `${w.charAt(0).toUpperCase()}${w.slice(1)} focused on ${head[2]}`;
  }
  return text
    .replace(/^(?:Research )?[Cc]ommunity (?:research:)?(?:N1|N2|L0|L1):\d+(?::\d+)?:\s*/, "")
    .replace(/\b(?:[Tt]he |[Aa] )?(?:[Rr]esearch )?[Cc]ommunity (research:)?(N1|N2|L0|L1):\d+(?::\d+)?/g, (_m, _p, net) => word(net))
    .replace(/\b(?:research:)?(?:L0|L1|N1|N2):\d+(?::\d+)?\b/g, "")
    .replace(/^a /, "A ")
    .replace(/^an /, "An ")
    .replace(/\(\s*\)/g, "")
    .replace(/\s{2,}/g, " ");
}

/* ---------------------------------------------------------------------------------------- */
/* Chart choice                                                                              */
/* ---------------------------------------------------------------------------------------- */

type ChartBar = { name: string; value: number; note?: string; muted?: boolean; id?: string; scaleMax?: number; formattedValue?: string };
type ChartPanel = { title?: string; dotKind?: string; unit: CellFormat; items: ChartBar[] };

export type ChartSpec = (
  | { kind: "lines"; caption: string; years: string[]; series: Array<{ name: string; values: number[]; weight: number }>; unit: "pct" | "count" }
  | { kind: "bars"; caption: string; panels: ChartPanel[] }
  | { kind: "dumbbell"; caption: string; before: string; after: string; items: Array<{ name: string; from: number; to: number }> }
  | { kind: "none"; reason: string }
) & { sourceSteps?: number[] };

const MAX_BARS = 15;
const MAX_PANELS = 3;
const MAX_SERIES = 8;

const NO_ROWS = "There is no table of numbers behind this answer, so there is nothing to chart.";
const NO_CHART = "This result has no numbers to compare. The Table tab shows every row.";

/**
 * Plot the measures the selected steps declare. Older recordings use their last chart.
 */
export function chooseChart(steps: TraceStep[], declared?: number[], names?: Map<string, NamedEntity>): ChartSpec {
  if (!steps.some((s) => s.rows?.length)) return { kind: "none", reason: NO_ROWS };
  const finals = answerSteps(steps, declared)
    .map((step) => ({ ...step, chart: step.view?.chart ?? step.chart }))
    .filter((step) => step.chart?.type);
  const last = declared ? finals[0] : finals[finals.length - 1];
  if (!last) return { kind: "none", reason: NO_CHART };
  const chart = last.chart!;
  const source = declared ? { sourceSteps: [last.step] } : {};
  const heading = last.title || chart.label || "Result";

  if (chart.type === "lines") {
    const percent = chart.format === "share";
    const scale = percent ? 100 : 1;
    if (chart.points) {
      const rows = last.rows.filter((r) => r[chart.points!]).slice(0, MAX_SERIES);
      const years = [...new Set(rows.flatMap((r) => Object.keys(r[chart.points!] as Record<string, number>)))].sort();
      if (years.length < 2) return { kind: "none", reason: NO_CHART };
      return {
        kind: "lines",
        ...source,
        caption: `${chart.label}: ${heading}.`,
        years,
        series: rows.map((r) => ({ name: rowName(r), values: years.map((y) => (num((r[chart.points!] as Record<string, unknown>)[y]) || 0) * scale), weight: num(r.share_change) || 0 })),
        unit: percent ? "pct" : "count",
      };
    }
    const x = chart.x || "year";
    const rowYears = (s: TraceStep) => [...new Set(s.rows.map((r) => str(r[x])))].sort();
    const completeCountPeriod = (s: TraceStep) => {
      const filters = s.args?.filters;
      if (s.tool !== "aggregate" || s.args?.by !== "year" || s.metric !== "paper_count" ||
          s.rows.length !== s.total_count || x !== "year" || chart.value !== "paper_count") return [];
      const first = num(filters?.year_min);
      const end = num(filters?.year_max);
      if (first == null || end == null || !Number.isInteger(first) || !Number.isInteger(end) ||
          end < first || end - first > 30) return [];
      return Array.from({ length: end - first + 1 }, (_, i) => str(first + i));
    };
    const period = declared ? completeCountPeriod(last) : [];
    const years = period.length ? period : rowYears(last);
    const comparable = declared ? finals.filter((step) => {
      const other = step.chart;
      const axis = period.length ? completeCountPeriod(step) : rowYears(step);
      return other?.type === "lines" && !other.points && (other.x || "year") === x &&
        other.value === chart.value && other.format === chart.format &&
        axis.join("|") === years.join("|");
    }) : [last];
    const groups: Array<{ name: string; rows: Row[]; step: number }> = [];
    for (const step of comparable) {
      const group = new Map<string, Row[]>();
      const entityIds = step.args?.entity_ids;
      const entityName = Array.isArray(entityIds) && entityIds.length === 1 ? names?.get(entityIds[0])?.name : undefined;
      for (const row of step.rows) {
        const series = step.chart?.series;
        const key = series ? str(row[series]) || rowName(row) :
          comparable.length > 1 ? entityName || step.title || chart.label || "Value" : chart.label || "Value";
        group.set(key, [...(group.get(key) || []), row]);
      }
      groups.push(...[...group].map(([name, rows]) => ({ name, rows, step: step.step })));
    }
    const shown = groups.slice(0, MAX_SERIES);
    return {
      kind: "lines",
      ...(declared ? { sourceSteps: [...new Set(shown.map((g) => g.step))] } : {}),
      caption: comparable.length > 1 ? `${chart.label || "Value"} by ${x} for each result.` : `${heading}.`,
      years,
      series: shown.map(({ name, rows }) => ({ name, values: years.map((y) => (num(rows.find((r) => str(r[x]) === y)?.[chart.value!]) || 0) * scale), weight: 1 })),
      unit: percent ? "pct" : "count",
    };
  }

  if (chart.type === "change") {
    const items = last.rows
      .filter((r) => num(r[chart.from!]) != null && num(r[chart.to!]) != null)
      .slice(0, MAX_BARS)
      .map((r) => ({ name: rowName(r), from: num(r[chart.from!])!, to: num(r[chart.to!])! }));
    return items.length
      ? { kind: "dumbbell", ...source, caption: `${chart.label}: ${heading}.`, before: chart.from_label || "Before", after: chart.to_label || "After", items }
      : { kind: "none", reason: NO_CHART };
  }

  if (declared) {
    const comparable = finals.filter((step) => step.chart?.type === "bars" && step.chart.value)
      .slice(0, MAX_PANELS);
    if (new Set(comparable.map((step) => step.chart!.value)).size > 1) {
      const grouped = new Map<string, ChartPanel>();
      for (const step of comparable) {
        const items = barItems(step);
        const max = Math.max(1e-6, ...items.map((item) => item.value));
        const unit = CONTRACT_FORMAT[step.chart!.format || ""] || "score";
        for (const item of items) {
          const key = item.id || item.name;
          let panel = grouped.get(key);
          if (!panel) {
            panel = { title: item.name, unit, items: [] };
            grouped.set(key, panel);
          }
          panel.items.push({
            ...item, name: step.chart!.label || step.metric_label || step.chart!.value!,
            formattedValue: formatCell(item.value, unit), scaleMax: max,
          });
        }
      }
      if (grouped.size) {
        return {
          kind: "bars", caption: `${heading}. Each measure has its own scale.`,
          panels: [...grouped.values()].slice(0, MAX_BARS), sourceSteps: comparable.map((step) => step.step),
        };
      }
    }
  }
  // Bars for matching measures can share the same presentation.
  const panels = finals
    .filter((s) => s.chart!.type === "bars" && s.chart!.value === chart.value)
    .slice(-MAX_PANELS)
    .map((s) => ({ step: s, unit: CONTRACT_FORMAT[s.chart!.format || ""] || ("score" as CellFormat), items: barItems(s) }))
    .filter((p) => p.items.length);
  const bars = panels.reduce((n, p) => n + p.items.length, 0);
  // One bar compares nothing; the value is in the answer.
  if (bars < 2 && !(declared && bars === 1))
    return { kind: "none", reason: panels.length ? `There is a single value here, stated in the answer: ${panels[0].items[0].name}, ${formatCell(panels[0].items[0].value, panels[0].unit)}.` : NO_CHART };
  const total = last.total_count ?? null;
  const part = total != null && total > last.rows.length ? ` The first ${Math.min(last.rows.length, MAX_BARS)} of ${total.toLocaleString("en")}.` : "";
  const more = (last.context_rows || []).length ? " Outlined bars are the entries that come next, shown for comparison." : "";
  return {
    kind: "bars",
    ...(declared ? { sourceSteps: panels.map((p) => p.step.step) } : {}),
    caption: `${chart.label}: ${heading}.${part}${more}`,
    panels: panels.map((p) => ({
      title: panels.length > 1 ? p.step.title : undefined,
      dotKind: str(p.step.rows[0]?.type) || undefined,
      unit: p.unit,
      items: p.items,
    })),
  };
}

function barItems(step: TraceStep) {
  const value = step.chart!.value!;
  const context = new Set(step.context_rows || []);
  return [...step.rows.slice(0, MAX_BARS), ...context]
    .filter((r) => num(r[value]) != null)
    .map((r) => {
      const notes = [
        context.has(r) ? "next in the ranking, not part of the answer" : "",
        value === "share" && num(r.denominator) != null ? `${str(r.paper_count)} of ${str(r.denominator)} papers` : "",
        num(r.subject_papers) != null && num(r.total_papers) != null ? `${str(r.subject_papers)} of ${str(r.total_papers)} papers on the subject` : "",
        rowId(r).startsWith("paper:") ? `${str(r.venue).toUpperCase()} ${str(r.year)}`.trim() : "",
        str(r.center_name) ? `linked to ${str(r.center_name)}` : "",
      ];
      return { id: rowId(r) || undefined, name: rowName(r), value: num(r[value])!, muted: context.has(r) || undefined, note: notes.filter(Boolean).join(", ") || undefined };
    });
}

function capital(s: string) {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

/* ---------------------------------------------------------------------------------------- */
/* Graph layout                                                                              */
/* ---------------------------------------------------------------------------------------- */

export interface GNode {
  id: string;
  name: string;
  short: string;
  label: string;
  x: number;
  y: number;
  r: number;
  /** Plan step that brings this node in (0 = the starting point). */
  reveal: number;
  highlight?: boolean;
  value?: string;
  strong?: boolean;
  /** Layer in the walk, left to right. The canvas lays nodes out by this, not by x and y. */
  column: number;
  /** The latest plan step that said something about this node; earlier ones are dimmed while it runs. */
  touched: number;
  /** What the value or the ring says, for the tooltip and the accessible name. */
  meaning?: string;
  /** Shown for comparison only: not part of the result. */
  context?: boolean;
}
export interface GEdge {
  id: string;
  source: GNode;
  target: GNode;
  weight: number;
  reveal: number;
  accent?: boolean;
  title: string;
  /** The relation the executor reported; null where the step gives no link between the two. */
  relation: string | null;
  /** Stored id and direction, when this is a link of the graph. */
  graphEdge?: { id: string | null; from: string; to: string; evidenceKind: string | null };
}
export interface GraphModel {
  mode: "path" | "candidates" | "evidence";
  layout?: GraphLayout;
  width: number;
  height: number;
  nodes: GNode[];
  edges: GEdge[];
  caption: string;
  legend: Array<{ kind: string; label: string; ring?: boolean }>;
  steps: number;
  /** Set while the answer is being worked out and only part of what was found is drawn. */
  capped?: { found: number; shown: number };
}

/** Whether a link is stored in the graph, derived by the query, or only part of Ask's walk. */
export type WalkEdgeKind = "graph" | "cooccur" | "computed" | "walk";
export function edgeKind(relation: string | null): WalkEdgeKind {
  if (relation == null) return "walk";
  return relation === "COOCCURS_IN_PAPERS" ? "cooccur" : relation === "SHARED_PAPERS" ? "computed" : "graph";
}

export function relationPhrase(relation: string | null): string {
  const k = edgeKind(relation);
  if (k === "walk") return "Ask walk";
  if (k === "cooccur") return "Appear in the same papers";
  if (k === "computed") return "Matching papers, counted by this query";
  const word = RELATION_WORD[relation!] || relation!.toLowerCase().replace(/_/g, " ");
  return word.charAt(0).toUpperCase() + word.slice(1);
}

type EdgeFacts = Pick<GEdge, "relation" | "graphEdge">;
type ServerEdge = SubgraphData["edges"][number];

/** Facts about one link, as the server sent them. Nothing is invented. */
function edgeFacts(e: ServerEdge): EdgeFacts {
  const relation = e.relation || null;
  // A link read from the shown papers has no stored edge to open in Explore.
  if (edgeKind(relation) !== "graph" || e.kind === "paper_affiliation") return { relation };
  return { relation, graphEdge: { id: e.edge_id || null, from: e.source, to: e.target, evidenceKind: e.evidence_kind || null } };
}

function edgeTitle(e: ServerEdge, from: string, to: string, name: (id: string) => string): string {
  const count = e.support_count;
  const papers = (n: number) => `${n} ${n === 1 ? "paper" : "papers"}`;
  if (e.kind === "computed") {
    const together = e.joint_with?.length ? `, which also match ${e.joint_with.map(name).join(" and ")}` : "";
    return `${from} and ${to}: ${count != null ? papers(count) : "papers"} counted by this query${together} (not a stored relationship)`;
  }
  if (e.kind === "paper_affiliation") return `${from} listed ${to} on ${count != null ? papers(count) : "papers"} shown here`;
  const base = `${from} ${RELATION_WORD[e.relation || ""] || "is linked to"} ${to}`;
  if (e.scope === "whole_corpus") return `${base} (stored link over the whole corpus, not only what this question asked about)`;
  return count != null && e.relation !== "AUTHORED" ? `${base} (${count} supporting ${count === 1 ? "paper" : "papers"})` : base;
}

/** The usual short form of a name. The canvas cuts it to the room there is, with the rest on focus. */
function short(name: string, label: string): string {
  return label === "Organization" ? shortOrg(name) : name;
}

/** Follow the server selection, preserving the original inference for historical payloads.
 * Those payloads were written from the dependency leaves and lack authoritative selection.
 */
export function answerSteps(steps: TraceStep[], declared?: number[]): TraceStep[] {
  if (declared) {
    const byStep = new Map(steps.filter((s) => (s.status ?? "ok") === "ok" && !s.empty && s.rows?.length && s.tool !== "find").map((s) => [s.step, s]));
    return [...new Set(declared)].flatMap((n) => {
      const step = byStep.get(n);
      return step ? [step] : [];
    });
  }
  const worked = steps.filter((s) => s.rows?.length && !s.empty && (s.status ?? "ok") === "ok");
  const searched = worked.filter((s) => s.tool !== "find");
  const pool = searched.length ? searched : worked;
  const used = new Set(pool.flatMap((s) => s.depends_on || []));
  const finals = pool.filter((s) => !used.has(s.step));
  return finals.length ? finals : pool;
}

const MAX_NODES = 32;
const MAX_EDGES = 90;
/** Which nodes are kept first when a graph is too large to draw. */
const ROLE_ORDER: Record<string, number> = { anchor: 0, result: 1, comparison: 2, connector: 3, evidence: 4 };
const ESSENTIAL = new Set(["anchor", "result"]);

/**
 * A subgraph small enough to draw that still explains itself: what the question is about and
 * the answer are kept, with whatever joins them; examples go first; no example is left
 * without a link.
 */
export function trimGraph<N extends { id: string; role: string; rank?: number; value?: number }>(
  nodes: N[],
  edges: ServerEdge[],
  maxNodes = MAX_NODES,
  maxEdges = MAX_EDGES,
): { nodes: N[]; edges: ServerEdge[] } {
  const ids = new Set(nodes.map((n) => n.id));
  const valid = edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  const next = new Map<string, string[]>();
  for (const e of valid) {
    next.set(e.source, [...(next.get(e.source) || []), e.target]);
    next.set(e.target, [...(next.get(e.target) || []), e.source]);
  }
  const ordered = [...nodes].sort((a, b) => ROLE_ORDER[a.role] - ROLE_ORDER[b.role] || (a.rank ?? 1e9) - (b.rank ?? 1e9) || (b.value ?? 0) - (a.value ?? 0));
  const essential = ordered.filter((n) => ESSENTIAL.has(n.role)).slice(0, maxNodes);
  const keep = new Set(essential.map((n) => n.id));
  // What is needed to get from the first of them to each of the others.
  if (essential.length > 1) {
    const root = essential[0].id;
    const parent = new Map<string, string>([[root, root]]);
    const queue = [root];
    while (queue.length) {
      const at = queue.shift()!;
      for (const other of next.get(at) || [])
        if (!parent.has(other)) {
          parent.set(other, at);
          queue.push(other);
        }
    }
    for (const target of essential.slice(1)) {
      const between: string[] = [];
      for (let at = parent.get(target.id); at && at !== root; at = parent.get(at)) if (!keep.has(at)) between.push(at);
      if (keep.size + between.length <= maxNodes) between.forEach((id) => keep.add(id));
    }
  }
  // Then the rest, each where it hangs from something already kept. A part of the graph with no
  // anchor or answer in it is started from its most important linked node.
  while (keep.size < maxNodes) {
    const n =
      ordered.find((x) => !keep.has(x.id) && (next.get(x.id) || []).some((id) => keep.has(id))) ??
      ordered.find((x) => !keep.has(x.id) && next.has(x.id));
    if (!n) break;
    keep.add(n.id);
  }
  const inside = valid.filter((e) => keep.has(e.source) && keep.has(e.target));
  // Links that connect something new come first, so dropping links never splits what was joined.
  const group = new Map<string, string>();
  const find = (id: string): string => {
    const up = group.get(id);
    if (!up || up === id) return id;
    const top = find(up);
    group.set(id, top);
    return top;
  };
  const spanning: ServerEdge[] = [];
  const rest: ServerEdge[] = [];
  for (const e of inside) {
    const a = find(e.source);
    const b = find(e.target);
    if (a === b) rest.push(e);
    else {
      group.set(a, b);
      spanning.push(e);
    }
  }
  const drawn = [...spanning, ...rest].slice(0, Math.max(maxEdges, spanning.length));
  const linked = new Set(drawn.flatMap((e) => [e.source, e.target]));
  return { nodes: ordered.filter((n) => keep.has(n.id) && (ESSENTIAL.has(n.role) || linked.has(n.id))), edges: drawn };
}

/** Positions for views that take them as given (Explore); the Ask canvas lays columns out itself. */
function placeInColumns(nodes: GNode[], width: number, height: number): void {
  const used = [...new Set(nodes.map((n) => n.column))].sort((a, b) => a - b);
  used.forEach((column, i) => {
    const inColumn = nodes.filter((n) => n.column === column);
    inColumn.forEach((n, row) => {
      n.x = used.length === 1 ? width / 2 : 100 + (i * (width - 200)) / (used.length - 1);
      // Neighbouring columns are staggered so their names do not share a line.
      n.y = ((row + 1 + (i % 2) * 0.4) * height) / (inColumn.length + 1.4);
    });
  });
}

/**
 * The one evidence graph: every node placed by the role the server gave it, or along the
 * chain when the server numbered the nodes of a path. Nodes and links are only those sent.
 */
export function buildGraph(
  steps: TraceStep[],
  linked: LinkedEntity[],
  subgraph: SubgraphData | null | undefined,
  idx: Map<string, NamedEntity>,
  running = false,
  declared?: number[],
): GraphModel | null {
  if (!subgraph?.nodes?.length || !subgraph.edges?.length) return null;
  const finals = answerSteps(steps, declared);
  const asked = new Set(linked.map((l) => l.id).filter(Boolean));
  const withRoles = subgraph.nodes.map((n) => ({
    ...n,
    role: n.role && n.role in ROLE_ORDER ? n.role : asked.has(n.id) ? "anchor" : n.id.startsWith("paper:") ? "evidence" : "connector",
  }));
  const path = (declared || finals.length === 1) && finals[0]?.result_kind === "path" && withRoles.every((n) => n.position != null);
  const trimmed = path ? { nodes: [...withRoles].sort((a, b) => a.position! - b.position!), edges: subgraph.edges } : trimGraph(withRoles, subgraph.edges);
  const kept = trimmed.nodes;
  if (kept.length < 2) return null;

  const ranked = (n: (typeof kept)[number]) => (n.role === "result" || n.role === "comparison") && n.label !== "Paper" && num(n.value) != null;
  const largest = new Map<string, number>();
  for (const n of kept.filter(ranked)) largest.set(str(n.metric), Math.max(largest.get(str(n.metric)) || 1e-9, Math.abs(n.value!)));
  const results = kept.filter((n) => n.role === "result");
  const papersAnswer = results.length > 0 && results.every((n) => n.label === "Paper");
  const column = (role: string) =>
    path ? 0 : (papersAnswer ? { anchor: 0, connector: 1, result: 2, comparison: 2, evidence: 2 } : { anchor: 0, result: 1, comparison: 1, connector: 2, evidence: 3 } as Record<string, number>)[role as "anchor"];
  const comparing = kept.some((n) => n.role === "comparison");

  const nodes: GNode[] = kept.map((n) => {
    const label = n.label || kindFromId(n.id) || "Entity";
    const name = displayName(n.name || nameOf(idx, n.id, "Unnamed"), label);
    const isRanked = ranked(n);
    // Each node says what its own number measures: one graph may hold several measures.
    const measure = str(n.metric_label) || METRIC_WORD[str(n.metric)] || "";
    const value = isRanked ? formatCell(n.value, METRIC_FORMAT[str(n.metric)] || "score") : undefined;
    const end = path && (n.position === 0 || n.position === kept.length - 1);
    const meaning = isRanked
      ? `${n.rank != null ? `rank ${n.rank}, ` : ""}${measure.toLowerCase()} ${value}${n.role === "comparison" ? " (next in the ranking, not part of the answer)" : ""}`
      : n.role === "evidence"
        ? "a paper behind the result"
        : n.role === "connector" && !path
          ? "links the answer to what stands behind it"
          : undefined;
    return {
      id: n.id,
      name,
      short: short(name, label),
      label,
      x: 0,
      y: 0,
      r: path ? (end ? 12 : 8) : n.role === "anchor" ? 12 : isRanked ? 5 + 7 * Math.sqrt(Math.abs(n.value!) / largest.get(str(n.metric))!) : n.role === "result" ? 5.5 : 4.5,
      reveal: 1,
      touched: 1,
      column: declared && path ? n.position! : column(n.role),
      strong: path ? end : n.role === "anchor" || (n.role === "result" && results.length === 1),
      highlight: comparing && n.role === "result" ? true : undefined,
      context: n.role === "comparison" || undefined,
      value,
      meaning,
    };
  });
  placeInColumns(nodes, 600, Math.max(360, nodes.length * 20));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const edges: GEdge[] = trimmed.edges
    .filter((e) => byId.has(e.source) && byId.has(e.target))
    .map((e, i) => ({
      id: e.edge_id || `v${i}`,
      source: byId.get(e.source)!,
      target: byId.get(e.target)!,
      weight: e.support_count || 1,
      reveal: 1,
      accent: e.kind === "computed",
      // The tooltip and the stored link keep the direction the graph stores.
      title: edgeTitle(e, byId.get(e.source)!.name, byId.get(e.target)!.name, (id) => byId.get(id)?.name || nameOf(idx, id, "another restriction")),
      ...edgeFacts(e),
    }));

  const layout = declared
    ? path ? "path" : finals[0]?.view?.graph_layout === "radial" && nodes.some((n) => n.strong)
      ? "radial" : edges.some((e) => e.source.column === e.target.column) ? "force" : "layered"
    : undefined;
  const parts: string[] = [];
  if (path) parts.push(`The shortest connection found, from ${nodes[0].name} to ${nodes[nodes.length - 1].name}, link by link.`);
  else {
    const measures = [...new Set(kept.filter(ranked).map((n) => (str(n.metric_label) || METRIC_WORD[str(n.metric)] || "").toLowerCase()).filter(Boolean))];
    if (measures.length === 1) parts.push(`Larger dots mean a higher value of: ${measures[0]}.`);
    else if (measures.length > 1) parts.push(`Values measure different things (${measures.join("; ")}); each entry says which, and dot sizes compare only like with like.`);
    else parts.push("The part of the graph behind the answer.");
    if (comparing) parts.push("Ringed entries are the answer; the others come next in the ranking.");
    if (kept.some((n) => n.role === "evidence")) parts.push("Papers shown are examples, not everything counted.");
  }
  if (edges.some((e) => edgeKind(e.relation) === "computed")) parts.push("Dashed coloured links are counts made by this query.");
  const hidden = subgraph.nodes.length - nodes.length;
  if (hidden > 0) parts.push(`${hidden} further ${hidden === 1 ? "entry is" : "entries are"} not drawn.`);
  const kinds = [...new Set(nodes.map((n) => n.label))].map((k) => ({ kind: k, label: k }));
  return {
    mode: path ? "path" : "evidence",
    layout,
    width: 600,
    height: Math.max(360, nodes.length * 20),
    nodes,
    edges,
    steps: 1,
    capped: running && hidden > 0 ? { found: subgraph.nodes.length, shown: nodes.length } : undefined,
    caption: parts.join(" "),
    legend: comparing ? [...kinds, { kind: "ring", label: "Ringed: in the answer", ring: true }] : kinds,
  };
}

/** The researchers who share an ambiguous name, drawn so they can be looked at before choosing. */
export function buildCandidateGraph(ambiguous: NonNullable<AskResult["ambiguous"]>): GraphModel | null {
  const nodes: GNode[] = ambiguous.flatMap((a, slot) =>
    a.candidates.map((c: any) => {
      const where = Array.isArray(c.affiliations) && c.affiliations.length ? orgName(String(c.affiliations[0])) : "";
      const papers = typeof c.paper_count === "number" ? plural(c.paper_count, "paper") : "";
      return { id: String(c.id), name: String(c.name), short: [c.name, where].filter(Boolean).join(", "), value: papers, label: "Researcher", x: 0, y: 0, r: 7, reveal: 0, touched: 0, column: slot };
    }),
  );
  if (!nodes.length) return null;
  return {
    mode: "candidates",
    width: 600,
    height: 400,
    nodes,
    edges: [],
    steps: 0,
    caption: "Researchers who share this name. Choose one in the conversation.",
    legend: [{ kind: "Researcher", label: "Researcher" }],
  };
}

/** The walk nodes each footnote is about: named by a row, listed by a step, or behind a paper. */
export function footnoteTargets(footnotes: Footnote[], tables: StepTable[], graph: GraphModel | null): Record<number, string[]> {
  const out: Record<number, string[]> = {};
  if (!graph) return out;
  const drawn = new Set(graph.nodes.map((n) => n.id));
  for (const f of footnotes) {
    const hit = new Set<string>();
    if (f.kind === "row") {
      const label = f.label.toLowerCase();
      for (const n of graph.nodes) if (n.name.toLowerCase() === label || n.short.toLowerCase() === label) hit.add(n.id);
      for (const t of tables) t.rows.forEach((r, i) => str(r.name).toLowerCase() === label && t.rowIds[i] && hit.add(t.rowIds[i]!));
    } else if (f.kind === "step") {
      const rows = tables.find((t) => t.step === f.step)?.rowIds || [];
      rows.forEach((id) => id && hit.add(id));
    } else {
      for (const pid of f.papers) {
        hit.add(pid);
        for (const t of tables) t.rows.forEach((_, i) => t.rowPapers[i]?.includes(pid) && t.rowIds[i] && hit.add(t.rowIds[i]!));
      }
    }
    out[f.n] = [...hit].filter((id) => drawn.has(id));
  }
  return out;
}

/**
 * The answer blocks that cite a node: those whose footnote names it (or that write its name).
 * A footnote for a whole step counts only when nothing more specific does.
 */
export function citingBlocks(nodeId: string, name: string, blocks: Block[], footnotes: Footnote[], targets: Record<number, string[]>): number[] {
  const textOf = (b: Block) => b.segs.map((x) => (typeof x === "string" ? x : "strong" in x ? x.strong : "")).join("").toLowerCase();
  const cites = (b: Block, stepWide: boolean) =>
    b.segs.some((x) => typeof x === "object" && "fn" in x && (targets[x.fn] || []).includes(nodeId) && (footnotes[x.fn - 1]?.kind === "step") === stepWide);
  const needle = name.toLowerCase();
  const direct = blocks.flatMap((b, i) => (cites(b, false) || (needle.length > 3 && textOf(b).includes(needle)) ? [i] : []));
  return direct.length ? direct : blocks.flatMap((b, i) => (cites(b, true) ? [i] : []));
}

/* ---------------------------------------------------------------------------------------- */
/* Footnotes                                                                                 */
/* ---------------------------------------------------------------------------------------- */

export interface Footnote {
  n: number;
  kind: "step" | "row" | "paper";
  label: string;
  step?: number;
  papers: string[];
}
export type Seg = string | { fn: number } | { strong: string };
export interface Block {
  type: "p" | "li";
  segs: Seg[];
}

const REF_RE = /(\s?\[steps?\s+[0-9,\sand&–-]+\]|\s?\[paper:[^\]]+\])/g;

/**
 * Split the answer into paragraphs and list items, and turn `[step N]` and `[paper:…]`
 * references into numbered footnotes. List items whose name matches a result row get a
 * footnote with that row's papers.
 */
export function footnoteAnswer(
  answer: string,
  plainSteps: Array<{ stepNumber?: number; title: string }>,
  tables: StepTable[],
  resultPapers: Array<{ step: number; paper_ids: string[] }>,
): { blocks: Block[]; footnotes: Footnote[] } {
  const footnotes: Footnote[] = [];
  const stepFn = new Map<number, number>();
  const paperFn = new Map<string, number>();
  const rowFn = new Map<string, number>();
  const rowPapers = new Map<string, string[]>();
  for (const t of tables)
    t.rows.forEach((r, i) => {
      const nm = str(r.name).toLowerCase();
      if (nm && t.rowPapers[i]?.length && !rowPapers.has(nm)) rowPapers.set(nm, t.rowPapers[i]);
    });

  const addStep = (n: number) => {
    if (stepFn.has(n)) return stepFn.get(n)!;
    const ps = plainSteps.find((p) => p.stepNumber === n);
    const fn = footnotes.length + 1;
    footnotes.push({ n: fn, kind: "step", step: n, label: `Step ${n}: ${ps ? ps.title.charAt(0).toLowerCase() + ps.title.slice(1) : "a step of the plan"}`, papers: resultPapers.find((r) => r.step === n)?.paper_ids?.slice(0, 3) || [] });
    stepFn.set(n, fn);
    return fn;
  };
  const addPaper = (pid: string) => {
    if (paperFn.has(pid)) return paperFn.get(pid)!;
    const fn = footnotes.length + 1;
    footnotes.push({ n: fn, kind: "paper", label: "Paper", papers: [pid] });
    paperFn.set(pid, fn);
    return fn;
  };
  const addRow = (name: string) => {
    const key = name.toLowerCase();
    if (rowFn.has(key)) return rowFn.get(key)!;
    const fn = footnotes.length + 1;
    footnotes.push({ n: fn, kind: "row", label: name, papers: rowPapers.get(key)!.slice(0, 3) });
    rowFn.set(key, fn);
    return fn;
  };

  const blocks: Block[] = [];
  const lines = answer.replace(/\r/g, "").split("\n");
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) continue;
    const li = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/);
    let text = (li ? li[1] : line).replace(/^Name:\s*/, "");
    text = cleanCommunityRefs(text);
    const segs: Seg[] = [];
    const parts = text.split(REF_RE);
    for (const part of parts) {
      if (!part) continue;
      const stepM = part.match(/\[steps?\s+([0-9,\sand&–-]+)\]/);
      const paperM = part.match(/\[(paper:[^\]]+)\]/);
      if (stepM) {
        for (const nStr of stepM[1].match(/\d+/g) || []) segs.push({ fn: addStep(Number(nStr)) });
      } else if (paperM) {
        for (const pid of paperM[1].split(/\s*[,;]\s*/)) if (pid.startsWith("paper:")) segs.push({ fn: addPaper(pid) });
      } else {
        // **bold** → strong; keep the rest as text
        part.split(/(\*\*[^*]+\*\*)/g).forEach((p) => {
          if (!p) return;
          if (p.startsWith("**") && p.endsWith("**")) segs.push({ strong: p.slice(2, -2) });
          else segs.push(p);
        });
      }
    }
    if (li) {
      const head = text.split(":")[0].replace(/\*\*/g, "").trim();
      if (head && rowPapers.has(head.toLowerCase()) && !segs.some((s) => typeof s === "object" && "fn" in s)) segs.push({ fn: addRow(head) });
    }
    blocks.push({ type: li ? "li" : "p", segs });
  }
  return { blocks, footnotes };
}

/* ---------------------------------------------------------------------------------------- */
/* Follow-up questions                                                                       */
/* ---------------------------------------------------------------------------------------- */

/**
 * Next questions drawn from what this answer returned. Short ones ("Only count AAAI papers")
 * rely on the conversation; the others name their entities and stand alone.
 */
function resultFollowUps(context: AskContext): string[] {
  const out: string[] = [];
  const first = context.entities[0];
  const second = context.entities[1];
  const subject = context.subjects.find((x) => ["Method", "Task", "Dataset", "Topic"].includes(x.type));
  const ranked = first?.rank != null;
  if (first?.type === "Organization") {
    out.push(`Which papers did ${first.name} publish${subject ? ` on ${subject.name}` : ""}?`);
    if (second && ranked) out.push(`Compare ${first.name} and ${second.name} by number of papers`);
    out.push(`Which organizations does ${first.name} collaborate with most?`);
  } else if (first?.type === "Researcher") {
    out.push(`Which papers did ${first.name} write?`);
    out.push(`Who has ${first.name} co-authored with most?`);
    if (second) out.push(`How are ${first.name} and ${second.name} connected?`);
  } else if (first && ["Method", "Task", "Dataset", "Topic"].includes(first.type)) {
    out.push(`Which organizations publish the most papers on ${first.name}?`);
    if (first.type === "Method") out.push(`Which datasets appear in the same papers as ${first.name}?`);
    if (first.type === "Task") out.push(`Which methods appear in the same papers as ${first.name}?`);
  } else if (subject) {
    out.push(`Which organizations publish the most papers on ${subject.name}?`);
  }
  const filters = context.filters || {};
  if (first && first.type !== "Paper" && !filters.venue) out.splice(2, 0, "Only count AAAI papers");
  else if (first?.type === "Paper" && filters.year_min == null) out.push("What about 2025?");
  return out;
}

export function followUps(question: string, linked: LinkedEntity[], steps: TraceStep[], context?: AskContext | null): string[] {
  const q = question.toLowerCase();
  const out: string[] = [];
  const add = (s: string) => {
    if (!out.includes(s) && s.toLowerCase() !== q) out.push(s);
  };
  if (context) resultFollowUps(context).forEach(add);
  if (!out.length) {
    const subj = linked.find((l) => l.id && ["Method", "Task", "Dataset", "Topic"].includes(l.entity_type || ""));
    const org = linked.find((l) => l.id && l.entity_type === "Organization");
    if (subj) {
      const nm = displayName(subj.name || subj.text || "", subj.entity_type);
      add(`Which organizations publish the most papers on ${nm}?`);
      add(`Which organizations specialize most in ${nm} by lift?`);
    }
    if (org) add(`Which organizations does ${displayName(org.name || org.text || "", "Organization")} collaborate with most?`);
    if (steps.some((s) => s.tool === "trend")) {
      add("Which methods are declining as a share of papers from 2021 to 2025?");
      add("Which tasks grew fastest as a share of papers from 2021 to 2025?");
    }
  }
  if (!out.length) {
    add("Which organizations have published the most papers?");
    add("Which methods grew fastest as a share of AAAI and IJCAI papers from 2021 to 2025?");
  }
  return out.slice(0, 3);
}

/** Why an answer has no graph, said for its own kind of result. */
export function graphEmptyText(t: Pick<AskTurnLike, "status" | "steps" | "result">): string {
  if (t.status === "running") return "The graph appears here when a step returns entities that are linked.";
  const outcome = t.result?.outcome;
  if (outcome === "unsupported" && !t.steps.length) return "No query was run for this question, so there is nothing to draw.";
  if (outcome === "not_found") return "A name in the question matches nothing in the graph, so there is nothing to draw.";
  if (outcome === "empty") return "No records matched, so there is nothing to draw.";
  if (outcome === "error") return "The query failed, so there is nothing to draw.";
  if (!t.steps.length) return "No graph for this answer.";
  return "These results came with no links between entities to draw. The Table and Chart tabs show them.";
}

/* ---------------------------------------------------------------------------------------- */
/* Shared turn presentation + walk-to-canvas conversion                                      */
/* ---------------------------------------------------------------------------------------- */

export interface AskTurnLike {
  id: string;
  question: string;
  /** The complete question a follow-up was read as. */
  readAs?: string;
  mode: AskGraphMode;
  status: "running" | "done" | "error" | "ambiguous";
  stage: string | null;
  linked: LinkedEntity[];
  plan: Array<{ tool: string; args: Record<string, unknown>; purpose?: string }> | null;
  planArrived: boolean;
  parsedArrived?: boolean;
  fromCache?: boolean;
  steps: TraceStep[];
  subgraph: SubgraphData | null;
  answer: string;
  evidence: AskCitationsEvent;
  result: AskResult | null;
}

export interface TurnPresentation {
  plainSteps: PlainStep[];
  stepTables: StepTable[];
  executedCount: number;
  blocks: Block[];
  follow: string[];
  evidence: {
    graph: GraphModel | null;
    graphEmptyReason: string;
    revealed: number;
    done: boolean;
    chart: ChartSpec;
    tables: StepTable[];
    nameMatches: StepTable[];
    excerpts: Array<{ name: string; text: string }>;
    primary?: EvidencePrimary;
    footnotes: Footnote[];
    resultPaperIds: string[];
    citedPaperIds: string[];
    targets: Record<number, string[]>;
  };
}

export function primaryEvidenceTab(evidence: TurnPresentation["evidence"]) {
  const { primary, chart, graph, tables, excerpts } = evidence;
  if (!primary) return graph ? "Graph" : chart.kind !== "none" ? "Chart" : tables.length ? "Table" : "Papers";
  const byView = {
    chart: chart.kind !== "none" ? "Chart" : "Table",
    graph: graph ? "Graph" : "Table",
    table: "Table", papers: "Papers", excerpts: excerpts.length ? "Excerpts" : "Table", card: "Table",
  } as const;
  return byView[primary];
}

export function buildTurnModel(t: AskTurnLike): TurnPresentation {
  const idx = buildNameIndex(t.linked, t.steps, t.subgraph);
  const running = t.status === "running";
  const plainSteps: PlainStep[] = [];
  const understood = t.parsedArrived || t.planArrived || !!t.steps.length || !!t.readAs || t.status === "ambiguous";
  if (understood || (running && t.stage === "parsing")) {
    plainSteps.push({ key: "read", title: "Understand the question", state: understood ? "done" : "active" });
  }
  if (t.status === "ambiguous" || t.linked.some((entity) => entity.id)) {
    plainSteps.push({
      key: "resolve", title: t.status === "ambiguous" ? "Resolve researcher identity" : "Identify query entities",
      state: t.status === "ambiguous" ? "pending" : "done",
      result: t.status === "ambiguous" ? "Choose which researcher you meant" : recognisedText(t.linked),
    });
  }
  if (t.plan?.length) {
    plainSteps.push({ key: "plan", title: "Plan the queries", state: "done" });
  }

  const calls = new Map(t.plan?.map((p, i) => [i + 1, p]));
  const executions = new Map(t.steps.map((step) => [step.step, step]));
  const numbers = [...new Set([...calls.keys(), ...executions.keys()])].sort((a, b) => a - b);
  const next = numbers.find((number) => !executions.has(number));
  for (const number of numbers) {
    const ex = executions.get(number);
    const call = ex || calls.get(number)!;
    const state: PlainStep["state"] = ex
      ? ex.status === "skipped" || ex.status === "unsupported" ? ex.status
        : ex.error || ex.status === "error" ? "error"
        : ex.status === "empty" || ex.empty || (ex.row_count ?? ex.rows.length) === 0 ? "empty"
        : "done"
      // Live plans list calls as they return. A replay can point to the next recorded step.
      : running && t.fromCache && number === next ? "active" : "pending";
    plainSteps.push({
      key: `s${number}`,
      title: describeStep(call.tool, call.args, idx),
      result: ex ? describeResult(ex) : !running ? "No result was received for this planned step" : undefined,
      state, stepNumber: number, call, execution: ex,
    });
  }
  if (running && !t.fromCache && t.stage === "retrieving") {
    plainSteps.push({ key: "retrieve", title: "Retrieve evidence", state: "active" });
  }
  const source = t.result?.answer_source;
  const check = t.result?.faithfulness;
  const writing = running && (t.stage === "synthesizing" || t.stage === "writing") && (t.steps.length > 0 || t.planArrived);
  if (writing || (t.answer && (source || check) && t.steps.length > 0)) {
    plainSteps.push({
      key: "write", title: source === "results" ? "Build the answer from result rows" : "Prepare the answer",
      state: writing ? "active" : "done",
    });
  }
  if (t.steps.length && (source === "fallback" || (source !== "results" && typeof check?.passed === "boolean"))) {
    const passed = source !== "fallback" && check?.passed === true;
    plainSteps.push({
      key: "verify", title: "Check the model summary", state: passed ? "done" : "error",
      result: passed ? "The API reported a pass for the automated evidence check"
        : source === "fallback" ? "The summary failed checks. The answer lists retrieved results." : "Some claims did not match the retrieved evidence",
    });
  }
  const tables = buildTables(t.steps, idx);
  const resultPapers = (t.evidence.result_papers || []).map((r) => ({
    step: r.step,
    paper_ids: r.paper_ids,
  }));
  const { blocks, footnotes } = footnoteAnswer(
    t.answer,
    plainSteps,
    tables,
    resultPapers,
  );
  const citedIds = footnotes.flatMap((f) => f.papers);
  const resultIds = [
    ...new Set([
      ...(t.evidence.result_papers || []).flatMap((r) => r.paper_ids),
      ...(t.evidence.citations || []).map((c) => c.paper_id),
    ]),
  ];
  const graph =
    t.status === "ambiguous" && !t.steps.length
      ? buildCandidateGraph(t.result?.ambiguous || [])
      : buildGraph(t.steps, t.linked, t.subgraph, idx, t.status === "running", t.result?.answer_steps);
  const declared = t.result?.answer_steps;
  const selected = answerSteps(t.steps, declared);
  const chart = chooseChart(t.steps, declared, idx);
  const resultTables = declared ? selected.flatMap((step) => tables.filter((table) => table.step === step.step)) : tables;
  const nameMatches = declared ? tables.filter((table) => t.steps.some((step) => step.step === table.step && step.tool === "find")) : [];
  const excerpts = selected.filter((step) => step.view?.primary === "excerpts").flatMap((step) => {
    const rows = step.rows.flatMap((row) => {
      const value = row.excerpt ?? row.claim ?? row.summary;
      return typeof value === "string" && value ? [{ name: row.claim ? "" : rowName(row), text: value }] : [];
    });
    return rows.length || !step.details?.summary
      ? rows : [{ name: step.title || "", text: step.details.summary }];
  });
  const primary = selected[0]?.view?.primary;
  const graphEmptyReason = graphEmptyText(t);
  return {
    plainSteps,
    stepTables: tables,
    executedCount: t.steps.length,
    blocks,
    follow: t.status === "done" ? followUps(t.readAs || t.question, t.linked, t.steps, t.result?.context) : [],
    evidence: {
      graph,
      graphEmptyReason,
      revealed: t.planArrived || t.steps.length ? t.steps.length : -1,
      done: t.status !== "running",
      chart,
      tables: resultTables,
      nameMatches,
      excerpts,
      primary,
      footnotes,
      resultPaperIds: resultIds,
      citedPaperIds: citedIds,
      targets: footnoteTargets(footnotes, tables, graph),
    },
  };
}

const DIRECTED_RELATIONS = new Set(["AUTHORED", "AFFILIATED_WITH", "PUBLISHED_IN", "CITES", "HAS_TOPIC", "SUBTOPIC_OF", "USES_METHOD", "ADDRESSES_TASK", "USES_DATASET", "APPLIED_TO", "EVALUATED_ON", "PART_OF", "MEMBER_OF"]);

/** Evidence class of each predicate, used only when a step row does not carry its own. */
const EVIDENCE_BY_RELATION: Record<string, string> = {
  AUTHORED: "observed", AFFILIATED_WITH: "observed", PUBLISHED_IN: "observed", CITES: "observed",
  HAS_TOPIC: "inferred_topic", SUBTOPIC_OF: "curated_taxonomy",
  COAUTHORED_WITH: "derived", COLLABORATED_WITH: "derived", RESEARCHES_TOPIC: "derived", CONTRIBUTES_TO_TOPIC: "derived",
  USES_METHOD: "extracted", ADDRESSES_TASK: "extracted", USES_DATASET: "extracted", APPLIED_TO: "extracted", EVALUATED_ON: "extracted",
  PART_OF: "wikidata", MEMBER_OF: "wikidata", RELATED_TO: "aggregated",
};

const CANVAS_LABELS = new Set<NodeLabel>([
  "Researcher",
  "Paper",
  "Organization",
  "Topic",
  "Venue",
  "Method",
  "Task",
  "Dataset",
]);

function toCanvasLabel(raw: string): NodeLabel {
  if (CANVAS_LABELS.has(raw as NodeLabel)) return raw as NodeLabel;
  return "Topic";
}

export function graphModelToCanvasSubgraph(
  model: GraphModel,
  graphVersion: string,
  fallbackTitle = "Ask evidence walk",
): {
  title: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  centerId: string | null;
} {
  const degreeById = new Map<string, number>();
  const strengthById = new Map<string, number>();
  for (const e of model.edges) {
    const w = e.weight || 1;
    degreeById.set(e.source.id, (degreeById.get(e.source.id) || 0) + 1);
    degreeById.set(e.target.id, (degreeById.get(e.target.id) || 0) + 1);
    strengthById.set(e.source.id, (strengthById.get(e.source.id) || 0) + w);
    strengthById.set(e.target.id, (strengthById.get(e.target.id) || 0) + w);
  }
  const nodes: GraphNode[] = model.nodes.map((n) => {
    const label = toCanvasLabel(n.label);
    const deg = degreeById.get(n.id) || 1;
    const strVal = strengthById.get(n.id) || deg;
    return {
      id: n.id,
      label,
      name: n.name || n.short,
      group: label,
      score: n.strong ? Math.max(20, strVal * 2) : Math.max(4, strVal),
      displayed_degree: deg,
      displayed_strength: strVal,
      x: ((n.x / Math.max(1, model.width)) - 0.5) * 10,
      y: ((n.y / Math.max(1, model.height)) - 0.5) * 10,
      properties: { ask_short: n.short },
    };
  });
  const byId = new Map(model.nodes.map((n) => [n.id, n]));
  const edges: GraphEdge[] = model.edges.map((e, i) => {
    const kind = edgeKind(e.relation);
    const from = byId.get(e.graphEdge?.from || "") || e.source;
    const to = byId.get(e.graphEdge?.to || "") || e.target;
    const relation = (e.relation ?? "ASK_WALK") as GraphEdge["relation"];
    const directed = kind === "graph" && DIRECTED_RELATIONS.has(relation);
    return {
      // A stored id lets Explore show the link's evidence; the others are not graph links.
      edge_id: e.graphEdge?.id || `walk:${e.id}:${i}`,
      relation,
      source: from.id,
      target: to.id,
      source_name: from.name,
      target_name: to.name,
      source_label: toCanvasLabel(from.label),
      target_label: toCanvasLabel(to.label),
      directed,
      symmetric: !directed,
      evidence_kind: (kind === "graph" ? e.graphEdge?.evidenceKind || EVIDENCE_BY_RELATION[relation] || "observed" : "ask_walk") as GraphEdge["evidence_kind"],
      evidence_ids: [],
      support_count: Math.max(1, Math.round(e.weight || 1)),
      method_version: kind === "graph" ? "" : "ask-walk-v1",
      graph_version: graphVersion,
      validation_status: kind === "graph" ? "accepted" : "not a graph edge",
      properties: { title: e.title },
    };
  });
  const centerNode = model.nodes.find((n) => n.strong) || model.nodes[0];
  return {
    title: centerNode?.name || fallbackTitle,
    nodes,
    edges,
    centerId: centerNode?.id ?? null,
  };
}
