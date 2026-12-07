/**
 * The layered walk layout, in screen pixels: the question's entities on the left, intermediates
 * in the middle and results on the right. On a narrow canvas the same layers stack from top to
 * bottom and the canvas scrolls, so every node keeps its name.
 */
import type { GNode, GraphModel } from "./askModel";

export type LabelSide = "left" | "right" | "above" | "below";

export interface PlacedNode {
  x: number;
  y: number;
  r: number;
  side: LabelSide;
  /** Widest the name may be before it is cut with "…" (the full name is in the tooltip). */
  maxWidth: number;
}

export interface WalkLayout {
  width: number;
  /** Taller than the canvas when the rows need it. */
  height: number;
  stacked: boolean;
  nodes: Map<string, PlacedNode>;
  bends: Map<string, number>;
}

/** Below this width the layers stack. */
export const STACK_BELOW = 520;
const ROW_MIN = 19;
const ROW_MAX = 46;
const TOP = 34;
const BOTTOM = 56;
/** Widest a name set under its dot may be. */
const BELOW_WIDTH = 108;
/** Room the status line and key take over the foot of the canvas. */
const FOOT = 12;

interface Column {
  /** Position across the free width, 0 to 1. */
  at: number;
  side: LabelSide;
  nodes: GNode[];
}

const radius = (n: GNode) => Math.max(3.5, Math.min(14, n.r));

function columnsFor(model: GraphModel, free: number): Column[] {
  const used = [...new Set(model.nodes.map((n) => n.column))].sort((a, b) => a - b);
  const of = (c: number) => model.nodes.filter((n) => n.column === c);
  const make = (specs: Array<[number, LabelSide]>) => used.map((c, i) => ({ at: specs[i]?.[0] ?? 0.5, side: specs[i]?.[1] ?? ("right" as LabelSide), nodes: of(c) }));
  switch (model.mode) {
    case "path":
      if (model.layout === "path") {
        return make(used.map((_, i) => [0.1 + 0.74 * i / Math.max(1, used.length - 1), "below"]));
      }
      return make([[0.3, "right"]]);
    case "candidates":
      return used.map((c, i) => ({ at: used.length === 1 ? 0.25 : 0.08 + (i * 0.84) / used.length, side: "right", nodes: of(c) }));
    default: {
      // The columns present say which roles there are; the ranked entries get the most room.
      const spec: Array<[number, LabelSide]> =
        used.length >= 4
          ? [[0.15, "left"], [0.24, "right"], [0.57, "right"], [0.8, "right"]]
          : used.length === 3
            ? used[0] === 0
              ? [[0.17, "left"], [0.31, "right"], [0.66, "right"]]
              : [[0.07, "right"], [0.45, "right"], [0.73, "right"]]
            : used.length === 2
              ? used[0] === 0
                ? [[0.24, "left"], [0.44, "right"]]
                : [[0.09, "right"], [0.52, "right"]]
              : [[0.2, "right"]];
      return make(spec);
    }
  }
}

function layoutStacked(model: GraphModel, width: number): WalkLayout {
  const nodes = new Map<string, PlacedNode>();
  const columns = [...new Set(model.nodes.map((n) => n.column))].sort((a, b) => a - b);
  let y = 22;
  for (const c of columns) {
    const group = model.nodes.filter((n) => n.column === c);
    const root = group.length === 1 && group[0].strong;
    for (const n of group) {
      const x = model.layout === "path" ? 25 + 20 * (c % 2) : root ? 22 : 40;
      nodes.set(n.id, { x, y, r: Math.min(radius(n), root ? 11 : 7), side: "right", maxWidth: width - x - 26 });
      // On a path the links are the answer, so each needs room to be seen.
      y += model.mode === "path" ? 52 : root ? 34 : 26;
    }
    y += 10;
  }
  const height = y + BOTTOM;
  return { width, height, stacked: true, nodes, bends: routeEdges(model, nodes, width, height) };
}

export function layoutWalk(model: GraphModel, width: number, viewHeight: number, rightInset = 0): WalkLayout {
  const free = Math.max(0, width - rightInset);
  if (model.layout === "radial" || model.layout === "force") {
    return layoutNetwork(model, width, free, viewHeight);
  }
  if (free < STACK_BELOW) return layoutStacked(model, width);
  const columns = columnsFor(model, free);
  const rowGaps = columns.map(({ nodes }) => nodes.slice(1).map((node, i) =>
    Math.max(ROW_MIN, radius(node) + radius(nodes[i]) + 6)));
  const minimumSpans = rowGaps.map((gaps) => gaps.reduce((total, gap) => total + gap, 0));
  const height = Math.max(viewHeight, TOP + Math.max(0, ...minimumSpans) + BOTTOM + FOOT);
  const middle = TOP + (height - TOP - BOTTOM - FOOT) / 2;
  const nodes = new Map<string, PlacedNode>();
  columns.forEach((col, i) => {
    const x = Math.round(col.at * free);
    const span = Math.min(height - TOP - BOTTOM - FOOT, (col.nodes.length - 1) * ROW_MAX);
    const next = columns[i + 1];
    const extraGap = rowGaps[i].length ? (span - minimumSpans[i]) / rowGaps[i].length : 0;
    let y = middle - span / 2;
    col.nodes.forEach((n, k) => {
      const r = radius(n);
      let maxWidth: number;
      if (col.side === "left") maxWidth = x - r - 14;
      else if (col.side === "right") {
        // Up to the next column's dots, or its left-hand names.
        const edge = next ? next.at * free - (next.side === "below" ? BELOW_WIDTH / 2 + 8 : 16) : free - 8;
        maxWidth = edge - x - r - 8;
      } else maxWidth = Math.min(col.side === "below" ? BELOW_WIDTH : 180, 2 * Math.min(x, free - x) - 8);
      nodes.set(n.id, { x, y, r, side: col.side, maxWidth: Math.max(40, Math.floor(maxWidth)) });
      y += (rowGaps[i][k] ?? 0) + extraGap;
    });
  });
  return { width, height, stacked: false, nodes, bends: routeEdges(model, nodes, free, height) };
}

function layoutNetwork(model: GraphModel, width: number, free: number, viewHeight: number): WalkLayout {
  const height = Math.max(viewHeight, 220, model.nodes.length * (free < STACK_BELOW ? 24 : 19));
  const center = { x: free / 2, y: (height + TOP - BOTTOM) / 2 };
  const labelMargin = model.nodes.length > 12 ? Math.min(free * 0.2, 146) : Math.min(free * 0.29, 170);
  const horizontal = Math.max(24, free / 2 - labelMargin);
  const vertical = Math.max(28, (height - TOP - BOTTOM) / 2);
  const root = model.nodes.find((node) => node.strong);
  const radial = model.layout === "radial";
  const positions = new Map<string, { x: number; y: number }>();
  const rings = radial
    ? [model.nodes.filter((n) => n !== root && n.label !== "Paper"), model.nodes.filter((n) => n !== root && n.label === "Paper")]
    : [model.nodes];
  rings.forEach((ring, level) => ring.forEach((node, index) => {
    const angle = (index + 0.31 + 0.19 * level) * 2 * Math.PI / ring.length;
    const scale = radial && level === 0 && rings[1].length ? 0.69 : 1;
    positions.set(node.id, {
      x: center.x + horizontal * Math.cos(angle) * scale,
      y: center.y + vertical * Math.sin(angle) * scale,
    });
  }));
  if (radial && root) positions.set(root.id, center);

  const pinned = new Set(model.nodes.filter((node) => node.strong).map((node) => node.id));
  if (!radial) {
    const entries = [...positions.entries()];
    const distance = Math.max(30, Math.min(130, Math.sqrt(free * height / Math.max(1, entries.length)) / 1.8));
    for (let frame = 0; frame < 45; frame++) {
      const offset = new Map(entries.map(([id]) => [id, { x: 0, y: 0 }]));
      const push = (a: string, b: string, force: (d: number) => number) => {
        const first = positions.get(a)!;
        const second = positions.get(b)!;
        const dx = second.x - first.x;
        const dy = second.y - first.y;
        const length = Math.max(1, Math.hypot(dx, dy));
        const k = force(length) / length;
        const start = offset.get(a)!;
        const end = offset.get(b)!;
        start.x += dx * k;
        start.y += dy * k;
        end.x -= dx * k;
        end.y -= dy * k;
      };
      entries.forEach(([a], i) => entries.slice(i + 1).forEach(([b]) => push(a, b, (d) => -(distance ** 2) / d)));
      model.edges.forEach((edge) => push(edge.source.id, edge.target.id, (d) => (d - distance) * 2));
      const maxStep = 12 * (1 - frame / 45);
      for (const [id, point] of entries) {
        if (pinned.has(id)) continue;
        const force = offset.get(id)!;
        const limit = Math.max(1, Math.hypot(force.x, force.y) / maxStep);
        point.x = Math.max(center.x - horizontal, Math.min(center.x + horizontal, point.x + force.x / limit));
        point.y = Math.max(center.y - vertical, Math.min(center.y + vertical, point.y + force.y / limit));
      }
    }

  }
  // The force simulation can squeeze dots against a boundary. Resolve actual circle
  // collisions, leaving pinned anchors and their nearby labels where users expect them.
  const clamp = (point: Point) => {
    point.x = Math.max(center.x - horizontal, Math.min(center.x + horizontal, point.x));
    point.y = Math.max(center.y - vertical, Math.min(center.y + vertical, point.y));
  };
  for (let pass = 0; pass < model.nodes.length; pass++) {
    let separated = false;
    model.nodes.forEach((first, i) => {
      const a = positions.get(first.id)!;
      for (const second of model.nodes.slice(i + 1)) {
        const b = positions.get(second.id)!;
        const movableA = !pinned.has(first.id);
        const movableB = !pinned.has(second.id);
        if (!movableA && !movableB) continue;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const length = Math.hypot(dx, dy);
        const needed = radius(first) + radius(second) + 6 - length;
        if (needed <= 0.5) continue;
        const move = needed / (Number(movableA) + Number(movableB));
        const x = length ? move * dx / length : move;
        const y = length ? move * dy / length : 0;
        if (movableA) {
          a.x -= x;
          a.y -= y;
          clamp(a);
        }
        if (movableB) {
          b.x += x;
          b.y += y;
          clamp(b);
        }
        separated = true;
      }
    });
    if (!separated) break;
  }
  const nodes = new Map(model.nodes.map((node) => {
    const point = positions.get(node.id)!;
    const side = point.x <= center.x ? "left" : "right";
    const maxWidth = Math.max(36, Math.floor((side === "left" ? point.x : free - point.x) - 22));
    return [node.id, { ...point, side, maxWidth, r: radius(node) }] as const;
  }));
  return { width, height, stacked: false, nodes, bends: routeEdges(model, nodes, free, height) };
}

type Point = Pick<PlacedNode, "x" | "y">;

function distanceToSegment(point: Point, a: Point, b: Point, start = 0, end = 1): number {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const lengthSquared = dx * dx + dy * dy;
  const t = lengthSquared ? ((point.x - a.x) * dx + (point.y - a.y) * dy) / lengthSquared : start;
  const at = Math.max(start, Math.min(end, t));
  return Math.hypot(point.x - a.x - at * dx, point.y - a.y - at * dy);
}

export function edgeControl(a: Point, b: Point, bend: number): Point {
  return { x: (a.x + b.x) / 2 + (b.y - a.y) * bend, y: (a.y + b.y) / 2 - (b.x - a.x) * bend };
}

/** The same quadratic drawn by WalkCanvas, flattened to within 0.1 CSS pixels. */
function edgeSegments(a: Point, b: Point, bend: number): Point[] {
  const control = edgeControl(a, b, bend);
  const sections = Math.max(1, Math.ceil(Math.sqrt(Math.abs(bend) * Math.hypot(b.x - a.x, b.y - a.y) / 0.2)));
  return Array.from({ length: sections + 1 }, (_, index) => {
    const t = 0.02 + 0.96 * index / sections;
    const u = 1 - t;
    return {
      x: u * u * a.x + 2 * u * t * control.x + t * t * b.x,
      y: u * u * a.y + 2 * u * t * control.y + t * t * b.y,
    };
  });
}

function edgeHits(nodes: PlacedNode[], a: Point, b: Point, bend: number, clearance: number): number {
  if (!bend) return nodes.filter((node) => distanceToSegment(node, a, b, 0.02, 0.98) < node.r + clearance).length;
  const points = edgeSegments(a, b, bend);
  return nodes.filter((node) => points.some((point, i) => i > 0 &&
    distanceToSegment(node, points[i - 1], point) < node.r + clearance)).length;
}

function routeEdges(model: GraphModel, nodes: Map<string, PlacedNode>, width: number, height: number): Map<string, number> {
  const bends = new Map<string, number>();
  for (const edge of model.edges) {
    const a = nodes.get(edge.source.id)!;
    const b = nodes.get(edge.target.id)!;
    const others = [...nodes.values()].filter((node) => node !== a && node !== b);
    const length = Math.hypot(b.x - a.x, b.y - a.y);
    let hits = edgeHits(others, a, b, 0, 4);
    if (!hits || !length) continue;
    // Try short arcs first, keeping them inside the viewport and clear of third nodes.
    for (let offset = 24; offset <= Math.max(width, height) && hits; offset += 12) {
      for (const direction of [1, -1]) {
        const bend = direction * offset / length;
        const points = edgeSegments(a, b, bend);
        if (!points.every((p) => p.x >= 6 && p.x <= width - 6 && p.y >= 6 && p.y <= height - 6)) continue;
        const count = edgeHits(others, a, b, bend, 4);
        if (count >= hits) continue;
        bends.set(edge.id, bend);
        hits = count;
        if (!hits) break;
      }
    }
  }
  return bends;
}

export function inspectWalk(model: GraphModel, layout: WalkLayout) {
  const nodes = [...layout.nodes.values()];
  const layered = model.layout !== "force" && model.layout !== "radial";
  let sameColumn = 0;
  let edgeThroughNode = 0;
  let overlappingNodes = 0;
  for (const edge of model.edges) {
    const a = layout.nodes.get(edge.source.id)!;
    const b = layout.nodes.get(edge.target.id)!;
    const others = nodes.filter((node) => node !== a && node !== b);
    if (layered && edge.source.column === edge.target.column) sameColumn++;
    edgeThroughNode += edgeHits(others, a, b, layout.bends.get(edge.id) ?? 0, 2);
  }
  nodes.forEach((a, i) => {
    for (const b of nodes.slice(i + 1)) {
      if (Math.hypot(a.x - b.x, a.y - b.y) < a.r + b.r + 2) overlappingNodes++;
    }
  });
  return { sameColumn, edgeThroughNode, overlappingNodes };
}
