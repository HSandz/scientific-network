import React, { useCallback, useEffect, useRef, useState } from "react";
import { citingBlocks, type GNode } from "../../lib/askModel";
import { walkStatus } from "../../lib/walkStatus";
import { WalkInspector } from "./WalkInspector";
import { useAskSession } from "../../lib/askSession";
import { navigate, pathFor, useRoute } from "../../lib/router";
import { Conversation } from "./Conversation";
import { EvidencePanel } from "./EvidencePanel";
import { useThread } from "./useThread";

const WIDTH_KEY = "rtn-ask-width";
const MIN_WIDTH = 380;
const DEFAULT_WIDTH = 480;
/** The pane never grows past this, and always leaves the evidence side this much room. */
const MAX_WIDTH = 720;
const MIN_CANVAS = 480;

/** The inspector card and its margin, kept clear of the walk when the canvas can spare it. */
const INSPECTOR_INSET = 374;

const maxWidth = () => Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, window.innerWidth - MIN_CANVAS));
const clampWidth = (w: number) => Math.round(Math.max(MIN_WIDTH, Math.min(maxWidth(), w)));

function usePaneWidth() {
  const [wanted, setWanted] = useState(() => Number(window.localStorage.getItem(WIDTH_KEY)) || DEFAULT_WIDTH);
  const [, setViewport] = useState(window.innerWidth);
  useEffect(() => {
    const onResize = () => setViewport(window.innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const resize = useCallback((next: number) => {
    const w = clampWidth(next);
    setWanted(w);
    window.localStorage.setItem(WIDTH_KEY, String(w));
  }, []);
  return { width: clampWidth(wanted), resize };
}

const Resizer: React.FC<{ width: number; resize: (w: number) => void }> = ({ width, resize }) => {
  const from = useRef<{ x: number; width: number } | null>(null);
  return (
    <div
      className="ask-resizer"
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the conversation"
      aria-valuemin={MIN_WIDTH}
      aria-valuemax={maxWidth()}
      aria-valuenow={width}
      tabIndex={0}
      data-testid="ask-resizer"
      onPointerDown={(e) => {
        from.current = { x: e.clientX, width };
        e.currentTarget.setPointerCapture(e.pointerId);
        e.preventDefault();
      }}
      onPointerMove={(e) => from.current && resize(from.current.width + e.clientX - from.current.x)}
      onPointerUp={() => (from.current = null)}
      onPointerCancel={() => (from.current = null)}
      onDoubleClick={() => resize(DEFAULT_WIDTH)}
      onKeyDown={(e) => {
        const next = e.key === "ArrowLeft" ? width - 16 : e.key === "ArrowRight" ? width + 16 : e.key === "Home" ? MIN_WIDTH : e.key === "End" ? maxWidth() : null;
        if (next == null) return;
        e.preventDefault();
        resize(next);
      }}
    />
  );
};

/** Home: the conversation on the left, the evidence for the chosen answer beside it. */
export const AskWorkspace: React.FC = () => {
  const route = useRoute();
  const { width, resize } = usePaneWidth();
  const wideCanvas = window.innerWidth - width >= 900;
  const { turns, models, selectedIndex } = useThread();
  const tab = useAskSession((s) => s.tab);
  const tabTouched = useAskSession((s) => s.tabTouched);
  const flash = useAskSession((s) => s.flash);
  const setTab = useAskSession((s) => s.setTab);
  const showEvidence = useAskSession((s) => s.showEvidence);
  const evidenceRef = useRef<HTMLDivElement>(null);
  const selected = turns[selectedIndex] || null;
  const evidence = selected ? models[selectedIndex].evidence : null;
  const cite = useAskSession((s) => s.cite);
  const setMarks = useAskSession((s) => s.setMarks);
  const [pickedId, setPickedId] = useState<string | null>(null);
  const picked = evidence ? pickedId : null;
  useEffect(() => setPickedId(null), [selected?.id]);

  /** A node picked on the canvas opens its card and marks the sentences that cite it. */
  const pick = useCallback(
    (node: GNode | null) => {
      setPickedId(node?.id ?? null);
      if (!selected) return;
      const model = models[selectedIndex];
      setMarks(selected.id, node ? citingBlocks(node.id, node.name, model.blocks, model.evidence.footnotes, model.evidence.targets) : []);
    },
    [selected, models, selectedIndex, setMarks],
  );

  // The address names the open thread. "/?q=…" (from search) asks once, in a new thread.
  useEffect(() => {
    if (route.page !== "ask") return;
    const session = useAskSession.getState();
    const question = new URLSearchParams(window.location.search).get("q");
    if (question) {
      window.history.replaceState(null, "", "/");
      session.openThread(null);
      const id = session.ask(question);
      if (id) navigate(pathFor("ask", id), { replace: true });
    } else if (route.param) {
      session.openThread(route.param);
    } else if (session.threadId) {
      navigate(pathFor("ask", session.threadId), { replace: true });
    }
  }, [route]);

  // While an answer is being worked out the canvas shows the walk. Once it is done: the graph
  // when there is one, otherwise the chart, otherwise the table.
  const working = selected?.status === "running";
  useEffect(() => {
    if (!evidence || tabTouched) return;
    if (working) return setTab("Graph", false);
    setTab(evidence.graph ? "Graph" : evidence.chart.kind !== "none" ? "Chart" : evidence.tables.length ? "Table" : "Papers", false);
  }, [!!evidence?.graph, evidence?.chart.kind, evidence?.tables.length, tabTouched, selected?.id, working]);

  const openEvidence = useCallback(
    (turnId: string, footnote?: number) => {
      showEvidence(turnId, footnote == null ? undefined : "Papers", footnote);
      if (window.matchMedia("(max-width: 1000px)").matches) evidenceRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    },
    [showEvidence],
  );

  return (
    <div className="ask" data-testid="page-ask" style={{ "--ask-width": `${width}px` } as React.CSSProperties}>
      <section className="ask-pane" aria-label="Conversation">
        <Conversation placement="workspace" onOpenEvidence={openEvidence} />
      </section>
      <Resizer width={width} resize={resize} />
      <div ref={evidenceRef} className="evidence-wrap">
        <EvidencePanel
          data={evidence}
          tab={tab}
          onTab={setTab}
          flash={flash}
          canvas={{
            running: !!working,
            status: selected ? walkStatus(selected, models[selectedIndex]) : "",
            citedNumber: cite && cite.turnId === selected?.id ? cite.footnote : null,
            selectedId: picked,
            onPick: pick,
            rightInset: picked && wideCanvas ? INSPECTOR_INSET : 0,
          }}
          overlay={picked && <WalkInspector nodeId={picked} graph={evidence?.graph || null} onSelect={setPickedId} onClose={() => {
            pick(null);
            // Back to the node that opened the card.
            evidenceRef.current?.querySelector<HTMLElement>(`[data-node-id="${CSS.escape(picked)}"]`)?.focus();
          }} />}
        />
      </div>
    </div>
  );
};
