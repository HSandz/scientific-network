/**
 * Explore's default view on the enriched graph: the most-used methods with their tasks and
 * datasets. Links count the papers that mention both ends; they are not graph predicates.
 */
import type { ExplorerFilters } from "../stores/useExplorerStore";
import type { GraphEdge, GraphNode, GraphViewResponse, GraphViewScope, OverviewResponse, ViewMode } from "../types/explorer";

export const OVERVIEW_PRESET = "subject_overview";
/** Ids Explore makes up for the overview's links; the database has no such edge. */
export const isOverviewEdge = (edgeId: string) => edgeId.startsWith("overview:");

/** Phones get six methods with one task each, so every name still fits. */
export const overviewSize = (width: number) =>
  width < 640 ? { methods: 6, tasks_per_method: 1 } : { methods: 12, tasks_per_method: 2 };

export const showsOverview = (s: {
  viewMode: ViewMode;
  graphVersionMode: "enriched" | "v4";
  filters: Pick<ExplorerFilters, "preset">;
  graphViewScope: Pick<GraphViewScope, "kind">;
}) =>
  s.viewMode === "heterogeneous" &&
  s.graphVersionMode === "enriched" &&
  s.filters.preset === OVERVIEW_PRESET &&
  s.graphViewScope.kind === "overview";

/** A small deterministic force layout, wider than it is tall like the canvas. */
export function layoutOverview(ids: string[], links: Array<{ source: string; target: string }>, tall = false) {
  // The weaker pull is along the longer side of the canvas.
  const [pullX, pullY] = tall ? [0.022, 0.006] : [0.007, 0.016];
  let seed = 7;
  const random = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const points = new Map(ids.map((id) => [id, { x: random() * 1000, y: random() * 1000, fx: 0, fy: 0 }]));
  const list = [...points.values()];
  const steps = 700;
  for (let i = 0; i < steps; i++) {
    const heat = 30 * (1 - i / steps) + 0.5;
    for (const p of list) {
      p.fx = (500 - p.x) * pullX;
      p.fy = (500 - p.y) * pullY;
    }
    for (const a of list)
      for (const b of list) {
        if (a === b) continue;
        const dx = a.x - b.x;
        const dy = a.y - b.y;
        const d2 = Math.max(100, dx * dx + dy * dy);
        a.fx += (dx / d2) * 9000;
        a.fy += (dy / d2) * 9000;
      }
    for (const link of links) {
      const a = points.get(link.source)!;
      const b = points.get(link.target)!;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const d = Math.hypot(dx, dy) || 1;
      const pull = (d - 120) * 0.03;
      a.fx += (dx / d) * pull;
      a.fy += (dy / d) * pull;
      b.fx -= (dx / d) * pull;
      b.fy -= (dy / d) * pull;
    }
    for (const p of list) {
      const force = Math.hypot(p.fx, p.fy) || 1;
      p.x += (p.fx / force) * Math.min(force, heat);
      p.y += (p.fy / force) * Math.min(force, heat);
    }
  }
  return new Map([...points].map(([id, p]) => [id, { x: p.x / 500 - 1, y: p.y / 500 - 1 }]));
}

export const overviewRadius = (label: string, papers: number) => (label === "Method" ? 6 + Math.sqrt(papers) / 2.2 : 5);
export const overviewLinkWidth = (shared: number) => Math.min(7, 0.4 + Math.sqrt(shared) * 0.75);

export function overviewToView(data: OverviewResponse, tall = false): GraphViewResponse {
  const at = layoutOverview(data.nodes.map((n) => n.id), data.links, tall);
  const name = new Map(data.nodes.map((n) => [n.id, n]));
  const degree = new Map<string, number>();
  for (const l of data.links) for (const id of [l.source, l.target]) degree.set(id, (degree.get(id) || 0) + 1);
  const nodes: GraphNode[] = data.nodes.map((n) => ({
    id: n.id,
    label: n.label,
    name: n.name,
    group: n.label,
    score: n.papers,
    displayed_degree: degree.get(n.id) || 0,
    displayed_strength: 0,
    ...at.get(n.id)!,
    properties: { overview_papers: n.papers },
  }));
  const edges: GraphEdge[] = data.links.map((l) => ({
    edge_id: `overview:${l.source}|${l.target}`,
    relation: "COOCCURS_IN_PAPERS",
    source: l.source,
    target: l.target,
    source_name: name.get(l.source)?.name,
    target_name: name.get(l.target)?.name,
    source_label: name.get(l.source)?.label,
    target_label: name.get(l.target)?.label,
    directed: false,
    symmetric: true,
    evidence_kind: "derived",
    evidence_ids: [],
    support_count: l.shared_papers,
    method_version: "display-aggregation",
    graph_version: data.graph_version,
    validation_status: "not a graph edge",
    properties: {},
  }));
  return {
    view: "heterogeneous",
    graph_mode: "enriched",
    supports_enriched: true,
    title: "Methods, tasks and datasets",
    description: data.link_meaning,
    relation: "COOCCURS_IN_PAPERS",
    directed: false,
    full_node_count: data.full_node_count,
    full_edge_count: data.full_edge_count,
    displayed_node_count: nodes.length,
    displayed_edge_count: edges.length,
    score_name: "papers",
    color_meaning: "entity type",
    metric_scope_note:
      `The ${data.thresholds.methods} most-used methods, up to ${data.thresholds.tasks_per_method} tasks and ${data.thresholds.datasets_per_method} dataset for each ` +
      `(at least ${data.thresholds.min_shared_subject} shared papers), and method pairs sharing at least ${data.thresholds.min_shared_methods}; only the largest connected part is shown. ` +
      `A line means papers that mention both. It is a count for this picture, not a link stored in the graph. ${data.evidence_note} Method circle size follows its paper count. Positions are illustrative.`,
    scientific_caveat: data.evidence_note,
    layout_seed: 7,
    applied_filters: {},
    available_communities: [],
    nodes,
    edges,
  };
}
