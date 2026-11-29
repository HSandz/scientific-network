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
}

/** Below this width the layers stack. */
export const STACK_BELOW = 520;
/** The funnel has two columns of long names, so it stacks sooner. */
const FUNNEL_STACK_BELOW = 560;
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
    case "funnel": {
      // On a narrower canvas the ranked results get the room, since their names matter most.
      const narrow = free < 760;
      const root = Math.max(0.16, 96 / free);
      const spec: Record<number, [number, LabelSide]> = {
        0: [root, "left"],
        1: [Math.max(narrow ? 0.21 : 0.27, root + 28 / free), "right"],
        2: [narrow ? 0.55 : 0.59, "right"],
        3: [1 - Math.max(52 / free, narrow ? 0 : 0.07), "below"],
      };
      return used.map((c) => ({ at: spec[c][0], side: spec[c][1], nodes: of(c) }));
    }
    case "bowtie":
      return make([[0.31, "left"], [0.5, "above"], [0.69, "right"]]);
    case "path":
      return make([[0.3, "right"]]);
    case "candidates":
      return used.map((c, i) => ({ at: used.length === 1 ? 0.25 : 0.08 + (i * 0.84) / used.length, side: "right", nodes: of(c) }));
    case "evidence": {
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
    case "layered":
      return make(used.length === 2 ? [[0.24, "left"], [0.52, "right"]] : [[0.2, "left"], [0.36, "right"], [0.68, "right"]]);
    default:
      // A fan, or the two ranks a large running step is split into.
      return make(used.length === 3 ? [[0.17, "left"], [0.32, "right"], [0.67, "right"]] : [[0.22, "left"], [0.46, "right"]]);
  }
}

function layoutStacked(model: GraphModel, width: number): WalkLayout {
  const nodes = new Map<string, PlacedNode>();
  const columns = [...new Set(model.nodes.map((n) => n.column))].sort((a, b) => a - b);
  // Question first, then the ranked results, then what joins them, then everything else.
  const rank = (c: number) => (model.mode === "funnel" ? [0, 3, 1, 2][c] : model.mode === "bowtie" ? [1, 0, 2][c] : c);
  let y = 22;
  for (const c of columns.sort((a, b) => rank(a) - rank(b))) {
    const group = model.nodes.filter((n) => n.column === c);
    const root = group.length === 1 && group[0].strong;
    for (const n of group) {
      const x = root ? 22 : 40;
      nodes.set(n.id, { x, y, r: Math.min(radius(n), root ? 11 : 7), side: "right", maxWidth: width - x - 26 });
      // On a path the links are the answer, so each needs room to be seen.
      y += model.mode === "path" ? 52 : root ? 34 : 26;
    }
    y += 10;
  }
  return { width, height: y + BOTTOM, stacked: true, nodes };
}

export function layoutWalk(model: GraphModel, width: number, viewHeight: number, rightInset = 0): WalkLayout {
  const free = Math.max(0, width - rightInset);
  if (free < (model.mode === "funnel" ? FUNNEL_STACK_BELOW : STACK_BELOW)) return layoutStacked(model, width);
  const columns = columnsFor(model, free);
  const rows = Math.max(1, ...columns.map((c) => c.nodes.length));
  const height = Math.max(viewHeight, TOP + (rows - 1) * ROW_MIN + BOTTOM + FOOT);
  const middle = TOP + (height - TOP - BOTTOM - FOOT) / 2;
  const nodes = new Map<string, PlacedNode>();
  columns.forEach((col, i) => {
    const x = Math.round(col.at * free);
    const span = Math.min(height - TOP - BOTTOM - FOOT, (col.nodes.length - 1) * ROW_MAX);
    const next = columns[i + 1];
    col.nodes.forEach((n, k) => {
      const y = col.nodes.length === 1 ? middle : middle - span / 2 + (k * span) / (col.nodes.length - 1);
      const r = radius(n);
      let maxWidth: number;
      if (col.side === "left") maxWidth = x - r - 14;
      else if (col.side === "right") {
        // Up to the next column's dots, or its left-hand names.
        const edge = next ? next.at * free - (next.side === "below" ? BELOW_WIDTH / 2 + 8 : 16) : free - 8;
        maxWidth = edge - x - r - 8;
      } else maxWidth = Math.min(col.side === "below" ? BELOW_WIDTH : 180, 2 * Math.min(x, free - x) - 8);
      nodes.set(n.id, { x, y, r, side: col.side, maxWidth: Math.max(40, Math.floor(maxWidth)) });
    });
  });
  return { width, height, stacked: false, nodes };
}
