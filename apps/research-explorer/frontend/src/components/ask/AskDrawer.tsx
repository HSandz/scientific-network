import React, { useEffect, useRef, useState } from "react";
import { newId, useConversations } from "../../lib/conversations";
import { linkClick, navigate, pathFor, useRoute } from "../../lib/router";
import { useExplorerStore } from "../../stores/useExplorerStore";
import { Icon } from "../shell/icons";

const QUICK_PROMPTS = [
  "Which research methods grew fastest from 2021 to 2025?",
  "How are MIT and Stanford connected across topics?",
  "What tasks and datasets pair most often with diffusion models?",
];

/**
 * Persistent Ask drawer available across every workspace tab.
 * Phase 1 provides the drawer frame, conversation list, and full-view handoff;
 * Phase 4 wires inline streaming turns and canvas walk highlighting.
 */
export const AskDrawer: React.FC = () => {
  const open = useExplorerStore((s) => s.askDrawerOpen);
  const setOpen = useExplorerStore((s) => s.setAskDrawerOpen);
  const activeConversationId = useExplorerStore((s) => s.activeConversationId);
  const setActiveConversationId = useExplorerStore((s) => s.setActiveConversationId);
  const conversations = useConversations((s) => s.conversations);
  const route = useRoute();
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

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

  if (!open || route.page === "ask") return null;

  const active =
    conversations.find((c) => c.id === activeConversationId) || conversations[0] || null;
  const fullHref = active ? pathFor("ask", active.id) : pathFor("ask");

  const openFullWithQuestion = (q: string) => {
    const trimmed = q.trim();
    const id = active?.id || newId();
    setActiveConversationId(id);
    setOpen(false);
    if (trimmed) {
      navigate(`${pathFor("ask", id)}?q=${encodeURIComponent(trimmed)}`);
    } else {
      navigate(pathFor("ask", id));
    }
  };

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

      <div className="ask-drawer-body">
        {conversations.length > 0 && (
          <div className="ask-drawer-history" aria-label="Recent conversations">
            <div className="ask-drawer-section-label">Conversations</div>
            <div className="ask-drawer-pills">
              {conversations.slice(0, 6).map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`ask-drawer-pill ${(active?.id === c.id) ? "is-active" : ""}`}
                  onClick={() => setActiveConversationId(c.id)}
                >
                  {c.title}
                </button>
              ))}
            </div>
          </div>
        )}

        {active && active.turns.length > 0 ? (
          <div className="ask-drawer-turns">
            {active.turns.map((t) => (
              <div key={t.id} className="ask-drawer-turn">
                <div className="ask-drawer-q">{t.question}</div>
                <div className="ask-drawer-a">
                  {t.result?.answer || t.error || "Interrupted question."}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="ask-drawer-empty">
            <p className="ask-drawer-section-label">Starter questions</p>
            <div className="ask-drawer-starters">
              {QUICK_PROMPTS.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="ask-drawer-starter"
                  onClick={() => openFullWithQuestion(q)}
                >
                  {q}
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
          if (draft.trim()) openFullWithQuestion(draft);
        }}
      >
        <textarea
          ref={inputRef}
          rows={2}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (draft.trim()) openFullWithQuestion(draft);
            }
          }}
          placeholder="Ask a question about methods, groups, or paths…"
          data-testid="ask-drawer-input"
        />
        <button
          type="submit"
          className="ask-drawer-send"
          disabled={!draft.trim()}
          data-testid="ask-drawer-submit"
        >
          Send question
        </button>
      </form>
    </aside>
  );
};
