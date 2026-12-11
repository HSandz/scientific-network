/**
 * Phones have no room for a side canvas. A preview strip above the question box follows the
 * answer as it streams, and opens the canvas as a full-screen sheet.
 */
import React, { useLayoutEffect, useMemo, useRef } from "react";
import type { GraphModel } from "../../lib/askModel";
import { ENTITY_HEX } from "../../lib/colors";
import { plural } from "../../lib/names";
import { layoutWalk } from "../../lib/walkLayout";
import { useExplorerStore } from "../../stores/useExplorerStore";
import type { NodeLabel } from "../../types/explorer";
import type { TurnView } from "./askRun";
import type { EvidenceData } from "./EvidencePanel";

/** The walk as the wide canvas lays it out, drawn small. Decoration: the strip's text says what it is. */
const MiniWalk: React.FC<{ graph: GraphModel | null }> = ({ graph }) => {
  const darkMode = useExplorerStore((s) => s.darkMode);
  const layout = useMemo(() => (graph ? layoutWalk(graph, 760, 400) : null), [graph]);
  const palette = ENTITY_HEX[darkMode ? "dark" : "light"];
  return (
    <svg className="graph-strip-art" viewBox={`0 0 760 ${layout?.height || 400}`} aria-hidden="true">
      {layout &&
        graph!.edges.map((e) => {
          const a = layout.nodes.get(e.source.id)!;
          const b = layout.nodes.get(e.target.id)!;
          return <line key={e.id} x1={a.x} y1={a.y} x2={b.x} y2={b.y} />;
        })}
      {layout &&
        graph!.nodes.map((n) => {
          const at = layout.nodes.get(n.id)!;
          return <circle key={n.id} cx={at.x} cy={at.y} r={n.strong ? 34 : 18} fill={palette[n.label as NodeLabel] || palette.Topic} />;
        })}
    </svg>
  );
};

/** What the strip offers to open, or null when this answer has nothing to show. */
function stripTitle(data: EvidenceData, running: boolean): string | null {
  if (data.graph) return `Graph · ${plural(data.graph.nodes.length, "node")}`;
  if (running) return "Graph · no nodes yet";
  if (data.chart.kind !== "none") return "Chart";
  const rows = data.tables.reduce((sum, t) => sum + t.rows.length, 0);
  if (rows) return `Table · ${plural(rows, "row")}`;
  const papers = new Set([...data.citedPaperIds, ...data.resultPaperIds]).size;
  return papers ? `Papers · ${papers.toLocaleString("en")}` : null;
}

export const GraphStrip: React.FC<{ turn: TurnView; data: EvidenceData; status: string; onOpen: () => void }> = ({ turn, data, status, onOpen }) => {
  const running = turn.status === "running";
  const title = stripTitle(data, running);
  if (!title) return null;
  const note = running
    ? status
    : turn.status === "error"
      ? "What arrived before the answer stopped"
      : turn.status === "ambiguous"
        ? status
        : data.graph
          ? turn.result?.outcome === "partial" ? "Evidence for the partial answer" : "Complete walk"
          : "Evidence for this answer";
  return (
    <button type="button" className="graph-strip" onClick={onOpen} aria-haspopup="dialog" data-testid="graph-strip">
      <MiniWalk graph={data.graph} />
      <span className="graph-strip-text">
        <b data-testid="graph-strip-title">{title}</b>
        <small data-testid="graph-strip-note">{note}. Tap to open.</small>
      </span>
      {running && <span className="spin" aria-hidden="true" />}
    </button>
  );
};

/**
 * A native modal dialog: the page behind is inert, and Esc or the phone's back gesture closes it.
 * It is mounted only while open, so the canvas renderer does not run behind the conversation.
 */
export const CanvasSheet: React.FC<{
  question: string;
  onClose: () => void;
  /** Return true when the Esc or back request was used inside the sheet. */
  onDismissRequest: () => boolean;
  children: React.ReactNode;
}> = ({ question, onClose, onDismissRequest, children }) => {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="canvas-sheet"
      aria-labelledby="canvas-sheet-title"
      data-testid="canvas-sheet"
      onCancel={(e) => {
        if (onDismissRequest()) e.preventDefault();
      }}
      // A close event queued by an earlier close() can arrive after the dialog was reopened.
      onClose={(e) => {
        if (!e.currentTarget.open) onClose();
      }}
    >
      <div className="canvas-sheet-head">
        <h2 id="canvas-sheet-title">
          <span className="sr-only">Evidence for: </span>
          {question}
        </h2>
        <button type="button" className="btn btn-secondary" onClick={() => ref.current?.close()} data-testid="canvas-sheet-close">
          Close graph
        </button>
      </div>
      {children}
    </dialog>
  );
};
