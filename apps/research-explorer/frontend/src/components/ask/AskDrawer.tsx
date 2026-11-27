import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  buildTurnModel,
  graphModelToCanvasSubgraph,
  type Block,
} from "../../lib/askModel";
import { newId, titleFor, useConversations } from "../../lib/conversations";
import { navigatorApi } from "../../lib/navigatorApi";
import { linkClick, navigate, pathFor, useRoute } from "../../lib/router";
import { useExplorerStore } from "../../stores/useExplorerStore";
import type { AskDemoItem } from "../../types/navigator";
import { turnFromResult, useAskTurn, type AskMode, type TurnView } from "../ask/useAskTurn";
import { Icon } from "../shell/icons";

const FALLBACK_PROMPTS = [
  "Which organizations collaborating with Tsinghua University increased their share of large-language-model papers after 2022?",
  "How are MIT and Stanford connected across topics?",
  "Which datasets are used in papers that apply Diffusion models?",
];

const DrawerAnswerBlocks: React.FC<{ blocks: Block[] }> = ({ blocks }) => {
  const nodes: React.ReactNode[] = [];
  let list: React.ReactNode[] = [];
  const flush = (k: number) => {
    if (list.length) {
      nodes.push(<ul key={`u${k}`}>{list}</ul>);
      list = [];
    }
  };
  const renderSegs = (segs: Block["segs"]) =>
    segs.map((s, idx) =>
      typeof s === "string" ? (
        <React.Fragment key={idx}>{s}</React.Fragment>
      ) : "fn" in s ? (
        <sup key={idx}>[{s.fn}]</sup>
      ) : (
        <strong key={idx}>{s.strong}</strong>
      ),
    );
  blocks.forEach((b, i) => {
    if (b.type === "li") {
      list.push(<li key={i}>{renderSegs(b.segs)}</li>);
    } else {
      flush(i);
      nodes.push(<p key={i}>{renderSegs(b.segs)}</p>);
    }
  });
  flush(blocks.length);
  return <div className="ask-drawer-a">{nodes}</div>;
};

/**
 * Persistent Ask drawer available across every workspace tab.
 * Streams live answers via SSE (or cached demo answers), preserves browser
 * conversation history, and projects answer subgraphs onto the main canvas.
 */
export const AskDrawer: React.FC = () => {
  const open = useExplorerStore((s) => s.askDrawerOpen);
  const setOpen = useExplorerStore((s) => s.setAskDrawerOpen);
  const activeConversationId = useExplorerStore((s) => s.activeConversationId);
  const setActiveConversationId = useExplorerStore((s) => s.setActiveConversationId);
  const enterWalkView = useExplorerStore((s) => s.enterWalkView);
  const conversations = useConversations((s) => s.conversations);
  const upsertTurn = useConversations((s) => s.upsertTurn);
  const route = useRoute();

  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState<AskMode>("auto");
  const [useCache, setUseCache] = useState(true);
  const [demos, setDemos] = useState<AskDemoItem[]>([]);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const liveConvRef = useRef<string | null>(null);

  const { turn: live, run, stop } = useAskTurn((finished) => {
    const cid = liveConvRef.current || activeConversationId;
    if (!cid) return;
    upsertTurn(cid, {
      id: finished.id,
      question: finished.question,
      mode: finished.mode,
      askedAt: new Date().toISOString(),
      elapsedSeconds: finished.elapsedSeconds,
      result: finished.result,
      error: finished.error,
    });
  });

  useEffect(() => {
    if (!open || demos.length > 0) return;
    const ctrl = new AbortController();
    navigatorApi
      .getAskDemos(ctrl.signal)
      .then((res) => {
        if (Array.isArray(res.demos) && res.demos.length) setDemos(res.demos);
      })
      .catch(() => {});
    return () => ctrl.abort();
  }, [open, demos.length]);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => inputRef.current?.focus(), 40);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(t);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, setOpen]);

  const active =
    conversations.find((c) => c.id === activeConversationId) || conversations[0] || null;

  const turns: TurnView[] = useMemo(() => {
    const stored = active?.turns || [];
    const list = stored.map((st) =>
      live && live.id === st.id
        ? live
        : turnFromResult(
            st.id,
            st.question,
            st.mode,
            st.result,
            st.elapsedSeconds,
            st.error || (st.result ? null : "the question was interrupted"),
          ),
    );
    if (
      live &&
      liveConvRef.current === active?.id &&
      !stored.some((s) => s.id === live.id)
    ) {
      list.push(live);
    }
    return list;
  }, [active, live]);

  const models = useMemo(() => turns.map(buildTurnModel), [turns]);

  useEffect(() => {
    if (!open || !live || live.status !== "running") return;
    const el = scrollRef.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 200) {
      el.scrollTop = el.scrollHeight;
    }
  }, [open, live, live?.answer, live?.steps.length]);

  const submitQuestion = useCallback(
    (
      qText: string,
      opts: { mode?: AskMode; overrides?: Record<string, string> } = {},
    ) => {
      const q = qText.trim();
      if (!q) return;
      const cid = active?.id || newId("c");
      const tid = newId("t");
      const m = opts.mode || mode;
      liveConvRef.current = cid;
      setActiveConversationId(cid);
      upsertTurn(
        cid,
        {
          id: tid,
          question: q,
          mode: m,
          askedAt: new Date().toISOString(),
          result: null,
          elapsedSeconds: null,
        },
        titleFor(q),
      );
      setDraft("");
      void run(tid, q, m, opts.overrides ? false : useCache, opts.overrides);
      requestAnimationFrame(() => {
        if (scrollRef.current) {
          scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }
      });
    },
    [active?.id, mode, run, setActiveConversationId, upsertTurn, useCache],
  );

  if (!open || route.page === "ask") return null;

  const fullHref = active ? pathFor("ask", active.id) : pathFor("ask");
  const running = live?.status === "running";
  const starterItems = demos.length
    ? demos.slice(0, 4).map((d) => ({ question: d.question, mode: d.mode as AskMode }))
    : FALLBACK_PROMPTS.map((question) => ({ question, mode: "auto" as AskMode }));

  return (
    <aside
      className="ask-drawer"
      role="dialog"
      aria-label="Ask research graph"
      data-testid="ask-drawer"
    >
      <div className="ask-drawer-head">
        <div className="ask-drawer-title">
          <Icon name="ask" size={18} />
          <span>Ask graph</span>
        </div>
        <div className="ask-drawer-head-actions">
          <a
            href={fullHref}
            onClick={(e) => {
              setOpen(false);
              linkClick(e, fullHref);
            }}
            className="ask-drawer-link"
            data-testid="ask-drawer-open-full"
          >
            <span>Open full view</span>
            <Icon name="external" size={14} />
          </a>
          <button
            type="button"
            className="icon-btn icon-btn--sm"
            onClick={() => setOpen(false)}
            aria-label="Close Ask drawer"
            data-testid="close-ask-drawer"
          >
            <Icon name="close" size={16} />
          </button>
        </div>
      </div>

      <div ref={scrollRef} className="ask-drawer-body">
        {conversations.length > 0 && (
          <div className="ask-drawer-history" aria-label="Recent conversations">
            <div className="ask-drawer-section-label">Conversations</div>
            <div className="ask-drawer-pills">
              {conversations.slice(0, 6).map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`ask-drawer-pill ${active?.id === c.id ? "is-active" : ""}`}
                  onClick={() => setActiveConversationId(c.id)}
                  title={c.title}
                >
                  {c.title}
                </button>
              ))}
            </div>
          </div>
        )}

        {turns.length > 0 ? (
          <div className="ask-drawer-turns">
            {turns.map((t, idx) => {
              const m = models[idx];
              const gModel = t.status !== "ambiguous" ? m.evidence.graph : null;
              const passed = t.result?.faithfulness?.passed;
              return (
                <div key={t.id} className="ask-drawer-turn" data-testid="ask-drawer-turn">
                  <div className="ask-drawer-q">{t.question}</div>

                  {t.status === "running" && (
                    <ul className="ask-drawer-steps">
                      {m.plainSteps
                        .filter((s) => s.state !== "pending")
                        .map((s) => (
                          <li key={s.key}>
                            {s.state === "active" ? (
                              <span className="spin" aria-hidden="true" />
                            ) : (
                              <Icon name="check" size={13} />
                            )}
                            <span>{s.title}</span>
                          </li>
                        ))}
                    </ul>
                  )}

                  {t.status === "ambiguous" && t.result?.ambiguous?.length ? (
                    <div className="ask-drawer-followups">
                      {t.result.ambiguous.flatMap((a) =>
                        a.candidates.map((c) => (
                          <button
                            key={c.id}
                            type="button"
                            className="ask-drawer-chip"
                            onClick={() =>
                              submitQuestion(t.question, {
                                overrides: { [a.slot]: c.id },
                              })
                            }
                          >
                            {c.name}
                          </button>
                        )),
                      )}
                    </div>
                  ) : null}

                  {t.answer && t.status !== "ambiguous" && (
                    <DrawerAnswerBlocks blocks={m.blocks} />
                  )}

                  {t.status === "error" && (
                    <p className="ask-drawer-a" role="alert">
                      {t.error || "The request could not be completed."}
                    </p>
                  )}

                  {(gModel || t.status === "done") && (
                    <div className="ask-drawer-meta">
                      {gModel && (
                        <button
                          type="button"
                          className="ask-drawer-walk-btn"
                          onClick={() => {
                            const sub = graphModelToCanvasSubgraph(
                              gModel,
                              titleFor(t.question),
                            );
                            enterWalkView(
                              sub.title,
                              sub.nodes,
                              sub.edges,
                              sub.centerId,
                            );
                            if (route.page !== "explore") navigate(pathFor("explore"));
                            if (typeof window !== "undefined" && window.innerWidth <= 768) {
                              setOpen(false);
                            }
                          }}
                          data-testid="show-walk-in-graph"
                        >
                          <span>Show this walk in the graph</span>
                        </button>
                      )}
                      {t.status === "done" && t.result && (
                        <span>
                          {passed
                            ? "All numbers checked against retrieved data."
                            : "Review figures against full Table evidence."}
                        </span>
                      )}
                    </div>
                  )}

                  {m.follow.length > 0 && t.status === "done" && (
                    <div className="ask-drawer-followups">
                      {m.follow.slice(0, 2).map((fq) => (
                        <button
                          key={fq}
                          type="button"
                          className="ask-drawer-chip"
                          onClick={() => submitQuestion(fq)}
                        >
                          {fq}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        ) : (
          <div className="ask-drawer-empty">
            <p className="ask-drawer-section-label">Starter questions</p>
            <div className="ask-drawer-starters">
              {starterItems.map((item) => (
                <button
                  key={item.question}
                  type="button"
                  className="ask-drawer-starter"
                  onClick={() => submitQuestion(item.question, { mode: item.mode })}
                  data-testid="ask-drawer-starter"
                >
                  {item.question}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>

      <form
        className="ask-drawer-compose"
        onSubmit={(e) => {
          e.preventDefault();
          if (!running && draft.trim()) submitQuestion(draft);
        }}
      >
        <div className="ask-drawer-compose-bar">
          <div className="ask-drawer-modes" role="group" aria-label="Retrieval mode">
            {(["auto", "local", "global"] as AskMode[]).map((m) => (
              <button
                key={m}
                type="button"
                className={mode === m ? "is-on" : ""}
                onClick={() => setMode(m)}
              >
                {m === "auto" ? "Auto" : m === "local" ? "Local" : "Global"}
              </button>
            ))}
          </div>
          <label className="ask-drawer-cache">
            <input
              type="checkbox"
              checked={useCache}
              onChange={(e) => setUseCache(e.target.checked)}
              data-testid="ask-drawer-cache"
            />
            <span>Cached demos</span>
          </label>
        </div>

        <textarea
          ref={inputRef}
          rows={2}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (!running && draft.trim()) submitQuestion(draft);
            }
          }}
          placeholder="Ask about methods, organizations, or paths…"
          id="ask-drawer-input"
          data-testid="ask-drawer-input"
        />

        <div className="ask-drawer-compose-actions">
          <button
            type="button"
            className="ask-drawer-new"
            onClick={() => {
              const cid = newId("c");
              liveConvRef.current = cid;
              setActiveConversationId(cid);
            }}
            data-testid="ask-drawer-new-chat"
          >
            New thread
          </button>
          {running ? (
            <button
              type="button"
              className="ask-drawer-send"
              onClick={stop}
              data-testid="ask-drawer-stop"
            >
              Stop
            </button>
          ) : (
            <button
              type="submit"
              className="ask-drawer-send"
              disabled={!draft.trim()}
              data-testid="ask-drawer-submit"
            >
              Send question
            </button>
          )}
        </div>
      </form>
    </aside>
  );
};
