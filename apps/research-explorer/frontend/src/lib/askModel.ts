/**
 * Presentation model for Ask: turns the SSE trace (parsed → plan → step → subgraph → token →
 * citations → final) into plain-language plan steps, readable tables, an automatically chosen
 * chart, a deterministic graph layout and numbered footnotes. Nothing here changes the data:
 * values are formatted for reading and every identifier is replaced by its name.
 */
import { displayName, kindFromId, orgName, plural, shortOrg, subjectName } from "./names";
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
  /** The step that gave the node its role. */
  role_step?: number;
  rank?: number;
  value?: number;
  year?: number;
}

export interface SubgraphData {
  nodes: SubgraphNode[];
  /** kind "graph" is a stored relationship; "computed" is a count made by the query. */
  edges: Array<{ source: string; target: string; relation?: string; support_count?: number | null; hop?: number; edge_id?: string; kind?: string; evidence_kind?: string }>;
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

/** A filter value, which the planner may give as one ID or a list. */
function filterIds(value: unknown): string[] {
  return (Array.isArray(value) ? value : [value]).filter((v): v is string => typeof v === "string" && !!v);
}

function subjectFromFilters(f: Record<string, any> | undefined, idx: Map<string, NamedEntity>): string | null {
  if (!f) return null;
  for (const k of ["method_id", "task_id", "dataset_id", "topic_id", "subject_id"]) {
    const id = filterIds(f[k])[0];
    if (id) return nameOf(idx, id, "the subject").toLowerCase();
  }
  return null;
}

/** The restrictions of a step in words: " on graph neural networks, from AAAI, in 2024". */
export function scopeText(f: Record<string, any> | undefined, idx: Map<string, NamedEntity>, skip?: string): string {
  if (!f) return "";
  const parts: string[] = [];
  const subject = subjectFromFilters(f, idx);
  if (subject) parts.push(`on ${subject}`);
  for (const key of ["organization_id", "researcher_id"]) {
    const ids = filterIds(f[key]);
    if (!ids.length || key === `${skip}_id`) continue;
    parts.push(ids.length > 3 ? `from ${ids.length} ${key === "organization_id" ? "organizations" : "researchers"}` : `from ${ids.map((i) => nameOf(idx, i, "an entity")).join(" and ")}`);
  }
  if (f.venue) parts.push(`at ${filterIds(f.venue)[0]?.replace(/^venue:/, "").toUpperCase()}`);
  const lo = f.year_min ?? f.year;
  const hi = f.year_max ?? f.year;
  if (lo != null && lo === hi) parts.push(`in ${lo}`);
  else if (lo != null && hi != null) parts.push(`from ${lo} to ${hi}`);
  else if (lo != null) parts.push(`from ${lo} on`);
  else if (hi != null) parts.push(`up to ${hi}`);
  return parts.length ? ` ${parts.join(", ")}` : "";
}

const isGrowth = (s: { args?: Record<string, any>; metric?: string | null }) =>
  s.metric === "share_delta" || s.metric === "count_delta_per_year" || s.args?.metric === "share_growth" || s.args?.metric === "count_growth";

/** The year a before-and-after comparison splits at. */
const cutoffOf = (args: Record<string, any> | undefined): number => Number(args?.filters?.after_year ?? args?.after_year ?? 2022);

const METRIC_WORD: Record<string, string> = {
  paper_count: "number of papers",
  citations: "citations inside the corpus",
  share: "share of papers",
  pagerank: "PageRank",
  betweenness: "betweenness centrality",
  eigenvector: "eigenvector centrality",
  degree: "number of network neighbours",
  strength: "weighted degree",
  lift: "specialisation (lift)",
  rca: "revealed comparative advantage",
  ppr_score: "personalized PageRank",
};

/** Parse the share-growth note: "37 organization(s) qualified (27 excluded …); showing top 15". */
function shareGrowthResult(note: string | undefined, rowCount: number): string {
  const q = note?.match(/(\d+) organi[sz]ation\(s\) qualified/);
  const top = note?.match(/showing top (\d+)/);
  if (q) return `${q[1]} organizations had enough papers; ${top ? top[1] : rowCount} listed`;
  return `${plural(rowCount, "organization")} compared`;
}

export interface PlainStep {
  key: string;
  title: string;
  result?: string;
  state: "pending" | "active" | "done" | "error";
  stepNumber?: number;
}

export function describeStep(tool: string, args: Record<string, any> = {}, idx: Map<string, NamedEntity>, mode?: string): string {
  const f = (args.filters || {}) as Record<string, any>;
  const targets: string[] = Array.isArray(f.target_labels) ? f.target_labels : [];
  const tgt = targets.length ? targets.map((t) => LABEL_PLURAL[t] || `${t.toLowerCase()}s`).join(" and ") : "connected entities";
  const preds: string[] = Array.isArray(args.predicates) ? args.predicates : [];
  const seeds = filterIds(args.node_id);
  const center = seeds.length > 1 || String(args.node_id || "").startsWith("$step") ? "the entities found above" : nameOf(idx, seeds[0], "the starting point");
  const entityIds = filterIds(args.entity_ids);
  switch (tool) {
    case "find":
      return `Look up “${str(args.text) || "the name"}” in the graph`;
    case "neighbors":
      if (f.include_cooccurrence) return `Find ${tgt} that appear in the same papers as ${center}`;
      if (preds.includes("COAUTHORED_WITH")) return `Find researchers who co-authored with ${center}${scopeText(f, idx)}`;
      if (preds.includes("COLLABORATED_WITH")) return `Find organizations that share papers with ${center}${scopeText(f, idx)}`;
      return `Follow ${center}'s links to ${tgt}`;
    case "path":
      return `Find the shortest connection between ${nameOf(idx, args.source_id, "the first")} and ${nameOf(idx, args.target_id, "the second")}`;
    case "papers":
      return `Find and count the papers${scopeText(f, idx) || " in the corpus"}`;
    case "aggregate": {
      const by = str(args.by || "year");
      if (isGrowth({ args }) || by === "organization_year") {
        if (!isGrowth({ args })) return `Count each organization's papers by year${scopeText(f, idx, "organization")}`;
        const subject = subjectFromFilters(f, idx) || "the subject";
        return `Compare each organization's ${args.metric === "count_growth" ? "papers per year" : "share of papers"} on ${subject} up to ${cutoffOf(args)} and after`;
      }
      const measure = METRIC_WORD[str(args.metric)] || METRIC_WORD.paper_count;
      const about = entityIds.filter((id) => !id.startsWith(`${by}:`));
      const aboutText = about.length === 1 ? ` for ${nameOf(idx, about[0], "the subject")}` : "";
      if (by === "year") return `Work out the ${measure} each year${aboutText}${scopeText(f, idx)}`;
      const own = entityIds.filter((id) => id.startsWith(`${by}:`));
      if (own.length > 1 && own.length <= 5) return `Compare ${own.map((id) => nameOf(idx, id, "an entity")).join(" and ")} by ${measure}${scopeText(f, idx, by)}`;
      const which = String(args.entity_ids || "").startsWith("$step") || own.length > 5 ? `the ${LABEL_PLURAL[capital(by)] || `${by}s`} found above` : LABEL_PLURAL[capital(by)] || `${by}s`;
      return `Rank ${which} by ${measure}${aboutText}${scopeText(f, idx, by)}`;
    }
    case "rank": {
      const scope = args.scope ? nameOf(idx, args.scope, str(args.scope).split(":").pop() || "the subject") : null;
      const who = args.network === "N1" ? "researchers" : args.network === "N3" ? "papers" : "organizations";
      const measure = METRIC_WORD[str(args.measure)];
      if (scope && (!args.measure || args.measure === "lift" || args.measure === "ppr")) return `Rank ${who} by how concentrated their work is on ${scope.toLowerCase()}`;
      if (scope) return `Rank ${who} on ${scope.toLowerCase()} by ${measure || str(args.measure)}`;
      return `Rank ${who} by ${measure || "influence"} in the ${NETWORK_WORD[str(args.network)] || "network"}`;
    }
    case "community":
      return `Find the research community around ${nameOf(idx, args.node_or_community_id, "this entity")}`;
    case "community_report":
      return mode === "global" ? "Read the summaries of the research communities" : "Read the community report";
    case "local_search":
      return "Gather what the graph says about the subject";
    case "trend": {
      const kind = str(args.subject_or_kind);
      if (["Method", "Task", "Dataset", "Topic"].includes(kind)) {
        const cls = args.trend_class ? `${args.trend_class} ` : "";
        return `Order ${cls}${LABEL_PLURAL[kind]} by how their share of papers changed, 2021 to 2025`;
      }
      return `Look up ${nameOf(idx, kind, "the subject")}'s share of papers, 2021 to 2025`;
    }
    default:
      return "Run a graph query";
  }
}

export function describeResult(step: TraceStep, idx: Map<string, NamedEntity>): string {
  const n = step.row_count ?? step.rows.length;
  const total = step.total_count ?? null;
  if (step.status === "skipped") return "Not run, because an earlier step had no result";
  if (step.status === "unsupported") return step.note || "The graph tools cannot answer this part";
  if (step.status === "error" || step.error) return "This query failed to run";
  if (step.empty || n === 0) return "No matching records";
  const f = (step.args?.filters || {}) as Record<string, any>;
  const listed = (count: number, one: string, many?: string) =>
    total != null && total > count ? `${total.toLocaleString("en")} ${many || `${one}s`} match; ${count.toLocaleString("en")} listed` : plural(count, one, many);
  switch (step.tool) {
    case "find":
      return plural(n, "match", "matches");
    case "neighbors": {
      const t = Array.isArray(f.target_labels) && f.target_labels.length === 1 ? LABEL_PLURAL[f.target_labels[0]] : null;
      const preds: string[] = Array.isArray(step.args?.predicates) ? step.args!.predicates : [];
      const all = (total ?? n).toLocaleString("en");
      if (preds.includes("COLLABORATED_WITH")) return `${all} collaborators found`;
      if (preds.includes("COAUTHORED_WITH")) return `${all} co-authors found`;
      return `${all} ${t || "connections"} found`;
    }
    case "path":
      return `Connected in ${plural(n, "step")}`;
    case "papers":
      return listed(n, "paper");
    case "aggregate":
      if (isGrowth(step) || (!step.result_kind && step.args?.by === "organization_year")) return shareGrowthResult(step.note, step.rows.length);
      if (step.result_kind === "series") return `${plural(n, "row")} by year`;
      return listed(n, str(step.args?.by) || "group");
    case "rank":
      return plural(n, step.args?.network === "N1" ? "researcher" : step.args?.network === "N3" ? "paper" : "organization") + " ranked";
    case "trend":
      return n === 1 ? "Trend found" : `${n} subjects listed`;
    case "community_report": {
      const m = step.note?.match(/over (\d+) community reports/);
      return m ? `${m[1]} community summaries read, ${plural(n, "finding")} kept` : `${plural(n, "finding")}`;
    }
    case "local_search":
      return `${plural(n, "record")} gathered`;
    default:
      return plural(n, "row");
  }
  void idx;
}

export function recognisedText(linked: LinkedEntity[], parsed: Record<string, any> | null | undefined): string {
  const names = linked
    .filter((l) => l.name || l.text)
    .filter((l) => l.id)
    .map((l) => `${displayName(l.name || l.text || "", l.entity_type)} (${(l.entity_type || "name").toLowerCase()})`);
  const after = parsed?.after_year || parsed?.filters?.after_year;
  const year = parsed?.year || parsed?.filters?.year;
  const parts = [...names];
  if (after) parts.push(`after ${after}`);
  else if (year) parts.push(`in ${year}`);
  return parts.length ? `Recognised ${parts.join(", ")}` : "No specific names; answering from the whole graph";
}

/* ---------------------------------------------------------------------------------------- */
/* Tables                                                                                    */
/* ---------------------------------------------------------------------------------------- */

export type CellFormat = "text" | "int" | "pct" | "pp" | "x" | "pctYear" | "score";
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
    case "pctYear":
      return n == null ? str(v) : `${n >= 0 ? "+" : "−"}${Math.abs(n * 100).toFixed(0)}% a year`;
    case "score":
      return n == null ? str(v) : formatScore(n);
    default:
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

function neighborRows(s: TraceStep, idx: Map<string, NamedEntity>): Row[] {
  // One row per neighbour, keeping the strongest link.
  const best = new Map<string, Row>();
  for (const r of s.rows) {
    const id = str(r.neighbor_id) || (str(r.source_id) === str(r.center_id) ? str(r.target_id) : str(r.source_id));
    if (!id) continue;
    const prev = best.get(id);
    if (!prev || (num(r.support_count) || 0) > (num(prev.support_count) || 0)) best.set(id, { ...r, _id: id });
  }
  return [...best.values()]
    .sort((a, b) => (num(b.support_count) || 0) - (num(a.support_count) || 0))
    .map((r): Row => ({ ...r, _name: str(r.neighbor_name) ? displayName(str(r.neighbor_name), str(r.neighbor_label)) : nameOf(idx, r._id, "Unnamed") }));
}

/** What the number on a neighbourhood link counts. */
function supportWord(relation: string): string {
  return (
    ({ COLLABORATED_WITH: "Shared papers", COAUTHORED_WITH: "Co-authored papers", AFFILIATED_WITH: "Papers listing it", COOCCURS_IN_PAPERS: "Papers with both" } as Record<string, string>)[relation] ||
    "Supporting papers"
  );
}

const METRIC_FORMAT: Record<string, CellFormat> = {
  paper_count: "int", citations: "int", in_citations: "int", degree: "int", share: "pct", lift: "x", rca: "x",
  pagerank: "score", betweenness: "score", eigenvector: "score", strength: "score", ppr_score: "score",
};

const rowId = (r: Row): string => str(r.group_key || r.entity_id || r.id || r.neighbor_id);

/** A ranking or comparison row's name: aggregate rows say it in ``label``, rank rows in ``name``. */
function rankedName(r: Row): string {
  const id = rowId(r);
  const raw = str(r.group_key ? r.label : r.entity_name || r.name || r.title);
  return displayName(raw, id.includes(":") ? kindFromId(id) : str(r.label));
}

function kindColumn(s: TraceStep): string {
  const by = str(s.args?.by).replace("organization_year", "organization");
  if (by) return capital(by);
  const first = s.rows[0] ? rowId(s.rows[0]) : "";
  return (first.includes(":") && kindFromId(first)) || "Name";
}

/** The table of a ranking or comparison reported with its metric (D046 results). */
function rankingTable(s: TraceStep, idx: Map<string, NamedEntity>): StepTable {
  const metric = str(s.metric) || "paper_count";
  const rows = [...s.rows, ...(s.context_rows || [])];
  const columns: TableColumn[] = [
    { key: "rank", label: "Rank", format: "int", numeric: true },
    { key: "name", label: kindColumn(s), format: "text" },
    { key: "metric", label: s.metric_label || METRIC_WORD[metric] || metric, format: METRIC_FORMAT[metric] || "score", numeric: true },
  ];
  const extra = (key: string, label: string, format: CellFormat = "int") => {
    if (key !== metric && rows.some((r) => num(r[key]) != null)) columns.push({ key, label, format, numeric: true });
  };
  extra("paper_count", "Papers");
  extra("denominator", "Out of");
  extra("subject_papers", "Papers on the subject");
  extra("total_papers", "All papers");
  extra("degree", "Network neighbours");
  const context = new Set(s.context_rows || []);
  const scope = scopeText(s.args?.filters, idx, str(s.args?.by));
  return {
    step: s.step,
    title: `${LABEL_PLURAL[kindColumn(s)] ? capital(LABEL_PLURAL[kindColumn(s)]) : "Entries"} by ${METRIC_WORD[metric] || (s.metric_label || "ranking").toLowerCase()}${scope}`,
    columns,
    rows: rows.map((r) => ({
      rank: r.rank, name: rankedName(r), metric: r[metric], paper_count: r.paper_count, denominator: r.denominator,
      subject_papers: r.subject_papers, total_papers: r.total_papers, degree: r.degree, _context: context.has(r) || undefined,
    })),
    rowPapers: rows.map((r) => (Array.isArray(r.paper_ids) ? (r.paper_ids as string[]) : [])),
    rowIds: rows.map((r) => rowId(r) || null),
    totalRows: s.total_count ?? s.rows.length,
    note: [context.size ? "Faded rows come next in the ranking and are not part of the answer." : "", s.basis === "paper_affiliation" ? "A paper counts for an organization only when an author listed it on that paper." : ""].filter(Boolean).join(" "),
  };
}

export function buildTables(steps: TraceStep[], idx: Map<string, NamedEntity>): StepTable[] {
  const out: StepTable[] = [];
  for (const s of steps) {
    if (!s.rows?.length) continue;
    const f = (s.args?.filters || {}) as Record<string, any>;
    const base = { step: s.step, totalRows: s.total_count ?? s.row_count ?? s.rows.length };
    const growth = s.tool === "aggregate" && (isGrowth(s) || (!s.result_kind && s.args?.by === "organization_year"));
    if ((s.result_kind === "ranking" || s.result_kind === "comparison") && !growth) {
      out.push(rankingTable(s, idx));
    } else if (s.tool === "neighbors") {
      const rows = neighborRows(s, idx);
      const lbl = Array.isArray(f.target_labels) && f.target_labels.length === 1 ? f.target_labels[0] : "Entity";
      const isCo = rows.some((r) => r.relation === "COOCCURS_IN_PAPERS") || f.include_cooccurrence;
      const relations = new Set(rows.map((r) => str(r.relation)));
      out.push({
        ...base,
        title: describeStep(s.tool, s.args, idx).replace(/^Find /, "").replace(/^./, (c) => c.toUpperCase()),
        columns: [
          { key: "name", label: lbl === "Entity" ? "Name" : lbl, format: "text" },
          ...(rows.some((r) => r.neighbor_sector) ? [{ key: "sector", label: "Sector", format: "text" as const }] : []),
          { key: "shared", label: relations.size === 1 ? supportWord([...relations][0]) : "Supporting papers", format: "int", numeric: true },
          ...(isCo ? [{ key: "link", label: "Link", format: "text" as const }] : []),
        ],
        rows: rows.map((r) => ({
          name: r._name,
          sector: str(r.neighbor_sector),
          shared: num(r.support_count),
          link: r.relation === "COOCCURS_IN_PAPERS" ? "same paper" : "stated in a paper",
        })),
        rowPapers: rows.map((r) => (Array.isArray(r.paper_ids) ? (r.paper_ids as string[]) : Array.isArray(r.support_paper_ids) ? (r.support_paper_ids as string[]) : [])),
        rowIds: rows.map((r) => str(r._id) || null),
      });
    } else if (growth) {
      const y = cutoffOf(s.args);
      const preShare = Object.keys(s.rows[0]).find((k) => /^pre_.*_share$/.test(k)) || "pre_share";
      const postShare = Object.keys(s.rows[0]).find((k) => /^post_.*_share$/.test(k)) || "post_share";
      const perYear = s.metric === "count_delta_per_year";
      out.push({
        ...base,
        title: `${perYear ? "Papers" : "Share of papers"} on ${subjectFromFilters(f, idx) || "the subject"}, up to ${y} and after`,
        columns: [
          { key: "name", label: "Organization", format: "text" },
          { key: "pre", label: `Up to ${y}`, format: "text", numeric: true },
          { key: "post", label: `After ${y}`, format: "text", numeric: true },
          { key: "share", label: "Share after", format: "pct", numeric: true },
          { key: "change", label: "Change in share", format: "pp", numeric: true },
          ...(perYear ? [{ key: "perYear", label: "Change in papers per year", format: "score" as const, numeric: true }] : []),
        ],
        rows: s.rows.map((r) => ({
          name: orgName(str(r.entity_name)),
          pre: r.pre_papers,
          post: r.post_papers,
          share: r[postShare],
          change: r.share_delta,
          perYear: r.count_delta_per_year,
          _pre: r[preShare],
        })),
        rowPapers: s.rows.map((r) => (Array.isArray(r.paper_ids) ? (r.paper_ids as string[]) : [])),
        rowIds: s.rows.map((r) => str(r.entity_id) || null),
      });
    } else if (s.tool === "aggregate" && s.rows[0].entity_id != null && s.rows[0].year != null) {
      out.push({
        ...base,
        title: `Papers by year${scopeText(f, idx, "organization")}`,
        columns: [
          { key: "name", label: "Organization", format: "text" },
          { key: "year", label: "Year", format: "text", numeric: true },
          { key: "papers", label: "Papers", format: "int", numeric: true },
          { key: "total", label: "All years", format: "int", numeric: true },
        ],
        rows: s.rows.map((r) => ({ name: orgName(str(r.entity_name)), year: str(r.year), papers: r.paper_count, total: r.total_papers })),
        rowPapers: s.rows.map((r) => (Array.isArray(r.paper_ids) ? (r.paper_ids as string[]) : [])),
        rowIds: s.rows.map((r) => str(r.entity_id) || null),
      });
    } else if (s.tool === "aggregate") {
      const byYear = s.args?.by === "year";
      out.push({
        ...base,
        title: describeStep(s.tool, s.args, idx).replace(/^(Count|Work out|Rank) (the )?/, "").replace(/^./, (c) => c.toUpperCase()),
        columns: [
          { key: "name", label: byYear ? "Year" : "Name", format: "text" },
          { key: "papers", label: "Papers", format: "int", numeric: true },
          ...(s.rows.some((r) => num(r.share) != null) ? [{ key: "share", label: "Share of papers", format: "pct" as const, numeric: true }] : []),
        ],
        rows: s.rows.map((r) => ({ name: byYear ? str(r.label || r.group_key) : displayName(str(r.label), kindFromId(str(r.group_key))), papers: r.paper_count, share: r.share })),
        rowPapers: s.rows.map((r) => (Array.isArray(r.paper_ids) ? (r.paper_ids as string[]) : [])),
        rowIds: s.rows.map((r) => (byYear ? null : str(r.group_key) || null)),
      });
    } else if (s.tool === "rank") {
      const lift = s.rows.some((r) => num(r.lift) != null);
      const scope = s.args?.scope ? nameOf(idx, s.args.scope, "the subject").toLowerCase() : null;
      out.push({
        ...base,
        title: lift && scope ? `Organizations most specialised in ${scope}` : describeStep(s.tool, s.args, idx).replace(/^Rank /, "").replace(/^./, (c) => c.toUpperCase()),
        columns: lift
          ? [
              { key: "name", label: s.args?.network === "N1" ? "Researcher" : "Organization", format: "text" },
              { key: "lift", label: "Specialisation", format: "x", numeric: true },
              { key: "subject", label: "Papers on the subject", format: "int", numeric: true },
              { key: "total", label: "All papers", format: "int", numeric: true },
            ]
          : [
              { key: "name", label: "Name", format: "text" },
              { key: "score", label: "Network score", format: "score", numeric: true },
              ...(s.rows.some((r) => num(r.degree) != null) ? [{ key: "degree", label: "Network neighbours", format: "int" as const, numeric: true }] : []),
            ],
        rows: s.rows.map((r) => ({
          name: displayName(str(r.name), str(r.label) || kindFromId(str(r.id))),
          lift: r.lift,
          subject: r.subject_papers,
          total: r.total_papers,
          score: r.pagerank ?? r.score ?? r.ppr_score,
          degree: r.degree,
        })),
        rowPapers: s.rows.map(() => []),
        rowIds: s.rows.map((r) => str(r.id) || null),
      });
    } else if (s.tool === "trend") {
      out.push({
        ...base,
        title: s.rows.length > 1 ? `${s.args?.trend_class ? `${String(s.args.trend_class)[0].toUpperCase()}${String(s.args.trend_class).slice(1)} ` : ""}${LABEL_PLURAL[str(s.rows[0].kind)] || "subjects"}` : "Share of papers by year",
        columns: [
          { key: "name", label: str(s.rows[0].kind) || "Subject", format: "text" },
          { key: "papers", label: "Papers", format: "int", numeric: true },
          { key: "s21", label: "Share 2021", format: "pct", numeric: true },
          { key: "s25", label: "Share 2025", format: "pct", numeric: true },
          ...(s.rows.some((r) => num(r.share_change) != null) ? [{ key: "change", label: "Change in share", format: "pp" as const, numeric: true }] : []),
          { key: "cagr", label: "Yearly growth of share", format: "pctYear", numeric: true },
        ],
        rows: s.rows.map((r) => {
          const sh = (r.share_by_year || {}) as Record<string, number>;
          return { name: subjectName(str(r.name), str(r.kind)), papers: r.total_papers, s21: sh["2021"], s25: sh["2025"], change: r.share_change, cagr: r.cagr_of_share_2021_2025 };
        }),
        rowPapers: s.rows.map(() => []),
        rowIds: s.rows.map((r) => str(r.id) || null),
      });
    } else if (s.tool === "papers") {
      out.push({
        ...base,
        title: `Papers${scopeText(f, idx)}`,
        columns: [
          { key: "name", label: "Title", format: "text" },
          ...(s.rows.some((r) => r.venue_id) ? [{ key: "venue", label: "Venue", format: "text" as const }] : []),
          { key: "year", label: "Year", format: "text", numeric: true },
          { key: "cited", label: "Citations inside the corpus", format: "int", numeric: true },
        ],
        rows: s.rows.map((r) => ({ name: str(r.title), venue: str(r.venue_id).replace(/^venue:/, "").toUpperCase(), year: r.year, cited: r.in_citations })),
        rowPapers: s.rows.map((r) => [str(r.id)]),
        rowIds: s.rows.map((r) => str(r.id) || null),
      });
    } else if (s.tool === "path") {
      out.push({
        ...base,
        title: "The connection, link by link",
        columns: [
          { key: "from", label: "From", format: "text" },
          { key: "link", label: "Link", format: "text" },
          { key: "to", label: "To", format: "text" },
          ...(s.rows.some((r) => num(r.support_count) != null) ? [{ key: "papers", label: "Supporting papers", format: "int" as const, numeric: true }] : []),
        ],
        rows: s.rows.map((r) => ({ from: nameOf(idx, r.source, "Unnamed"), link: RELATION_WORD[str(r.relation)] || str(r.relation).toLowerCase().replace(/_/g, " "), to: nameOf(idx, r.target, "Unnamed"), papers: r.support_count })),
        rowPapers: s.rows.map(() => []),
        rowIds: s.rows.map(() => null),
      });
    } else if (s.tool === "find") {
      out.push({
        ...base,
        title: "Matches",
        columns: [
          { key: "name", label: "Name", format: "text" },
          { key: "kind", label: "Type", format: "text" },
        ],
        rows: s.rows.map((r) => ({ name: displayName(str(r.name), str(r.label)), kind: str(r.label) })),
        rowPapers: s.rows.map(() => []),
        rowIds: s.rows.map((r) => str(r.id) || null),
      });
    } else if (s.tool === "community_report") {
      out.push({
        ...base,
        title: "Findings from the community summaries",
        columns: [{ key: "name", label: "Finding", format: "text" }],
        rows: s.rows.filter((r) => r.claim).map((r) => ({ name: cleanCommunityRefs(str(r.claim)) })),
        rowPapers: s.rows.filter((r) => r.claim).map((r) => (Array.isArray(r.paper_ids) ? (r.paper_ids as string[]) : [])),
        rowIds: s.rows.filter((r) => r.claim).map(() => null),
      });
    }
  }
  return out;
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

export type ChartSpec =
  | { kind: "lines"; caption: string; years: string[]; series: Array<{ name: string; values: number[]; weight: number }>; unit: "pct" | "count" }
  | { kind: "bars"; caption: string; panels: Array<{ title?: string; dotKind?: string; unit: CellFormat; items: Array<{ name: string; value: number; note?: string; muted?: boolean; id?: string }> }> }
  | { kind: "dumbbell"; caption: string; before: string; after: string; items: Array<{ name: string; from: number; to: number }> }
  | { kind: "none"; reason: string };

const YEARS = ["2021", "2022", "2023", "2024", "2025"];

export function chooseChart(steps: TraceStep[], tables: StepTable[], idx: Map<string, NamedEntity>): ChartSpec {
  const withRows = steps.filter((s) => s.rows?.length);
  if (!withRows.length) return { kind: "none", reason: "There is no table of numbers behind this answer, so there is nothing to chart." };
  const last = [...withRows].reverse().find((s) => s.tool !== "find") || withRows[withRows.length - 1];
  const f = (last.args?.filters || {}) as Record<string, any>;

  if ((last.result_kind === "ranking" || last.result_kind === "comparison") && !isGrowth(last)) return rankingChart(last, idx);
  if (last.result_kind === "paper_list") return paperChart(last, idx);
  if (last.result_kind === "path") return { kind: "none", reason: "A connection is a chain of links with no quantity to compare. The Graph tab shows it, and the Table tab lists each link." };
  if (last.result_kind === "series" && last.rows[0].entity_id != null) {
    const byName = new Map<string, Row[]>();
    for (const r of last.rows) byName.set(str(r.entity_name), [...(byName.get(str(r.entity_name)) || []), r]);
    const years = [...new Set(last.rows.map((r) => str(r.year)))].sort();
    return {
      kind: "lines",
      caption: `Papers each year${scopeText(f, idx, "organization")}.`,
      years,
      series: [...byName.entries()].slice(0, 8).map(([name, rows]) => ({
        name: orgName(name),
        values: years.map((y) => num(rows.find((r) => str(r.year) === y)?.paper_count) || 0),
        weight: 1,
      })),
      unit: "count",
    };
  }

  if (last.tool === "trend" && last.rows.some((r) => r.share_by_year)) {
    const rows = last.rows.slice(0, 8);
    const series = rows.map((r) => {
      const sh = (r.share_by_year || {}) as Record<string, number>;
      return { name: subjectName(str(r.name), str(r.kind)), values: YEARS.map((y) => (sh[y] || 0) * 100), weight: num(r.cagr_of_share_2021_2025) || num(r.slope_of_share) || 0 };
    });
    return {
      kind: "lines",
      caption: rows.length > 1 ? `Share of all papers each year for the ${rows.length} ${LABEL_PLURAL[str(last.rows[0].kind)] || "subjects"} in the answer.` : `Share of all papers each year.`,
      years: YEARS,
      series,
      unit: "pct",
    };
  }
  if (last.tool === "aggregate" && last.args?.by === "year") {
    const share = last.metric ? last.metric === "share" : last.rows.some((r) => num(r.share) != null);
    const subj = subjectFromFilters(f, idx) || (Array.isArray(last.args?.entity_ids) ? nameOf(idx, last.args!.entity_ids[0], "Subject") : "Subject");
    return {
      kind: "lines",
      caption: share ? `${capital(subj)}: share of all papers each year.` : `${capital(subj)}: papers each year.`,
      years: last.rows.map((r) => str(r.label || r.group_key)),
      series: [{ name: capital(subj), values: last.rows.map((r) => (share ? (num(r.share) || 0) * 100 : num(r.paper_count) || 0)), weight: 1 }],
      unit: share ? "pct" : "count",
    };
  }
  if (last.tool === "aggregate" && (isGrowth(last) || (!last.result_kind && last.args?.by === "organization_year"))) {
    const t = tables.find((x) => x.step === last.step);
    if (t && last.metric === "count_delta_per_year") {
      return {
        kind: "bars",
        caption: `Change in the number of papers on ${subjectFromFilters(f, idx) || "the subject"} per year, comparing the average year up to ${cutoffOf(last.args)} with the average year after.`,
        panels: [{ unit: "score", items: t.rows.slice(0, 12).map((r) => ({ name: str(r.name), value: num(r.perYear) || 0, note: `${str(r.pre)} before, ${str(r.post)} after` })) }],
      };
    }
    if (t) {
      const y = cutoffOf(last.args);
      const subj = subjectFromFilters(f, idx) || "the subject";
      const allZero = t.rows.every((r) => !num(r._pre));
      if (allZero) {
        const vals = t.rows.map((r) => num(r.share) || 0);
        return {
          kind: "bars",
          caption: `Share of each organization's papers that are about ${subj}, after ${y}. None of the ${t.rows.length} had such a paper up to ${y}, so the share after ${y} is the whole change: ${(Math.min(...vals) * 100).toFixed(1)}% to ${(Math.max(...vals) * 100).toFixed(1)}%.`,
          panels: [{ unit: "pct", items: t.rows.map((r) => ({ name: str(r.name), value: num(r.share) || 0, note: str(r.post) })) }],
        };
      }
      return {
        kind: "dumbbell",
        caption: `Share of each organization's papers that are about ${subj}, up to ${y} and after.`,
        before: `Up to ${y}`,
        after: `After ${y}`,
        items: t.rows.map((r) => ({ name: str(r.name), from: num(r._pre) || 0, to: num(r.share) || 0 })),
      };
    }
  }
  if (last.tool === "rank") {
    const t = tables.find((x) => x.step === last.step);
    if (t) {
      const lift = t.columns.some((c) => c.key === "lift");
      const scope = last.args?.scope ? nameOf(idx, last.args.scope, "the subject").toLowerCase() : null;
      return {
        kind: "bars",
        caption: lift && scope ? `Specialisation in ${scope}: how many times more of the organization's work is on it than average.` : "Influence score in the network.",
        panels: [{ unit: lift ? "x" : "score", items: t.rows.slice(0, 12).map((r) => ({ name: str(r.name), value: num(lift ? r.lift : r.score) || 0 })) }],
      };
    }
  }
  const nbTables = tables.filter((t) => withRows.find((s) => s.step === t.step && s.tool === "neighbors"));
  if (nbTables.length) {
    const seeds = filterIds(withRows.find((s) => s.tool === "neighbors")?.args?.node_id);
    const center = seeds.length === 1 ? nameOf(idx, seeds[0], "the subject") : "the starting entities";
    const counted = nbTables[0].columns.find((c) => c.key === "shared")?.label || "Supporting papers";
    return {
      kind: "bars",
      caption: nbTables.length > 1 ? `${counted} with ${center}, by ${nbTables.map((t) => t.columns[0].label.toLowerCase()).join(" and by ")}.` : `${counted} with ${center}.`,
      panels: nbTables.map((t) => ({
        title: nbTables.length > 1 ? `${t.columns[0].label}s` : undefined,
        dotKind: t.columns[0].label,
        unit: "int" as const,
        items: t.rows.slice(0, 10).map((r) => ({ name: str(r.name), value: num(r.shared) || 0 })),
      })),
    };
  }
  if (last.tool === "aggregate") {
    const t = tables.find((x) => x.step === last.step);
    if (t) return { kind: "bars", caption: "Papers per group.", panels: [{ unit: "int", items: t.rows.slice(0, 12).map((r) => ({ name: str(r.name), value: num(r.papers) || 0 })) }] };
  }
  if (last.tool === "community_report" || last.tool === "local_search")
    return { kind: "none", reason: "This answer was written from community summaries and descriptions, not from one table of numbers, so there is no chart. The Papers tab lists the sources." };
  return { kind: "none", reason: "This result has no numbers to chart. The Table tab shows every row." };
}

/** One bar per ranked entry, in the ranking's own order and unit. */
function rankingChart(step: TraceStep, idx: Map<string, NamedEntity>): ChartSpec {
  const metric = str(step.metric) || "paper_count";
  const unit = METRIC_FORMAT[metric] || "score";
  const label = step.metric_label || METRIC_WORD[metric] || metric;
  const shown = step.rows.slice(0, 15);
  const context = step.context_rows || [];
  const bar = (r: Row, muted: boolean) => ({
    id: rowId(r),
    name: rankedName(r),
    value: num(r[metric]) || 0,
    muted: muted || undefined,
    note: [
      muted ? "next in the ranking, not part of the answer" : "",
      metric === "share" && num(r.denominator) != null ? `${str(r.paper_count)} of ${str(r.denominator)} papers` : "",
      (metric === "lift" || metric === "rca" || metric === "ppr_score") && num(r.subject_papers) != null ? `${str(r.subject_papers)} of ${str(r.total_papers)} papers on the subject` : "",
    ].filter(Boolean).join(", ") || undefined,
  });
  const items = [...shown.map((r) => bar(r, false)), ...context.map((r) => bar(r, true))];
  // One bar compares nothing; the value is in the answer.
  if (items.length < 2) return { kind: "none", reason: `There is a single value here, stated in the answer: ${items[0]?.name}, ${formatCell(items[0]?.value, unit)}.` };
  const total = step.total_count ?? null;
  const count =
    step.result_kind === "comparison"
      ? "compared"
      : total != null && total > shown.length
        ? `${shown.length === 1 ? "the leader" : `the top ${shown.length}`} of ${total.toLocaleString("en")}`
        : `${shown.length} ${shown.length === 1 ? "entry" : "entries"}`;
  return {
    kind: "bars",
    caption: `${capital(label)}${scopeText(step.args?.filters, idx, str(step.args?.by))}: ${count}.${context.length ? " Outlined bars are the entries that come next, shown for comparison." : ""}`,
    panels: [{ unit, dotKind: kindColumn(step), items }],
  };
}

/** The most cited papers of a search; a list in any other order has nothing to compare. */
function paperChart(step: TraceStep, idx: Map<string, NamedEntity>): ChartSpec {
  const rows = step.rows.slice(0, 10);
  if (step.args?.sort === "recent" || rows.length < 2 || !rows.some((r) => num(r.in_citations)))
    return { kind: "none", reason: "This is a list of papers with no quantity to compare. The Table tab has every listed paper." };
  const total = step.total_count ?? step.rows.length;
  return {
    kind: "bars",
    caption: `Citations inside the corpus: the ${rows.length} most cited of ${total.toLocaleString("en")} matching papers${scopeText(step.args?.filters, idx)}.`,
    panels: [{ unit: "int", items: rows.map((r) => ({ id: str(r.id), name: str(r.title), value: num(r.in_citations) || 0, note: `${str(r.venue_id).replace(/^venue:/, "").toUpperCase()} ${str(r.year)}`.trim() })) }],
  };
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
  mode: "funnel" | "bowtie" | "fan" | "path" | "layered" | "candidates" | "evidence";
  width: number;
  height: number;
  nodes: GNode[];
  edges: GEdge[];
  caption: string;
  legend: Array<{ kind: string; label: string; ring?: boolean }>;
  steps: number;
  /** A path whose rows do not form one chain from the source to the target. */
  incomplete?: boolean;
  /** Set while a large first step shows only its strongest results. */
  capped?: { found: number; shown: number };
}

const MAX_SIDE = 18;
/** Most results of one large step drawn while the answer is still being worked out. */
const MAX_RUNNING = 30;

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

/** Facts about one link, from a step row or a subgraph edge. Nothing is invented. */
function edgeFacts(r: Record<string, unknown> | undefined, fallbackFrom: string, fallbackTo: string): EdgeFacts {
  const relation = str(r?.relation) || null;
  if (edgeKind(relation) !== "graph") return { relation };
  const id = str(r!.edge_id) || null;
  return {
    relation,
    graphEdge: { id, from: str(r!.source_id ?? r!.source) || fallbackFrom, to: str(r!.target_id ?? r!.target) || fallbackTo, evidenceKind: str(r!.evidence_kind) || null },
  };
}

/** The link between two nodes in the answer's subgraph (the step rows stop at 50; this does not). */
function subgraphLink(subgraph: SubgraphData | null | undefined, a: string, b: string) {
  return subgraph?.edges.find((e) => (e.source === a && e.target === b) || (e.source === b && e.target === a)) as Record<string, unknown> | undefined;
}

/** The usual short form of a name. The canvas cuts it to the room there is, with the rest on focus. */
function short(name: string, label: string): string {
  return label === "Organization" ? shortOrg(name) : name;
}

/**
 * The path step's rows in walking order from `sourceId` to `targetId`. Rows keep the direction
 * the graph stores, so links are followed either way. Null unless every row is used exactly once
 * in one chain without a repeated node.
 */
export function orderPath(rows: Row[], sourceId: string, targetId: string): { ids: string[]; rows: Row[] } | null {
  if (!sourceId || !targetId) return null;
  const ids = [sourceId];
  const ordered: Row[] = [];
  const left = new Set(rows);
  let at = sourceId;
  while (at !== targetId) {
    const here = [...left].filter((r) => str(r.source) === at || str(r.target) === at);
    // No way on, or a fork: the order would be a guess.
    if (here.length !== 1) return null;
    const row = here[0];
    at = str(row.source) === at ? str(row.target) : str(row.source);
    if (!at || ids.includes(at)) return null;
    left.delete(row);
    ids.push(at);
    ordered.push(row);
  }
  return left.size ? null : { ids, rows: ordered };
}

/** The steps whose results are the answer: those that worked and fed no later working step. */
export function answerSteps(steps: TraceStep[]): TraceStep[] {
  const worked = steps.filter((s) => s.rows?.length && !s.empty && (s.status ?? "ok") === "ok");
  const used = new Set(worked.flatMap((s) => s.depends_on || []));
  const finals = worked.filter((s) => !used.has(s.step) && s.result_kind !== "entity");
  return finals.length ? finals : worked.slice(-1);
}

const MAX_EVIDENCE_EDGES = 90;

/**
 * What shows why a result holds, laid out by each node's role: what the question is about, the
 * ranked or listed answer, and the researchers and papers behind it. Nodes and links are only
 * those the server sent; links counted by the query are drawn as such.
 */
function evidenceGraph(finals: TraceStep[], subgraph: SubgraphData, idx: Map<string, NamedEntity>): GraphModel | null {
  const current = new Set(finals.map((s) => s.step));
  const kept = subgraph.nodes.filter((n) => n.role && (n.role === "anchor" || current.has(n.role_step ?? n.hop ?? 0)));
  const results = kept.filter((n) => n.role === "result");
  if (!results.length) return null;
  const answer = finals[finals.length - 1];
  const papers = results.every((n) => n.label === "Paper");
  const metric = str(answer.metric);
  const format = METRIC_FORMAT[metric] || "score";
  const metricLabel = str(answer.metric_label) || METRIC_WORD[metric] || "";
  const columnOf = (role: string) =>
    papers
      ? ({ anchor: 0, connector: 1, result: 2, comparison: 2, evidence: 2 } as Record<string, number>)[role]
      : ({ anchor: 0, result: 1, comparison: 1, connector: 2, evidence: 3 } as Record<string, number>)[role];
  const order: Record<string, number> = { anchor: 0, result: 1, comparison: 2, connector: 3, evidence: 4 };
  kept.sort((a, b) => order[a.role!] - order[b.role!] || (a.rank ?? 1e9) - (b.rank ?? 1e9) || (b.value ?? 0) - (a.value ?? 0));
  const largest = Math.max(1e-9, ...kept.filter((n) => n.role === "result" || n.role === "comparison").map((n) => num(n.value) || 0));
  const comparing = kept.some((n) => n.role === "comparison");
  const nodes: GNode[] = kept.map((n) => {
    const role = n.role!;
    const label = n.label || kindFromId(n.id) || "Entity";
    const name = displayName(n.name || nameOf(idx, n.id, "Unnamed"), label);
    const ranked = (role === "result" || role === "comparison") && !papers;
    const value = ranked && num(n.value) != null ? formatCell(n.value, format) : undefined;
    const meaning = ranked
      ? `${n.rank != null ? `rank ${n.rank}, ` : ""}${metricLabel.toLowerCase()} ${value ?? "not available"}${role === "comparison" ? " (next in the ranking, not part of the answer)" : ""}`
      : role === "evidence"
        ? "a paper behind the count"
        : role === "connector"
          ? "links the answer to its papers"
          : undefined;
    return {
      id: n.id,
      name,
      short: short(name, label),
      label,
      x: 0,
      y: 0,
      r: role === "anchor" ? 12 : ranked ? 5 + 7 * Math.sqrt(Math.max(0, num(n.value) || 0) / largest) : role === "result" ? 5.5 : 4.5,
      reveal: 1,
      touched: 1,
      column: columnOf(role),
      strong: role === "anchor" || (role === "result" && results.length === 1),
      highlight: comparing && role === "result" ? true : undefined,
      context: role === "comparison" || undefined,
      value,
      meaning,
    };
  });
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const roleOf = new Map(kept.map((n) => [n.id, n.role!]));
  const entry = (id: string) => ["result", "comparison"].includes(roleOf.get(id) || "");
  const links = subgraph.edges.filter((e) => {
    if (!byId.has(e.source) || !byId.has(e.target)) return false;
    // Ties among the ranked entries say nothing about a ranking; a comparison keeps them.
    const amongEntries = entry(e.source) && entry(e.target) && (e.relation === "COLLABORATED_WITH" || e.relation === "COAUTHORED_WITH");
    return !(amongEntries && !papers && answer.result_kind !== "comparison");
  });
  const weightOf = (e: (typeof links)[number]) => (e.kind === "computed" ? 0 : entry(e.source) || entry(e.target) || roleOf.get(e.source) === "anchor" || roleOf.get(e.target) === "anchor" ? 1 : 2);
  const drawn = [...links].sort((a, b) => weightOf(a) - weightOf(b)).slice(0, MAX_EVIDENCE_EDGES);
  const edges: GEdge[] = drawn.map((e, i) => {
    const a = byId.get(e.source)!;
    const b = byId.get(e.target)!;
    const relation = e.relation || null;
    const count = e.support_count;
    const title =
      e.kind === "computed"
        ? `${a.name} and ${b.name}: ${count ?? "?"} matching papers (counted by this query, not a stored relationship)`
        : `${a.name} ${RELATION_WORD[relation || ""] || "is linked to"} ${b.name}${count != null && relation !== "AUTHORED" ? ` (${count} supporting ${count === 1 ? "paper" : "papers"})` : ""}`;
    return { id: e.edge_id || `v${i}`, source: a, target: b, weight: count || 1, reveal: 1, title, accent: e.kind === "computed", ...edgeFacts(e as unknown as Record<string, unknown>, e.source, e.target) };
  });

  const leader = nodes.find((n) => roleOf.get(n.id) === "result");
  const parts: string[] = [];
  if (papers) {
    const total = answer.total_count ?? results.length;
    parts.push(total > results.length ? `${results.length} of ${total.toLocaleString("en")} matching papers.` : `The ${results.length} matching ${results.length === 1 ? "paper" : "papers"}.`);
  } else {
    const larger = ["paper_count", "citations"].includes(metric) ? "for more" : "for a higher";
    const measured = metric === "paper_count" ? "papers" : metric === "citations" ? "citations" : metricLabel.toLowerCase();
    parts.push(`${results.length === 1 ? "The ringed or leading entry is the answer" : `The ${results.length} entries of the answer`}${measured ? `; larger dots ${larger} ${measured}` : ""}.`);
    if (comparing) parts.push("Entries without a ring come next in the ranking and are not part of the answer.");
    if (nodes.some((n) => roleOf.get(n.id) === "evidence") && leader)
      parts.push(`Researchers and a few papers show what stands behind ${answer.result_kind === "comparison" ? "each side" : leader.name}; they are examples, not every paper counted.`);
  }
  if (edges.some((e) => edgeKind(e.relation) === "computed")) parts.push("Dashed coloured links are counts made by this query.");
  if (links.length > drawn.length) parts.push(`${links.length - drawn.length} further links are not drawn.`);
  const kinds = [...new Set(nodes.map((n) => n.label))].map((k) => ({ kind: k, label: k }));
  return {
    mode: "evidence",
    width: 600,
    height: Math.max(360, nodes.length * 20),
    nodes,
    edges,
    steps: 1,
    caption: parts.join(" "),
    legend: comparing ? [...kinds, { kind: "ring", label: "Ringed: in the answer", ring: true }] : kinds,
  };
}

export function buildGraph(
  steps: TraceStep[],
  linked: LinkedEntity[],
  subgraph: SubgraphData | null | undefined,
  idx: Map<string, NamedEntity>,
  running = false,
): GraphModel | null {
  const finals = answerSteps(steps);
  const answer = finals[finals.length - 1];
  const sg = steps.find((s) => s.tool === "aggregate" && (isGrowth(s) || (!s.result_kind && s.args?.by === "organization_year")) && s.rows?.length);
  // A neighbourhood of one entity has a centre to draw around.
  const allNb = steps.filter((s) => s.tool === "neighbors" && s.rows?.length);
  const nb = allNb.filter((s) => filterIds(s.args?.node_id).length <= 1 && !s.args?.node_id_count);
  const pathStep = steps.find((s) => s.tool === "path" && s.rows?.length);
  const rankStep = steps.find((s) => s.tool === "rank" && s.rows?.length && s.args?.scope);

  const grew = nb.length > 0 && !!sg && sg.metric !== "count_delta_per_year";
  if (!grew && answer && ["ranking", "comparison", "series", "paper_list"].includes(answer.result_kind || "") && subgraph?.nodes?.length) {
    const evidence = evidenceGraph(finals, subgraph, idx);
    if (evidence) return evidence;
  }

  /* Funnel: collaborators of X, the ones that grew ringed and linked to the subject. */
  if (grew && sg && answer?.result_kind !== "path") {
    const W = 600;
    const H = 560;
    const centerId = str(nb[0].args?.node_id);
    const subjId = Object.entries((sg.args?.filters || {}) as Record<string, any>).find(([k]) => /_id$/.test(k))?.[1] as string | undefined;
    const postKey = `post_gt_${cutoffOf(sg.args)}_subject_papers`;
    const growRows = [...sg.rows].sort((a, b) => (num(b.share_delta) || 0) - (num(a.share_delta) || 0)).slice(0, MAX_SIDE);
    const growIds = new Set(growRows.map((r) => str(r.entity_id)));
    const nRows = neighborRows(nb[0], idx);
    const supportOf = new Map(nRows.map((r) => [str(r._id), num(r.support_count) || 1]));
    const restRows = nRows.filter((r) => !growIds.has(str(r._id))).slice(0, 20);
    const center: GNode = { id: centerId, name: nameOf(idx, centerId, "Start"), short: "", label: idx.get(centerId)?.label || "Organization", x: 140, y: H / 2, r: 14, reveal: 0, touched: 2, column: 0, strong: true };
    const rowOf = new Map(nRows.map((r) => [str(r._id), r]));
    const linkTo = (id: string) => edgeFacts(rowOf.get(id) || subgraphLink(subgraph, centerId, id), centerId, id);
    center.short = short(center.name, center.label);
    const nodes: GNode[] = [center];
    const edges: GEdge[] = [];
    const maxDelta = Math.max(...growRows.map((r) => num(r.share_delta) || 0), 0.0001);
    growRows.forEach((r, i) => {
      const id = str(r.entity_id);
      const name = orgName(str(r.entity_name));
      const d = num(r.share_delta) || 0;
      const n: GNode = {
        id,
        name,
        short: short(name, "Organization"),
        label: "Organization",
        x: 452,
        y: growRows.length > 1 ? 28 + (i * (H - 56)) / (growRows.length - 1) : H / 2,
        r: 5 + 5 * Math.sqrt(d / maxDelta),
        reveal: 1,
        touched: 2,
        column: 2,
        highlight: true,
        value: `${d >= 0 ? "+" : "−"}${Math.abs(d * 100).toFixed(1)}`,
        meaning: `share ${d < 0 ? "down" : "up"} ${Math.abs(d * 100).toFixed(1)} points`,
      };
      nodes.push(n);
      edges.push({ id: `${centerId}-${id}`, source: center, target: n, weight: supportOf.get(id) || 1, reveal: 1, title: `${center.name} and ${name}`, ...linkTo(id) });
    });
    restRows.forEach((r, i) => {
      const n: GNode = {
        id: str(r._id),
        name: str(r._name),
        short: short(str(r._name), "Organization"),
        label: "Organization",
        x: 215 + (i % 3) * 16 + ((i * 37) % 9),
        y: 30 + (i * (H - 60)) / Math.max(1, restRows.length - 1),
        r: 3.5,
        reveal: 1,
        touched: 1,
        column: 1,
      };
      nodes.push(n);
      edges.push({ id: `${centerId}-${n.id}`, source: center, target: n, weight: num(r.support_count) || 1, reveal: 1, title: `${center.name} and ${n.name}: ${num(r.support_count) || 0} shared papers`, ...linkTo(n.id) });
    });
    if (subjId) {
      const sname = nameOf(idx, subjId, "Subject");
      const s: GNode = { id: subjId, name: sname, short: sname, label: idx.get(subjId)?.label || kindFromId(subjId) || "Method", x: 572, y: H / 2, r: 14, reveal: 2, touched: 2, column: 3, strong: true };
      nodes.push(s);
      growRows.forEach((r) => {
        const n = nodes.find((x) => x.id === str(r.entity_id))!;
        edges.push({ id: `${n.id}-${subjId}`, source: n, target: s, weight: num(r[postKey]) || num(r.post_subject_papers) || 1, reveal: 2, accent: true, title: `${n.name}: ${str(r.post_papers)} papers after`, relation: null });
      });
    }
    const subjWord = subjId ? nameOf(idx, subjId, "the subject").toLowerCase() : "the subject";
    return {
      mode: "funnel",
      width: W,
      height: H,
      nodes,
      edges,
      steps: 2,
      caption: `${center.name} and its strongest collaborators. ${
        (sg.total_count ?? 0) > growRows.length
          ? `Of ${sg.total_count} that grew their share of ${subjWord} papers, the ${growRows.length} with the largest rise are ringed`
          : `The ${growRows.length} that grew their share of ${subjWord} papers are ringed`
      } and linked to the subject.`,
      legend: [
        { kind: center.label, label: center.label },
        ...(subjId ? [{ kind: idx.get(subjId)?.label || "Method", label: idx.get(subjId)?.label || "Method" }] : []),
        { kind: "ring", label: "Share grew", ring: true },
      ],
    };
  }

  /* Bow tie / fan: one subject in the middle, neighbours by kind on each side. */
  if (nb.length && !(pathStep && answer?.result_kind === "path")) {
    const centerId = str(nb[0].args?.node_id) || str(nb[0].rows[0]?.center_id);
    const groups = new Map<string, Row[]>();
    nb.forEach((s) => {
      const rows = neighborRows(s, idx);
      for (const r of rows) {
        const lab = str(r.neighbor_label) || idx.get(str(r._id))?.label || ((s.args?.filters || {}) as any).target_labels?.[0] || "Entity";
        if (!groups.has(lab)) groups.set(lab, []);
        const g = groups.get(lab)!;
        if (!g.find((x) => x._id === r._id)) g.push({ ...r, _step: s.step });
      }
    });
    // A single large step shows more of itself while the answer is still being worked out.
    const side = running && groups.size === 1 ? MAX_RUNNING : MAX_SIDE;
    const cols = [...groups.entries()].slice(0, 2).map(([lab, rows]) => [lab, rows.slice(0, side)] as const);
    const found = nb[nb.length - 1].row_count ?? nb[nb.length - 1].rows.length;
    const shownCount = cols.reduce((a, [, r]) => a + r.length, 0);
    const ranked = side === MAX_RUNNING && cols.length === 1 && shownCount > MAX_SIDE;
    const W = 600;
    const maxLen = Math.max(...cols.map(([, r]) => r.length));
    const two = cols.length === 2;
    const H = Math.max(360, maxLen * 27 + (two ? 84 : 40));
    const centerLabel = idx.get(centerId)?.label || kindFromId(centerId) || "Method";
    const center: GNode = { id: centerId, name: nameOf(idx, centerId, "Subject"), short: "", label: centerLabel, x: two ? W / 2 : 155, y: H / 2, r: 13, reveal: 0, touched: nb.length, column: two ? 1 : 0, strong: true };
    center.short = short(center.name, centerLabel);
    const nodes: GNode[] = [center];
    const edges: GEdge[] = [];
    const maxW = Math.max(1, ...cols.flatMap(([, r]) => r.map((x) => num(x.support_count) || 1)));
    const stepOrder = nb.map((s) => s.step);
    cols.forEach(([lab, rows], k) => {
      const x = two ? (k ? 402 : 198) : 340;
      const half = Math.ceil(rows.length / 2);
      rows.forEach((r, i) => {
        const rawY = H / 2 + (i - (rows.length - 1) / 2) * 27;
        const y = two ? rawY + (i < half ? -24 : 24) : rawY;
        const n: GNode = {
          id: str(r._id),
          name: str(r._name),
          short: short(str(r._name), lab),
          label: lab,
          x,
          y,
          r: 4.5 + 2.5 * Math.sqrt((num(r.support_count) || 1) / maxW),
          reveal: Math.max(1, stepOrder.indexOf(num(r._step) || nb[0].step) + 1),
          touched: Math.max(1, stepOrder.indexOf(num(r._step) || nb[0].step) + 1),
          column: two ? (k ? 2 : 0) : ranked ? 1 + (i >= Math.ceil(rows.length / 2) ? 1 : 0) : 1,
        };
        const left = two && k === 0;
        nodes.push(n);
        const counted = num(r.support_count);
        edges.push({ id: `${centerId}-${n.id}`, source: center, target: n, weight: counted || 1, reveal: n.reveal, title: `${center.name} and ${n.name}${counted != null ? `: ${counted} ${supportWord(str(r.relation)).toLowerCase()}` : ""}`, ...edgeFacts(r, centerId, n.id) });
      });
    });
    const kinds = cols.map(([lab]) => LABEL_PLURAL[lab] || "entities");
    const relations = new Set(cols.flatMap(([, r]) => r.map((x) => str(x.relation))));
    const thickness = relations.size === 1 ? supportWord([...relations][0]).toLowerCase() : "supporting papers";
    const all = nb.reduce((a, s) => a + (s.total_count ?? 0), 0);
    const cut = all > shownCount ? ` The ${shownCount} most strongly supported of ${all.toLocaleString("en")} are drawn.` : "";
    return {
      mode: two ? "bowtie" : "fan",
      width: W,
      height: H,
      nodes,
      edges,
      steps: nb.length,
      capped: running && found > shownCount ? { found, shown: shownCount } : undefined,
      caption: `${center.name} and the ${kinds.join(" and ")} linked to it. Thicker lines mean more ${thickness}.${cut}`,
      legend: [{ kind: centerLabel, label: centerLabel }, ...cols.map(([lab]) => ({ kind: lab, label: lab }))],
    };
  }

  /* Fan for a ranking scoped to a subject: the subject on the left, ranked groups on the right. */
  if (rankStep) {
    const W = 600;
    const rows = rankStep.rows.slice(0, 15);
    const H = Math.max(360, rows.length * 30 + 40);
    const sid = str(rankStep.args?.scope);
    const center: GNode = { id: sid, name: nameOf(idx, sid, "Subject"), short: "", label: idx.get(sid)?.label || kindFromId(sid) || "Topic", x: 155, y: H / 2, r: 13, reveal: 0, touched: 1, column: 0, strong: true };
    center.short = short(center.name, center.label);
    const nodes: GNode[] = [center];
    const edges: GEdge[] = [];
    const max = Math.max(...rows.map((r) => num(r.lift) || num(r.score) || 0), 0.0001);
    rows.forEach((r, i) => {
      const v = num(r.lift) ?? num(r.score) ?? 0;
      const name = displayName(str(r.name), str(r.label) || "Organization");
      const n: GNode = {
        id: str(r.id),
        name,
        short: short(name, "Organization"),
        label: str(r.label) || "Organization",
        x: 335,
        y: H / 2 + (i - (rows.length - 1) / 2) * 30,
        r: 4 + 6 * Math.sqrt(v / max),
        reveal: 1,
        touched: 1,
        column: 1,
        value: num(r.lift) != null ? `${v.toFixed(1)}×` : undefined,
      };
      nodes.push(n);
      edges.push({ id: `${sid}-${n.id}`, source: center, target: n, weight: num(r.subject_papers) || 1, reveal: 1, title: `${name}: ${num(r.subject_papers) ?? "?"} papers on the subject`, relation: null });
    });
    return {
      mode: "fan",
      width: W,
      height: H,
      nodes,
      edges,
      steps: 1,
      caption: rows.some((r) => num(r.lift) != null) ? `${center.name} and the groups most concentrated on it. Bigger dots mean stronger specialisation.` : `${center.name} and the groups ranked for it. Bigger dots mean a higher score.`,
      legend: [{ kind: center.label, label: center.label }, { kind: "Organization", label: "Organization" }],
    };
  }

  /* Path: a straight chain, in the order from the question's source to its target. */
  if (pathStep) {
    const sourceId = str(pathStep.args?.source_id);
    const targetId = str(pathStep.args?.target_id);
    const chain = orderPath(pathStep.rows, sourceId, targetId);
    // Without one clean chain, keep the nodes as the rows list them and say the walk is incomplete.
    const ids = chain ? chain.ids : [...new Set(pathStep.rows.flatMap((r) => [str(r.source), str(r.target)]))];
    const rows = chain ? chain.rows : pathStep.rows;
    const ends = new Set([sourceId, targetId]);
    const W = 600;
    const H = Math.max(200, ids.length * 70);
    const nodes: GNode[] = ids.map((id, i) => {
      const name = nameOf(idx, id, "Unnamed");
      const lab = idx.get(id)?.label || kindFromId(id) || "Entity";
      const end = ends.has(id);
      const n: GNode = { id, name, short: short(name, lab), label: lab, x: 200, y: 40 + i * ((H - 80) / Math.max(1, ids.length - 1)), r: end ? 12 : 8, reveal: id === sourceId ? 0 : 1, touched: 1, column: 0, strong: end };
      return n;
    });
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const edges: GEdge[] = rows.map((r, i) => ({
      id: `p${i}`,
      source: byId.get(str(r.source))!,
      target: byId.get(str(r.target))!,
      weight: num(r.support_count) || 1,
      reveal: 1,
      // The tooltip and the stored link keep the direction the graph stores.
      title: `${nameOf(idx, r.source)} ${RELATION_WORD[str(r.relation)] || "is linked to"} ${nameOf(idx, r.target)}`,
      ...edgeFacts(r, str(r.source), str(r.target)),
    }));
    const caption = chain
      ? `The shortest connection found, from ${byId.get(sourceId)!.name} to ${byId.get(targetId)!.name}, link by link.`
      : "Incomplete walk: these links do not form one chain between the two names, so the order shown is not a route.";
    return { mode: "path", width: W, height: H, nodes, edges, steps: 1, incomplete: !chain, caption, legend: [...new Set(nodes.map((n) => n.label))].map((k) => ({ kind: k, label: k })) };
  }

  /* Layered: whatever subgraph came back, by hop. */
  if (subgraph?.nodes?.length) {
    const sgNodes = subgraph.nodes.filter((n) => !String(n.id).startsWith("paper:")).slice(0, 24);
    const papers = subgraph.nodes.filter((n) => String(n.id).startsWith("paper:")).slice(0, 8);
    const all = [...sgNodes, ...papers];
    if (all.length < 2) return null;
    const linkedIds = new Set(linked.map((l) => l.id).filter(Boolean) as string[]);
    const layer = (n: (typeof all)[number]) => (linkedIds.has(n.id) ? 0 : String(n.id).startsWith("paper:") ? 2 : 1);
    const cols = [0, 1, 2].map((h) => all.filter((n) => layer(n) === h));
    const W = 600;
    const H = Math.max(320, Math.max(...cols.map((c) => c.length)) * 28 + 40);
    const xs = [150, 325, 480];
    const nodes: GNode[] = [];
    cols.forEach((col, h) =>
      col.forEach((n, i) => {
        const lab = n.label || kindFromId(n.id) || "Entity";
        const name = displayName(n.name || nameOf(idx, n.id, "Unnamed"), lab);
        const g: GNode = { id: n.id, name, short: short(name, lab), label: lab, x: xs[h], y: H / 2 + (i - (col.length - 1) / 2) * 28, r: h === 0 ? 11 : 5.5, reveal: h === 0 ? 0 : 1, touched: (n as { hop?: number }).hop || 1, column: h, strong: h === 0 };
        nodes.push(g);
      }),
    );
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const edges: GEdge[] = subgraph.edges
      .filter((e) => byId.has(e.source) && byId.has(e.target))
      .slice(0, 60)
      .map((e, i) => ({ id: `e${i}`, source: byId.get(e.source)!, target: byId.get(e.target)!, weight: e.support_count || 1, reveal: 1, title: `${byId.get(e.source)!.name} ${RELATION_WORD[e.relation || ""] || "is linked to"} ${byId.get(e.target)!.name}`, ...edgeFacts(e as unknown as Record<string, unknown>, e.source, e.target) }));
    return { mode: "layered", width: W, height: H, nodes, edges, steps: 1, caption: "The part of the graph the answer was read from.", legend: [...new Set(nodes.map((n) => n.label))].map((k) => ({ kind: k, label: k })) };
  }
  return null;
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
export function graphEmptyText(t: Pick<AskTurnLike, "mode" | "status" | "steps" | "result">): string {
  if (t.status === "running") return "The graph appears here when a step returns entities that are linked.";
  const outcome = t.result?.outcome;
  if (outcome === "unsupported" && !t.steps.length) return "No query was run for this question, so there is nothing to draw.";
  if (outcome === "not_found") return "A name in the question matches nothing in the graph, so there is nothing to draw.";
  if (outcome === "empty") return "No records matched, so there is nothing to draw.";
  if (outcome === "error") return "The query failed, so there is nothing to draw.";
  const kinds = new Set(answerSteps(t.steps).map((s) => s.result_kind || s.tool));
  if (t.mode === "global" || t.steps.some((s) => s.tool === "community_report"))
    return "This answer was written from summaries of research communities, so there is no walk through the graph to draw. The Papers tab lists the sources.";
  if (kinds.has("trend")) return "A trend is a share of papers over time, with no links between entities to draw. The Chart tab shows it.";
  if (kinds.has("series")) return "Counts by year have no links between entities to draw. The Chart and Table tabs show them.";
  if (!t.steps.length) return "No graph for this answer.";
  return "These results came with no links between entities to draw. The Table tab lists them.";
}

/* ---------------------------------------------------------------------------------------- */
/* Shared turn presentation + walk-to-canvas conversion                                      */
/* ---------------------------------------------------------------------------------------- */

export interface PlainStep {
  key: string;
  title: string;
  result?: string;
  state: "done" | "active" | "pending" | "error";
  stepNumber?: number;
}

export interface AskTurnLike {
  id: string;
  question: string;
  /** The complete question a follow-up was read as. */
  readAs?: string;
  mode: AskGraphMode;
  status: "running" | "done" | "error" | "ambiguous";
  stage: string | null;
  parsed: Record<string, unknown> | null;
  linked: LinkedEntity[];
  plan: Array<{ tool: string; args: Record<string, unknown>; purpose?: string }> | null;
  planArrived: boolean;
  steps: TraceStep[];
  subgraph: SubgraphData | null;
  answer: string;
  evidence: AskCitationsEvent;
  result: AskResult | null;
}

export interface TurnPresentation {
  plainSteps: PlainStep[];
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
    footnotes: Footnote[];
    resultPaperIds: string[];
    citedPaperIds: string[];
    targets: Record<number, string[]>;
  };
}

export function buildTurnModel(t: AskTurnLike): TurnPresentation {
  const idx = buildNameIndex(t.linked, t.steps, t.subgraph);
  const planned = t.plan?.length
    ? t.plan.map((p, i) => ({ tool: p.tool, args: p.args || {}, step: i + 1 }))
    : t.steps.map((s) => ({ tool: s.tool, args: s.args || {}, step: s.step }));
  const plainSteps: PlainStep[] = [];
  const understood = t.planArrived || t.steps.length > 0 || t.status !== "running";
  plainSteps.push({
    key: "read",
    title: "Read the question and find the names it mentions",
    result: understood ? recognisedText(t.linked, t.parsed) : undefined,
    state: understood ? "done" : "active",
  });
  let prevDone = understood;
  for (const p of planned) {
    const ex = t.steps.find((s) => s.step === p.step);
    const state: PlainStep["state"] = ex
      ? ex.error || ex.status === "error" || ex.status === "unsupported"
        ? "error"
        : "done"
      : prevDone && t.status === "running"
        ? "active"
        : "pending";
    plainSteps.push({
      key: `s${p.step}`,
      title: describeStep(p.tool, p.args, idx, t.mode),
      result: ex ? describeResult(ex, idx) : undefined,
      state,
      stepNumber: p.step,
    });
    prevDone = !!ex;
  }
  if (
    !planned.length &&
    t.status === "running" &&
    (t.stage === "global_map_reduce" || t.stage === "local_retrieve")
  ) {
    plainSteps.push({
      key: "retrieve",
      title:
        t.stage === "global_map_reduce"
          ? "Read the summaries of the research communities"
          : "Gather what the graph says about the subject",
      state: "active",
    });
    prevDone = false;
  }
  if (t.status !== "ambiguous") {
    const source = t.result?.answer_source;
    const passed = t.result?.faithfulness?.passed;
    // Results recorded before D046 do not say how they were written: the model wrote them.
    const checked = source === "results" ? true : source === "fallback" ? false : passed;
    plainSteps.push({
      key: "write",
      title:
        source === "results"
          ? "Write the answer from the query results"
          : source
            ? "Summarise the results and check the summary against them"
            : t.result
              ? "Write the answer and check every number against the results"
              : "Write the answer",
      result: t.result
        ? source === "results"
          ? "Names and numbers taken directly from the rows; no model wrote them"
          : source === "fallback"
            ? "The summary did not pass the checks, so the retrieved items are listed instead"
            : passed
              ? "All numbers and names matched"
              : "Some statements did not match the data"
        : undefined,
      state: t.result
        ? checked
          ? "done"
          : "error"
        : prevDone &&
            t.status === "running" &&
            (planned.length > 0 || t.steps.length > 0)
          ? "active"
          : t.status === "error"
            ? "error"
            : "pending",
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
      : buildGraph(t.steps, t.linked, t.subgraph, idx, t.status === "running");
  const chart = chooseChart(t.steps, tables, idx);
  const graphEmptyReason = graphEmptyText(t);
  return {
    plainSteps,
    executedCount: t.steps.length,
    blocks,
    follow: t.status === "done" ? followUps(t.readAs || t.question, t.linked, t.steps, t.result?.context) : [],
    evidence: {
      graph,
      graphEmptyReason,
      revealed: t.planArrived || t.steps.length ? t.steps.length : -1,
      done: t.status !== "running",
      chart,
      tables,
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
