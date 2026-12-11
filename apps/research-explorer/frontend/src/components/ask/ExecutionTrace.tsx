import React, { useState } from "react";
import type { PlainStep, TurnPresentation } from "../../lib/askModel";
import { Icon } from "../shell/icons";
import type { TurnView } from "./askRun";

const LABEL: Record<PlainStep["state"], string> = {
  pending: "Pending", active: "Running", done: "Complete", empty: "No results",
  error: "Failed", skipped: "Skipped", unsupported: "Unsupported",
};

const argumentsText = (value: unknown) =>
  typeof value === "string" ? value : Array.isArray(value) && value.every((item) => typeof item === "string")
    ? value.join(", ") || "[]" : JSON.stringify(value, null, 2);

export const ExecutionTrace: React.FC<{
  turn: TurnView;
  model: TurnPresentation;
  idPrefix: string;
  selectedStep: number | null;
  onStepEvidence: (step: number) => void;
}> = ({ turn, model, idPrefix, selectedStep, onStepEvidence }) => {
  const [open, setOpen] = useState(true);
  if (!model.plainSteps.length) return null;

  const running = turn.status === "running";
  const outcome = turn.result?.outcome;
  const settled = turn.status === "ambiguous" ? "Needs a choice"
    : outcome === "partial" ? "Partial answer"
    : turn.status === "error" ? "Interrupted"
    : outcome === "error" ? "Query failed"
    : outcome === "model_unavailable" ? "Model unavailable"
    : outcome === "empty" || outcome === "not_found" ? "No matching evidence"
    : outcome === "unsupported" ? "Unsupported question" : "Finished";
  const listId = `${idPrefix}-trace-${turn.id}`;
  const stepId = (n: number) => `${idPrefix}-step-${turn.id}-${n}`;
  const jump = (n: number) => {
    const row = document.getElementById(stepId(n));
    row?.focus({ preventScroll: true });
    row?.scrollIntoView({ block: "nearest" });
  };

  return (
    <section className="plan" aria-label="Execution trace" data-testid="ask-trace">
      <button type="button" className="plan-title" aria-expanded={open} aria-controls={listId} onClick={() => setOpen(!open)}>
        <Icon name="network" size={18} />
        <span className="trace-heading">Execution trace</span>
        <span className="elapsed">{running ? turn.fromCache ? "Replaying" : "In progress" : settled}</span>
        <Icon name="chevronDown" size={16} strokeWidth={2} className="chev" />
      </button>
      <ol id={listId} className="trace-list" hidden={!open}>
        {model.plainSteps.map((step) => {
          const n = step.stepNumber;
          const ex = step.execution;
          const args = Object.entries(step.call?.args || {});
          const details = [...new Set([ex?.title, step.call?.purpose, ex?.note, ex?.details?.summary, ...(ex?.caveats || [])])]
            .filter((text): text is string => !!text && text !== step.title && text !== step.result);
          const dependencies = ex?.depends_on;
          const hasRows = n != null && model.stepTables.some((table) => table.step === n);
          const label = step.key === "resolve" && turn.status === "ambiguous" ? "Needs a choice"
            : step.state === "active" && turn.fromCache ? "Replaying"
            : step.state === "pending" && !running ? "Unreported" : LABEL[step.state];

          return (
            <li key={step.key} className="trace-item" id={n == null ? undefined : stepId(n)} data-state={step.state}
              data-kind={step.call?.tool || step.key} data-selected={selectedStep != null && selectedStep === n ? "true" : undefined} tabIndex={n == null ? undefined : -1}>
              <span className="trace-marker" aria-hidden="true">
                {n ?? (step.state === "active" ? <span className="spin" /> : <Icon name={step.state === "error" ? "warning" : step.key === "verify" ? "shield" : step.state === "pending" ? "search" : "check"} size={13} />)}
              </span>
              <div className="trace-content">
                <div className="trace-title">
                  <span>{n != null && <span className="sr-only">Step {n}. </span>}{step.title}</span>
                  <span className="trace-status">{label}</span>
                </div>
                {(step.call || step.result) && (
                  <div className="trace-meta">
                    {step.call && <code>{step.call.tool}</code>}
                    {step.result && <span>{step.result}</span>}
                  </div>
                )}
                <div className="trace-actions">
                  {(args.length > 0 || dependencies?.length || details.length > 0) ? (
                    <details className="trace-details">
                      <summary><Icon name="chevronDown" size={13} />Step details</summary>
                      <div className="trace-details-body">
                        {!!dependencies?.length && <div className="trace-deps">
                          <span>Reported dependencies</span>
                          {dependencies.map((parent) => model.plainSteps.some((item) => item.stepNumber === parent)
                            ? <button type="button" key={parent} className="textlink" onClick={() => jump(parent)}>Step {parent}</button>
                            : <span key={parent}>Step {parent}</span>)}
                        </div>}
                        {!!args.length && <dl className="trace-args">
                          {args.map(([key, value]) => <div key={key}><dt>{key.replace(/_/g, " ")}</dt><dd><code>{argumentsText(value)}</code></dd></div>)}
                        </dl>}
                        {details.map((detail) => <p key={detail}>{detail}</p>)}
                      </div>
                    </details>
                  ) : null}
                  {hasRows && <button type="button" className="textlink trace-evidence" onClick={() => onStepEvidence(n)}>
                    View step {n} results
                  </button>}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
};
