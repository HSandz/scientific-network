import React, { useEffect, useRef, useState } from "react";
import type { Block, TurnPresentation } from "../../lib/askModel";
import { userMessage } from "../../lib/errors";
import { orgName } from "../../lib/names";
import { AskMethodNote } from "../navigator/methodNotes";
import { Icon } from "../shell/icons";
import { MethodDrawer } from "../ui/primitives";
import { INTERRUPTED, STOPPED, type TurnView } from "./askRun";

type Marks = { blocks: number[]; nonce: number } | null;

/** How the answer under it was written, said for that answer. */
function answerNote(result: { answer_source?: string; faithfulness?: { passed: boolean } } | null): { warn: boolean; text: string } {
  if (result?.answer_source === "results")
    return { warn: false, text: "Written from the query results: no model wrote the names or numbers. A model read the question and planned the queries." };
  if (result?.answer_source === "fallback")
    return { warn: true, text: "The model’s summary did not pass the checks against the graph, so the retrieved items are listed instead." };
  if (result?.faithfulness?.passed)
    return { warn: false, text: "Written by a language model from the graph. Its numbers and names were checked against the retrieved data; the check cannot prove every sentence." };
  return { warn: true, text: "Some statements could not be matched to the retrieved data, so read this answer against the Table tab." };
}

/** Short wording for a failed turn. Raw server detail goes to the console only. */
export function failureText(error: string | null): string {
  if (error === STOPPED) return "You stopped this answer.";
  if (error?.startsWith("conversation_full")) return "This conversation does not have enough of its token limit left for this question.";
  if (error === INTERRUPTED || !error) return "This question was interrupted before it was answered.";
  const status = /HTTP (\d{3})/.exec(error)?.[1];
  if (status) return `The answer could not be started. ${userMessage({ status: Number(status) })}`;
  return "The answer could not be finished.";
}

const AnswerBlocks: React.FC<{ blocks: Block[]; streaming: boolean; onFootnote: (n: number) => void; onCite: (n: number | null) => void; marks: Marks }> = ({ blocks, streaming, onFootnote, onCite, marks }) => {
  const root = useRef<HTMLDivElement>(null);
  // A node picked on the canvas: bring the first sentence that cites it into view.
  useEffect(() => {
    if (!marks?.blocks.length) return;
    root.current?.querySelector(`[data-block="${marks.blocks[0]}"]`)?.scrollIntoView({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [marks?.nonce]);
  const marked = (i: number) => (marks?.blocks.includes(i) ? "is-marked" : undefined);
  const out: React.ReactNode[] = [];
  let list: React.ReactNode[] = [];
  const flush = (k: number) => {
    if (list.length) {
      out.push(<ul key={`ul${k}`}>{list}</ul>);
      list = [];
    }
  };
  const renderSegs = (b: Block) =>
    b.segs.map((s, i) =>
      typeof s === "string" ? (
        <React.Fragment key={i}>{s}</React.Fragment>
      ) : "fn" in s ? (
        <button
          key={i}
          type="button"
          className="fn"
          aria-label={`Source ${s.fn}`}
          onClick={() => onFootnote(s.fn)}
          onMouseEnter={() => onCite(s.fn)}
          onMouseLeave={() => onCite(null)}
          onFocus={() => onCite(s.fn)}
          onBlur={() => onCite(null)}
          data-testid="answer-footnote"
        >
          {s.fn}
        </button>
      ) : (
        <strong key={i}>{s.strong}</strong>
      ),
    );
  blocks.forEach((b, i) => {
    if (b.type === "li")
      list.push(
        <li key={i} data-block={i} className={marked(i)}>
          {renderSegs(b)}
        </li>,
      );
    else {
      flush(i);
      out.push(
        <p key={i} data-block={i} className={marked(i)}>
          {renderSegs(b)}
        </p>,
      );
    }
  });
  flush(blocks.length);
  return (
    <div className="answer" data-testid="ask-answer-text" ref={root}>
      {out}
      {streaming && <span className="caret" aria-hidden="true" />}
    </div>
  );
};

/** Seconds since the question was sent, ticking while it runs. */
const Elapsed: React.FC<{ since: number }> = ({ since }) => {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(performance.now()), 100);
    return () => window.clearInterval(id);
  }, []);
  return <>{`${Math.max(0, (now - since) / 1000).toFixed(1)} s`}</>;
};

export interface TurnProps {
  turn: TurnView;
  model: TurnPresentation;
  idPrefix: string;
  selected: boolean;
  latency: number | null;
  onSelect: () => void;
  onFootnote: (n: number) => void;
  /** A citation is pointed at or focused (null when it is left). */
  onCite: (n: number | null) => void;
  marks: Marks;
  /** False once the conversation has used its token limit: nothing here can ask again. */
  canAsk: boolean;
  /** Questions offered after a message that was not a research question. */
  examples: Array<{ key: string; question: string }>;
  onExample: (key: string) => void;
  /** The typed words, without the rewrite that used the previous question. */
  onAskAsTyped: () => void;
  /** A new question in this thread. */
  onAsk: (question: string) => void;
  /** The same question with a choice made: a candidate researcher, or the other kind of subject. */
  onChoose: (slot: string, id: string) => void;
  onRetry: () => void;
  /** Open this answer's evidence: scrolls to it on narrow screens, or opens the canvas from a dock. */
  evidenceAction: { label: string; testId: string; className?: string; run: () => void } | null;
}

/** Marks a button that starts another question: using it must not select the turn it sits under. */
const ASKS = { "data-asks": "" };

export const Turn: React.FC<TurnProps> = ({ turn, model, idPrefix, selected, latency, onSelect, onFootnote, onCite, marks, canAsk, examples, onExample, onAskAsTyped, onAsk, onChoose, onRetry, evidenceAction }) => {
  /**
   * Pointing at a turn shows its evidence. A button that asks something new is left out: it
   * selects the new turn, and its focus or click reaching this one would select this one again.
   */
  const select = (e: React.SyntheticEvent) => {
    if (!(e.target as Element).closest?.("[data-asks]")) onSelect();
  };
  const chat = !!turn.chat;
  const running = turn.status === "running";
  const stepFailed = turn.steps.some((s) => s.error || s.status === "error");
  const incomplete = turn.result?.outcome === "partial";
  /** Nothing was searched or written from data, so there is nothing to vouch for. */
  const unanswered = turn.result?.outcome === "unsupported" && !turn.steps.length ? true : turn.result?.outcome === "not_found" && !turn.steps.length;
  // Open while it runs, folded once answered, unless the person has chosen.
  const [chosenOpen, setChosenOpen] = useState<boolean | null>(null);
  const open = chosenOpen ?? (running || stepFailed || incomplete);
  const visibleSteps = model.plainSteps.filter((s) => s.state !== "pending");
  const note = answerNote(turn.result);
  const errors = turn.result?.faithfulness?.errors || [];
  const kindChoices = turn.linked.filter((l) => Array.isArray(l.kind_choices) && l.kind_choices.length);
  const ambiguous = turn.result?.ambiguous || [];
  const shownLatency = latency ?? turn.elapsedSeconds;
  const summary =
    turn.status === "ambiguous"
      ? "needs a choice"
      : turn.status === "error"
        ? "not finished"
        : `${model.plainSteps.length} steps, ${model.plainSteps.every((s) => s.state === "done") ? "all done" : "finished with a warning"}`;

  const retry = (
    <button type="button" className="btn btn-secondary retry-btn" onClick={onRetry} disabled={!canAsk} data-testid="ask-retry">
      Try again
    </button>
  );

  return (
    <article className={`turn ${selected ? "is-selected" : ""}`} aria-label={`Question: ${turn.question}`} onFocus={select} onClick={select} data-testid="ask-turn">
      <div className="msg-user">{turn.question}</div>
      {turn.readAs && (
        <p className="read-as" data-testid="ask-read-as">
          Read as: {turn.readAs}{" "}
          {!running && (
            <button type="button" className="textlink" onClick={onAskAsTyped} disabled={!canAsk} data-testid="ask-as-typed" {...ASKS}>
              Ask exactly what I typed
            </button>
          )}
        </p>
      )}

      {!chat && (turn.status !== "error" || visibleSteps.length > 1) ? (
        <div className={`plan ${open ? "" : "collapsed"}`} data-testid="ask-trace">
          <button type="button" className="plan-title" aria-expanded={open} onClick={() => setChosenOpen(!open)}>
            <span>Plan</span>
            <span className="elapsed">{running ? <Elapsed since={turn.startedAt} /> : summary}</span>
            <Icon name="chevronDown" size={16} strokeWidth={2} className="chev" />
          </button>
          {open && (
            <ol>
              {visibleSteps.map((s) => (
                <li key={s.key} id={s.stepNumber ? `${idPrefix}-step-${turn.id}-${s.stepNumber}` : undefined} data-state={s.state} tabIndex={-1}>
                  {s.state === "active" && running ? (
                    <span className="st spin" role="img" aria-label="Working" />
                  ) : s.state === "error" || s.state === "active" ? (
                    <Icon name="warning" size={18} className="st st-warn" title="Needs attention" />
                  ) : (
                    <Icon name="check" size={18} strokeWidth={2.2} className="st" title="Done" />
                  )}
                  <div>
                    <div className="t">{s.title}</div>
                    {s.result && <div className="res">{s.result}</div>}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      ) : null}

      {turn.status === "ambiguous" && ambiguous.length > 0 && (
        <div className="choice" role="group" aria-label="Which one did you mean?" data-testid="ask-ambiguous">
          {ambiguous.map((a) => (
            <div key={a.slot}>
              <p>
                More than one researcher is called <b>{a.query}</b>. Which one do you mean?
              </p>
              <div className="chips">
                {a.candidates.map((c: any) => (
                  <button key={c.id} type="button" className="chip-btn" onClick={() => onChoose(a.slot, c.id)} disabled={!canAsk} title={c.id} data-testid="ask-candidate" {...ASKS}>
                    {c.name}
                    {Array.isArray(c.affiliations) && c.affiliations.length ? `, ${c.affiliations.slice(0, 2).map((x: string) => orgName(x)).join(" and ")}` : ""}
                    {typeof c.paper_count === "number" ? `, ${c.paper_count} ${c.paper_count === 1 ? "paper" : "papers"}` : ""}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {turn.answer && turn.status !== "ambiguous" && <AnswerBlocks blocks={model.blocks} streaming={!turn.answerDone} onFootnote={onFootnote} onCite={onCite} marks={marks} />}

      {turn.status === "error" && (
        <>
          <div className="checkline is-warn" role="alert" data-testid="ask-failed">
            <Icon name="warning" size={18} />
            <span>
              {failureText(turn.error)}
              {turn.error === STOPPED ? " What had arrived is kept." : " Try again, or ask a narrower question."}
            </span>
          </div>
          <div className="turn-actions">{retry}</div>
        </>
      )}

      {chat && turn.answer && (
        <p className="small-note" data-testid="ask-chat-note">
          A reply from the language model. It is not based on graph data.
        </p>
      )}
      {chat && turn.status === "done" && examples.length > 0 && (
        <div className="followups" aria-label="Example questions" role="group">
          {examples.map((e) => (
            <button key={e.key} type="button" className="followup" onClick={() => onExample(e.key)} disabled={!canAsk} data-testid="ask-chat-example" {...ASKS}>
              {e.question}
            </button>
          ))}
        </div>
      )}

      {!chat && turn.result && turn.status === "done" && (
        <>
          {unanswered ? null : (
            <div className={`checkline ${note.warn ? "is-warn" : ""}`} data-testid="faithfulness-badge" data-passed={String(!note.warn)} data-source={turn.result.answer_source || "recorded"} role={note.warn ? "alert" : undefined}>
              <Icon name={note.warn ? "warning" : "shield"} size={18} strokeWidth={2} />
              <span>
                {note.text}
                {shownLatency != null ? ` ${shownLatency.toFixed(1)} s.` : ""}
                {turn.fromCache ? " This is a recorded answer." : ""}
                {note.warn && errors.length > 0 && (
                  <details>
                    <summary>What did not match</summary>
                    <ul>
                      {errors.slice(0, 6).map((e, i) => (
                        <li key={i}>{e.replace(/^entity /, "Name ").replace(/ not in trace$/, " is not in the retrieved data")}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </span>
            </div>
          )}
          {(stepFailed || incomplete) && (
            <div className="turn-actions">
              <span className="small-note">{stepFailed ? "One step failed, so this answer may be incomplete." : "Part of this question could not be answered; the plan shows which step."}</span>
              {retry}
            </div>
          )}
          <MethodDrawer testId="ask-how">
            <AskMethodNote />
          </MethodDrawer>
          {kindChoices.map((l) => (
            <p className="kind-note" key={l.text}>
              Read “{l.text}” as {l.entity_type ? `a ${l.entity_type.toLowerCase()}` : "a subject"}
              {typeof l.paper_count === "number" ? ` (${l.paper_count} papers)` : ""}.{" "}
              {l.kind_choices!.map((c) => (
                <button key={c.id} type="button" className="textlink" data-testid="ask-kind-choice" onClick={() => onChoose(String(l.text), c.id)} disabled={!canAsk} {...ASKS}>
                  Use the {c.label.toLowerCase()} instead{typeof c.paper_count === "number" ? ` (${c.paper_count})` : ""}
                </button>
              ))}
            </p>
          ))}
          {model.follow.length > 0 && (
            <div className="followups" aria-label="Follow-up questions" role="group">
              {model.follow.map((f) => (
                <button key={f} type="button" className="followup" onClick={() => onAsk(f)} disabled={!canAsk} data-testid="ask-followup" {...ASKS}>
                  {f}
                </button>
              ))}
            </div>
          )}
        </>
      )}

      {!chat && evidenceAction && (turn.status === "done" || (turn.status === "error" && turn.steps.length > 0)) && (
        <button type="button" className={`btn btn-secondary evidence-action ${evidenceAction.className || ""}`} onClick={evidenceAction.run} data-testid={evidenceAction.testId}>
          {evidenceAction.label}
        </button>
      )}
    </article>
  );
};
