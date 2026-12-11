import React, { useCallback, useEffect, useRef, useState } from "react";
import { citingBlocks, primaryEvidenceTab, type GNode } from "../../lib/askModel";
import { walkStatus } from "../../lib/walkStatus";
import { WalkInspector } from "./WalkInspector";
import { useAskSession } from "../../lib/askSession";
import { navigate, pathFor, useRoute } from "../../lib/router";
import { Conversation } from "./Conversation";
import { EvidencePanel } from "./EvidencePanel";
import { CanvasSheet, GraphStrip } from "./PhoneCanvas";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { useThread } from "./useThread";

const WIDTH_KEY = "rtn-ask-width";
const MIN_WIDTH = 380;
const DEFAULT_WIDTH = 520;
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

/** The width at which the shell turns into the phone layout (see shell.css). */
const PHONE = "(max-width: 768px)";

/** Home: the conversation on the left, the evidence for the chosen answer beside it. Phones show
 *  the conversation alone, and open the evidence as a sheet over it. */
export const AskWorkspace: React.FC = () => {
  const route = useRoute();
  const { width, resize } = usePaneWidth();
  const wideCanvas = window.innerWidth - width >= 900;
  const { turns, models, selectedIndex } = useThread();
  const tab = useAskSession((s) => s.tab);
  const tabTouched = useAskSession((s) => s.tabTouched);
  const evidenceStep = useAskSession((s) => s.evidenceStep);
  const clearEvidenceStep = useAskSession((s) => s.clearEvidenceStep);
  const flash = useAskSession((s) => s.flash);
  const setTab = useAskSession((s) => s.setTab);
  const showEvidence = useAskSession((s) => s.showEvidence);
  const evidenceRef = useRef<HTMLDivElement>(null);
  const selected = turns[selectedIndex] || null;
  // A reply to a message that was not a research question has nothing to show.
  const evidence = selected && !selected.chat ? models[selectedIndex].evidence : null;
  const cite = useAskSession((s) => s.cite);
  const setMarks = useAskSession((s) => s.setMarks);
  const [pickedId, setPickedId] = useState<string | null>(null);
  const picked = evidence ? pickedId : null;
  useEffect(() => setPickedId(null), [selected?.id]);
  const phone = useMediaQuery(PHONE);
  const [sheetWanted, setSheetWanted] = useState(false);
  const sheetOpen = phone && sheetWanted && !!evidence;
  // A wider screen has the side canvas again; the sheet must not come back on its own.
  useEffect(() => {
    if (!phone) setSheetWanted(false);
  }, [phone]);
  // "Ask about this" on a node puts it in the question box, which is under the sheet.
  const chip = useAskSession((s) => s.chip);
  const setWantsFocus = useAskSession((s) => s.setWantsFocus);
  const chipSeen = useRef(chip);
  const focusAfterSheet = useRef(false);
  useEffect(() => {
    const changed = chip !== chipSeen.current;
    chipSeen.current = chip;
    if (changed && chip && sheetOpen) {
      focusAfterSheet.current = true;
      setSheetWanted(false);
    } else if (!sheetOpen && focusAfterSheet.current) {
      // Only now: while the dialog is open the box cannot take focus, and closing it moves focus.
      focusAfterSheet.current = false;
      setWantsFocus(true);
    }
  }, [chip, sheetOpen, setWantsFocus]);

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

  // The card lies over the graph. On the other tabs it would cover their text, so it closes.
  useEffect(() => {
    if (tab !== "Graph" && pickedId) pick(null);
  }, [tab]);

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

  // During execution show the live graph. Respect the finished result’s primary view.
  const working = selected?.status === "running";
  useEffect(() => {
    if (!evidence || tabTouched) return;
    if (working) return setTab("Graph", false);
    setTab(primaryEvidenceTab(evidence), false);
  }, [!!evidence?.graph, evidence?.chart.kind, evidence?.tables.length, evidence?.primary, evidence?.excerpts.length, tabTouched, selected?.id, working]);

  const openEvidence = useCallback(
    (turnId: string, footnote?: number, step?: number) => {
      showEvidence(turnId, step != null ? "Table" : footnote == null ? undefined : "Papers", footnote, step);
      if (window.matchMedia(PHONE).matches) setSheetWanted(true);
      else if (window.matchMedia("(max-width: 1000px)").matches) evidenceRef.current?.scrollIntoView({ block: "start" });
      if (step != null && !window.matchMedia(PHONE).matches) {
        requestAnimationFrame(() => evidenceRef.current?.querySelector<HTMLElement>("#ev-body")?.focus());
      }
    },
    [showEvidence],
  );

  const closeCard = () => {
    const from = picked;
    pick(null);
    // Back to the node that opened the card.
    if (from) evidenceRef.current?.querySelector<HTMLElement>(`[data-node-id="${CSS.escape(from)}"]`)?.focus();
  };
  const evidencePane = (
    <div ref={evidenceRef} className="evidence-wrap">
      <EvidencePanel
        data={evidence}
        stepTable={evidenceStep == null ? undefined : models[selectedIndex]?.stepTables.find((table) => table.step === evidenceStep)}
        onClearStep={clearEvidenceStep}
        emptyText={selected?.chat ? "This reply does not use the graph, so there is nothing to show for it. Pick an earlier answer to see its evidence." : undefined}
        tab={tab}
        onTab={setTab}
        flash={flash}
        canvas={{
          running: !!working,
          status: selected ? walkStatus(selected, models[selectedIndex]) : "",
          citedNumber: cite && cite.turnId === selected?.id ? cite.footnote : null,
          selectedId: picked,
          onPick: pick,
          rightInset: picked && wideCanvas && !phone ? INSPECTOR_INSET : 0,
        }}
        overlay={picked && <WalkInspector nodeId={picked} graph={evidence?.graph || null} onSelect={setPickedId} onClose={closeCard} />}
      />
    </div>
  );

  return (
    <div className={`ask ${phone ? "is-phone" : ""}`} data-testid="page-ask" style={{ "--ask-width": `${width}px` } as React.CSSProperties}>
      <section className="ask-pane" aria-label="Conversation">
        <Conversation
          placement="workspace"
          onOpenEvidence={openEvidence}
          aboveComposer={
            phone && selected && evidence ? <GraphStrip turn={selected} data={evidence} status={walkStatus(selected, models[selectedIndex])} onOpen={() => setSheetWanted(true)} /> : null
          }
        />
      </section>
      {!phone && <Resizer width={width} resize={resize} />}
      {!phone && evidencePane}
      {sheetOpen && (
        <CanvasSheet
          question={selected!.question}
          onClose={() => setSheetWanted(false)}
          onDismissRequest={() => {
            if (!picked) return false;
            closeCard();
            return true;
          }}
        >
          {evidencePane}
        </CanvasSheet>
      )}
    </div>
  );
};
