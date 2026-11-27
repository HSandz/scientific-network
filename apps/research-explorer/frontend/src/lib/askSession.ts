/**
 * The one conversation session. The Ask workspace and the docked conversation both read it,
 * so the open thread, the draft, the settings and a running answer survive page changes.
 * Stored answers live in lib/conversations.ts.
 */
import { create } from "zustand";
import type { AskResult } from "../types/navigator";
import { emptyTurn, INTERRUPTED, startRun, turnFromResult, type AskMode, type Run, type TurnView } from "../components/ask/askRun";
import { newId, titleFor, useConversations, type StoredTurn } from "./conversations";

export type EvidenceTab = "Graph" | "Chart" | "Table" | "Papers";

const DOCK_KEY = "rtn-ask-dock";
const readDockPref = (): "open" | "closed" | null => {
  try {
    const v = window.localStorage.getItem(DOCK_KEY);
    return v === "open" || v === "closed" ? v : null;
  } catch {
    return null;
  }
};

function toStored(t: TurnView): StoredTurn {
  const arrived = t.status === "error" && (t.planArrived || t.steps.length > 0 || !!t.answer);
  return {
    id: t.id,
    question: t.question,
    mode: t.mode,
    askedAt: new Date().toISOString(),
    elapsedSeconds: t.elapsedSeconds,
    result: t.status === "error" ? null : t.result,
    error: t.error,
    overrides: t.overrides,
    partial: arrived
      ? ({ answer: t.answer, plan: t.plan, steps: t.steps, linked: t.linked, subgraph: t.subgraph, parsed: t.parsed } as unknown as AskResult)
      : null,
  };
}

export function turnFromStored(st: StoredTurn): TurnView {
  if (st.result) return { ...turnFromResult(st.id, st.question, st.mode, st.result, st.elapsedSeconds), overrides: st.overrides };
  const base = st.partial ? turnFromResult(st.id, st.question, st.mode, st.partial, st.elapsedSeconds) : turnFromResult(st.id, st.question, st.mode, null, st.elapsedSeconds, INTERRUPTED);
  return { ...base, status: "error", error: st.error || INTERRUPTED, result: null, overrides: st.overrides };
}

interface AskOptions {
  mode?: AskMode;
  overrides?: Record<string, string>;
  /** Run an existing turn again, in place. */
  turnId?: string;
}

interface AskSession {
  threadId: string | null;
  live: TurnView | null;
  liveThreadId: string | null;
  draft: string;
  mode: AskMode;
  useCache: boolean;
  /** Which answer the evidence views show, and how. */
  selectedTurnId: string | null;
  tab: EvidenceTab;
  tabTouched: boolean;
  flash: { footnote: number; nonce: number } | null;
  /** The person's last choice for the docked conversation on analysis pages. */
  dockPref: "open" | "closed" | null;
  /** The Explore canvas keeps the conversation folded away until it is asked for. */
  exploreDockOpen: boolean;
  wantsFocus: boolean;

  openThread: (id: string | null) => void;
  ask: (question: string, options?: AskOptions) => string | null;
  stop: () => void;
  setDraft: (draft: string) => void;
  setMode: (mode: AskMode) => void;
  setUseCache: (useCache: boolean) => void;
  selectTurn: (id: string) => void;
  setTab: (tab: EvidenceTab, byPerson?: boolean) => void;
  showEvidence: (turnId: string, tab?: EvidenceTab, footnote?: number) => void;
  setDockPref: (pref: "open" | "closed") => void;
  setExploreDockOpen: (open: boolean) => void;
  setWantsFocus: (wants: boolean) => void;
}

let run: Run | null = null;

export const useAskSession = create<AskSession>((set, get) => {
  const store = (threadId: string, turn: TurnView) => useConversations.getState().upsertTurn(threadId, toStored(turn), titleFor(turn.question));

  const stopRun = () => {
    const { live, liveThreadId } = get();
    if (!run || !live || live.status !== "running" || !liveThreadId) return;
    const stopped = run.stop();
    run = null;
    store(liveThreadId, stopped);
    set({ live: stopped });
  };

  return {
    threadId: null,
    live: null,
    liveThreadId: null,
    draft: "",
    mode: "auto",
    useCache: true,
    selectedTurnId: null,
    tab: "Graph",
    tabTouched: false,
    flash: null,
    dockPref: readDockPref(),
    exploreDockOpen: false,
    wantsFocus: false,

    openThread: (id) => {
      if (id === get().threadId) return;
      set({ threadId: id, selectedTurnId: null, tabTouched: false, flash: null });
    },

    ask: (question, options = {}) => {
      const text = question.trim();
      if (!text) return null;
      stopRun();
      const current = get().threadId;
      const known = current && useConversations.getState().conversations.some((c) => c.id === current);
      const threadId = known ? (current as string) : newId("c");
      const turn: TurnView = { ...emptyTurn(options.turnId || newId("t"), text, options.mode || get().mode), overrides: options.overrides };
      store(threadId, turn);
      set({ threadId, live: turn, liveThreadId: threadId, selectedTurnId: turn.id, tabTouched: false, flash: null });
      // A chosen candidate changes the question's meaning, so it never replays a recording.
      run = startRun(
        turn,
        options.overrides ? false : get().useCache,
        (live) => set({ live }),
        (settled) => {
          if (settled.status === "error") console.warn("Ask stream failed:", settled.error);
          store(threadId, settled);
        },
      );
      return threadId;
    },

    stop: stopRun,
    setDraft: (draft) => set({ draft }),
    setMode: (mode) => set({ mode }),
    setUseCache: (useCache) => set({ useCache }),
    selectTurn: (id) => {
      if (id !== get().selectedTurnId) set({ selectedTurnId: id, tabTouched: false, flash: null });
    },
    setTab: (tab, byPerson = true) => set(byPerson ? { tab, tabTouched: true } : { tab }),
    showEvidence: (turnId, tab, footnote) =>
      set((s) => ({
        selectedTurnId: turnId,
        tab: tab || s.tab,
        tabTouched: !!tab,
        flash: footnote == null ? null : { footnote, nonce: (s.flash?.nonce || 0) + 1 },
      })),
    setDockPref: (dockPref) => {
      try {
        window.localStorage.setItem(DOCK_KEY, dockPref);
      } catch {
        /* private mode: the choice lasts for this page */
      }
      set({ dockPref });
    },
    setExploreDockOpen: (exploreDockOpen) => set({ exploreDockOpen }),
    setWantsFocus: (wantsFocus) => set({ wantsFocus }),
  };
});
