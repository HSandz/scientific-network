import React, { useCallback, useEffect, useRef, useState } from "react";
import { useAskSession } from "../../lib/askSession";
import { formatTokens } from "../../lib/conversationLimit";
import { Icon } from "../shell/icons";
import { EntityDot } from "../ui/primitives";
import type { AskMode } from "./askRun";
import { useDismiss } from "./useDismiss";

const MODES: Array<[AskMode, string]> = [
  ["auto", "Auto"],
  ["local", "Local"],
  ["global", "Global"],
];

const AnswerSettings: React.FC<{ idPrefix: string }> = ({ idPrefix }) => {
  const [open, setOpen] = useState(false);
  const mode = useAskSession((s) => s.mode);
  const setMode = useAskSession((s) => s.setMode);
  const useCache = useAskSession((s) => s.useCache);
  const setUseCache = useAskSession((s) => s.setUseCache);
  const thinking = useAskSession((s) => s.thinking);
  const setThinking = useAskSession((s) => s.setThinking);
  const close = useCallback(() => setOpen(false), []);
  const ref = useDismiss<HTMLDivElement>(open, close);
  const menuId = `${idPrefix}-settings`;
  return (
    <div ref={ref} className="adv-wrap">
      <button type="button" className="btn btn-ghost" aria-expanded={open} aria-controls={menuId} onClick={() => setOpen((v) => !v)} data-testid="ask-settings">
        <Icon name="sliders" size={16} strokeWidth={1.7} />
        <span>Settings</span>
      </button>
      {open && (
        <div className="adv-menu" id={menuId} role="group" aria-label="Answer settings">
          <fieldset>
            <legend>How to search</legend>
            <div className="seg" role="radiogroup" aria-label="How to search">
              {MODES.map(([value, label]) => (
                <label key={value}>
                  <input type="radio" name={`${idPrefix}-mode`} value={value} checked={mode === value} onChange={() => setMode(value)} />
                  <span>{label}</span>
                </label>
              ))}
            </div>
            <p className="small-note">Auto picks for you. Local follows links from the names in the question. Global reads summaries of whole research communities.</p>
          </fieldset>
          <div className="toggle-row">
            <label htmlFor={`${idPrefix}-thinking`}>Think before answering</label>
            <input id={`${idPrefix}-thinking`} type="checkbox" checked={thinking} onChange={(e) => setThinking(e.target.checked)} data-testid="ask-thinking" />
          </div>
          <p className="small-note">Helps with questions of several steps. Answers take several times longer and skip recorded answers.</p>
          <div className="toggle-row">
            <label htmlFor={`${idPrefix}-cache`}>Use recorded answers when available</label>
            <input id={`${idPrefix}-cache`} type="checkbox" checked={useCache} onChange={(e) => setUseCache(e.target.checked)} data-testid="ask-use-cache" />
          </div>
          <p className="small-note">Plays recorded runs of the starter questions, so they work without the language model.</p>
        </div>
      )}
    </div>
  );
};

/** The question box. Its one button sends, and stops the answer while one is being written. */
export const Composer: React.FC<{
  idPrefix: string;
  followUp: boolean;
  running: boolean;
  /** What the open conversation has used of its token limit; null before its first question. */
  tokens: { used: number; limit: number; full: boolean } | null;
  onNewConversation: () => void;
  onSend: (question: string, overrides?: Record<string, string>) => void;
}> = ({ idPrefix, followUp, running, tokens, onNewConversation, onSend }) => {
  // A question already being answered can still be stopped.
  const closed = !!tokens?.full && !running;
  const draft = useAskSession((s) => s.draft);
  const setDraft = useAskSession((s) => s.setDraft);
  const stop = useAskSession((s) => s.stop);
  const wantsFocus = useAskSession((s) => s.wantsFocus);
  const setWantsFocus = useAskSession((s) => s.setWantsFocus);
  const box = useRef<HTMLTextAreaElement>(null);
  const chip = useAskSession((s) => s.chip);
  const setChip = useAskSession((s) => s.setChip);

  useEffect(() => {
    if (!wantsFocus) return;
    box.current?.focus();
    setWantsFocus(false);
  }, [wantsFocus, setWantsFocus]);

  const send = () => {
    if (running || closed || !draft.trim()) return;
    let question = draft.trim();
    let overrides: Record<string, string> | undefined;
    if (chip) {
      // The server ties a chosen entity to its name in the question, so the question must say it.
      if (!question.toLowerCase().includes(chip.name.toLowerCase())) question = `About ${chip.name}: ${question}`;
      overrides = { [chip.name]: chip.id };
      setChip(null);
    }
    setDraft("");
    onSend(question, overrides);
  };

  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      {closed && (
        <p className="composer-full" role="status" data-testid="ask-full">
          This conversation is full: too little of its {formatTokens(tokens!.limit)}-token limit is left for another question. Its answers stay here.{" "}
          <button type="button" className="textlink" onClick={onNewConversation}>
            Start a new conversation
          </button>
        </p>
      )}
      {chip && (
        <div className="composer-chip" data-testid="ask-chip">
          <EntityDot kind={chip.label} />
          <span title={`${chip.name} (${chip.label})`}>{chip.name}</span>
          <button type="button" aria-label={`Remove ${chip.name}`} onClick={() => setChip(null)}>
            <Icon name="close" size={14} />
          </button>
        </div>
      )}
      <label className="sr-only" htmlFor={`${idPrefix}-input`}>
        Your question
      </label>
      <textarea
        id={`${idPrefix}-input`}
        ref={box}
        rows={2}
        value={draft}
        disabled={closed}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.shiftKey) return;
          e.preventDefault();
          // An Enter that confirms an input-method conversion is not a send. Safari reports it only as key code 229.
          if (!e.nativeEvent.isComposing && e.keyCode !== 229) send();
        }}
        placeholder={chip ? `Ask about this ${chip.label.toLowerCase()}` : followUp ? "Ask a follow-up question" : "Ask about methods, organizations or trends"}
        data-testid="ask-input"
      />
      <div className="composer-row">
        <AnswerSettings idPrefix={idPrefix} />
        {tokens ? (
          <span className="composer-tokens" title="Tokens the language model has read and written in this conversation" data-testid="ask-token-meter">
            {formatTokens(tokens.used)} of {formatTokens(tokens.limit)} tokens
          </span>
        ) : (
          <span className="composer-hint" aria-hidden="true">
            Press / to type
          </span>
        )}
        {running ? (
          <button key="stop" type="button" className="send" aria-label="Stop answer" title="Stop answer" onClick={stop} data-testid="ask-stop">
            <span className="stop-square" aria-hidden="true" />
          </button>
        ) : (
          <button key="send" type="submit" className="send" aria-label="Send question" title="Send question" disabled={closed || !draft.trim()} data-testid="ask-submit">
            <Icon name="send" size={18} strokeWidth={2} />
          </button>
        )}
      </div>
    </form>
  );
};
