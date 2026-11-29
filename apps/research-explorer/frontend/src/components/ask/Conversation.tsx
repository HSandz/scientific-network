import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAskSession } from "../../lib/askSession";
import { useConversations } from "../../lib/conversations";
import { navigatorApi } from "../../lib/navigatorApi";
import { navigate, pathFor } from "../../lib/router";
import { Icon } from "../shell/icons";
import type { AskDemoItem } from "../../types/navigator";
import type { AskMode } from "./askRun";
import { Composer } from "./Composer";
import { Turn } from "./Turn";
import { DEFAULT_LIMITS, isFull } from "../../lib/conversationLimit";
import { useDismiss } from "./useDismiss";
import { useThread } from "./useThread";

/**
 * Starter questions are the recorded demos whose answers show best beside the conversation,
 * in this order: three full graph walks, then a trend chart. The other demos still replay
 * when their question is typed.
 */
const STARTER_IDS = [
  "demo-01-worked-example",
  "demo-03-method-task-cooccurrence",
  "demo-05-causal-lift",
  "demo-02-rising-methods-diffusion-orgs",
];

/** Shown only when the recorded demos cannot be loaded. */
const FALLBACK_STARTERS = [
  "Which organizations collaborating with Tsinghua University increased their share of large-language-model papers after 2022?",
  "How are MIT and Stanford connected across topics?",
  "Which datasets are used in papers that apply Diffusion models?",
  "Which methods grew fastest as a share of AAAI and IJCAI papers from 2021 to 2025?",
];

interface Starter {
  key: string;
  question: string;
  mode: AskMode;
}

function starters(demos: AskDemoItem[]): Starter[] {
  if (!demos.length) return FALLBACK_STARTERS.map((question, i) => ({ key: `fallback-${i}`, question, mode: "auto" as AskMode }));
  const picked = STARTER_IDS.map((id) => demos.find((d) => d.demo_id === id)).filter(Boolean) as AskDemoItem[];
  return (picked.length >= 4 ? picked : demos.slice(0, 6)).map((d) => ({ key: d.demo_id, question: d.question, mode: d.mode as AskMode }));
}

const ThreadMenu: React.FC<{ title: string; onPick: (id: string) => void }> = ({ title, onPick }) => {
  const [open, setOpen] = useState(false);
  const conversations = useConversations((s) => s.conversations);
  const threadId = useAskSession((s) => s.threadId);
  const runningId = useAskSession((s) => (s.live?.status === "running" ? s.liveThreadId : null));
  const close = useCallback(() => setOpen(false), []);
  const ref = useDismiss<HTMLDivElement>(open, close);
  return (
    <div className="thread-menu" ref={ref}>
      <button type="button" className="btn btn-ghost thread-menu-btn" aria-expanded={open} onClick={() => setOpen((v) => !v)} data-testid="ask-threads" title={title}>
        <span className="thread-title">{title}</span>
        <Icon name="chevronDown" size={14} strokeWidth={2} />
      </button>
      {open && (
        <div className="thread-list" data-testid="ask-thread-list">
          {conversations.length === 0 ? (
            <p className="small-note">No saved conversations yet. They are kept in this browser only.</p>
          ) : (
            <ul>
              {conversations.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    aria-current={c.id === threadId ? "true" : undefined}
                    onClick={() => {
                      // This button leaves with the list, so focus goes back to the one that opened it.
                      ref.current?.querySelector<HTMLElement>("[aria-expanded]")?.focus();
                      setOpen(false);
                      onPick(c.id);
                    }}
                    title={c.title}
                    data-testid="ask-thread-item"
                  >
                    <span>{c.title}</span>
                    {c.id === runningId && <small>Answering</small>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
};

export interface ConversationProps {
  /** The Ask page, or the pane docked beside another page. */
  placement: "workspace" | "dock";
  onCollapse?: () => void;
  /** Bring the evidence of an answer into view (workspace) or open it on the Ask page (dock). */
  onOpenEvidence: (turnId: string, footnote?: number) => void;
  /** Sits between the answers and the question box (the phone's canvas preview). */
  aboveComposer?: React.ReactNode;
}

/** The one conversation: threads, answers with their steps and sources, and the question box. */
export const Conversation: React.FC<ConversationProps> = ({ placement, onCollapse, onOpenEvidence, aboveComposer }) => {
  const docked = placement === "dock";
  const idPrefix = docked ? "ask-dock" : "ask";
  const { conversation, turns, models, selectedIndex } = useThread();
  const threadId = useAskSession((s) => s.threadId);
  const live = useAskSession((s) => s.live);
  const liveThreadId = useAskSession((s) => s.liveThreadId);
  const ask = useAskSession((s) => s.ask);
  const openThread = useAskSession((s) => s.openThread);
  const selectTurn = useAskSession((s) => s.selectTurn);
  const setWantsFocus = useAskSession((s) => s.setWantsFocus);
  const setCite = useAskSession((s) => s.setCite);
  const marks = useAskSession((s) => s.marks);
  const demosQuery = useQuery({ queryKey: ["nav-ask-demos"], queryFn: ({ signal }) => navigatorApi.getAskDemos(signal), staleTime: 300_000 });
  const demos = demosQuery.data?.demos || [];
  const scroller = useRef<HTMLDivElement>(null);
  const running = live?.status === "running" && liveThreadId === threadId;
  const empty = turns.length === 0;

  const [announce, setAnnounce] = useState("");
  const mine = live && liveThreadId === threadId ? live : null;
  useEffect(() => {
    if (!mine) return;
    if (mine.status === "running") setAnnounce(mine.steps.length ? `Step ${mine.steps.length} done` : mine.planArrived ? "Plan ready" : "Reading the question");
    else setAnnounce(mine.status === "error" ? "The answer was not finished." : mine.status === "ambiguous" ? "The question needs a choice." : "The answer is ready.");
  }, [mine?.status, mine?.steps.length, mine?.planArrived]);

  // A thread that is opened, here or in the dock, starts at its latest question.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const turnNodes = el.querySelectorAll<HTMLElement>('[data-testid="ask-turn"]');
    const latest = turnNodes[turnNodes.length - 1];
    el.scrollTop = latest ? latest.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - 12 : 0;
  }, [threadId]);

  // Keep the newest content in view while it streams, unless the person has scrolled away.
  useEffect(() => {
    const el = scroller.current;
    if (el && running && el.scrollHeight - el.scrollTop - el.clientHeight < 240) el.scrollTop = el.scrollHeight;
  }, [live, running]);
  const scrollToEnd = () =>
    requestAnimationFrame(() => {
      const el = scroller.current;
      if (el) el.scrollTop = el.scrollHeight;
    });

  /** On the Ask page the address names the open thread. */
  const follow = (id: string | null) => {
    if (!docked && id) navigate(pathFor("ask", id));
  };
  const send = (question: string, options?: Parameters<typeof ask>[1]) => {
    const id = ask(question, options);
    if (id !== threadId) follow(id);
    scrollToEnd();
  };

  const latencyFor = (question: string, fromCache: boolean, elapsed: number | null, recorded?: number | null) => {
    if (!fromCache) return elapsed;
    const demo = demos.find((d) => d.question.trim().toLowerCase() === question.trim().toLowerCase());
    return demo?.latency_seconds ?? recorded ?? null;
  };

  const limits = demosQuery.data?.limits || DEFAULT_LIMITS;
  const used = conversation?.tokensUsed || 0;
  const full = isFull(used, limits);
  const newConversation = () => {
    openThread(null);
    setWantsFocus(true);
    if (!docked) navigate(pathFor("ask"));
  };
  const examples = starters(demos).slice(0, 3);

  const composer = (
    <Composer
      idPrefix={idPrefix}
      followUp={!empty}
      running={running}
      tokens={empty ? null : { used, limit: limits.token_limit, full }}
      onNewConversation={newConversation}
      onSend={(q, overrides) => send(q, { overrides })}
    />
  );

  return (
    <div className={`convo ${empty ? "is-empty" : ""}`} data-testid="conversation">
      <div className="convo-head">
        <ThreadMenu
          title={conversation?.title || "Conversations"}
          onPick={(id) => {
            openThread(id);
            follow(id);
          }}
        />
        <button
          type="button"
          className="btn btn-ghost"
          disabled={!threadId}
          onClick={newConversation}
          data-testid="ask-new-thread"
        >
          New conversation
        </button>
        {onCollapse && (
          <button type="button" className="btn btn-ghost btn-icon" onClick={onCollapse} aria-label="Collapse conversation" title="Collapse conversation (Esc)" data-testid="collapse-ask-dock">
            <Icon name="close" size={16} />
          </button>
        )}
      </div>
      <p className="sr-only" aria-live="polite">
        {announce}
      </p>
      <div className="convo-scroll" ref={scroller}>
        {empty ? (
          <div className="welcome">
            {docked ? <h2>Ask the research graph</h2> : <h1>Ask the AAAI and IJCAI research graph</h1>}
            <p>
              13,617 main-track papers, 2021–2025. A small language model plans the steps. Counts, rankings and lists are written directly from the rows the graph returns.
            </p>
            {docked && <p data-testid="dock-hint">Type a question, or choose “Ask about this” on a row. “Show on canvas” under an answer opens its walk in Ask.</p>}
            {!docked && composer}
            {demosQuery.isLoading ? (
              <p className="loading-line">
                <span className="spin" aria-hidden="true" />
                Loading starter questions…
              </p>
            ) : (
              <ul className="starters" aria-label="Starter questions">
                {starters(demos).map((s) => (
                  <li key={s.key}>
                    <button type="button" onClick={() => send(s.question, { mode: s.mode })} data-testid={`demo-btn-${s.key}`} data-starter="true">
                      {s.question}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          turns.map((t, i) => (
            <Turn
              key={t.id}
              idPrefix={idPrefix}
              turn={t}
              model={models[i]}
              selected={!docked && i === selectedIndex && turns.length > 1}
              latency={latencyFor(t.question, t.fromCache, t.elapsedSeconds, (t.result as any)?.latency_s)}
              onSelect={() => selectTurn(t.id)}
              onFootnote={(n) => onOpenEvidence(t.id, n)}
              onCite={(n) => setCite(n == null ? null : { turnId: t.id, footnote: n })}
              marks={marks?.turnId === t.id ? marks : null}
              canAsk={!full}
              examples={examples}
              onExample={(key) => {
                const example = examples.find((s) => s.key === key);
                if (example) send(example.question, { mode: example.mode, standalone: true });
              }}
              onAskAsTyped={() => send(t.question, { mode: t.mode, standalone: true })}
              onAsk={(q) => send(q, { standalone: true })}
              onChoose={(slot, id) => send(t.question, { mode: t.mode, readAs: t.readAs, overrides: { ...t.overrides, [slot]: id } })}
              onRetry={() => send(t.question, { mode: t.mode, readAs: t.readAs, overrides: t.overrides, turnId: t.id })}
              evidenceAction={
                docked
                  ? { label: "Show on canvas", testId: "show-on-canvas", run: () => onOpenEvidence(t.id) }
                  : { label: "See the evidence", testId: "see-evidence", className: "mobile-ev-toggle", run: () => onOpenEvidence(t.id) }
              }
            />
          ))
        )}
      </div>
      {!empty && aboveComposer}
      {(docked || !empty) && composer}
    </div>
  );
};
