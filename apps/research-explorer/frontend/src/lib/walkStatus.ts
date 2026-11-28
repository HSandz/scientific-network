/** The one line on the canvas that says where the walk is. */
import { plural } from "./names";
import type { TurnPresentation } from "./askModel";
import type { TurnView } from "../components/ask/askRun";

export function walkStatus(turn: TurnView, model: TurnPresentation): string {
  const graph = model.evidence.graph;
  if (turn.status === "ambiguous") return graph ? `${plural(graph.nodes.length, "researcher")} could be meant` : "The question needs a choice";
  const done = turn.steps.length;
  const total = Math.max(turn.plan?.length || 0, done);
  const result = done ? model.plainSteps.find((p) => p.stepNumber === turn.steps[done - 1].step)?.result : undefined;
  if (turn.status === "running") {
    if (!done) return turn.planArrived && total ? `Running step 1 of ${total}` : "Reading the question";
    const capped = graph?.capped ? `, ${graph.capped.shown} strongest shown` : "";
    return `Step ${done} of ${total}${result ? ` · ${result}` : ""}${capped}${turn.answer ? " · writing the answer" : ""}`;
  }
  if (turn.status === "error") return done ? `Not finished. Showing what arrived up to step ${done}.` : "Not finished. No step arrived.";
  if (!graph) return done ? `${plural(done, "step")} done` : "No walk for this answer";
  const ranked = graph.nodes.filter((n) => n.highlight).length;
  if (graph.incomplete) return `Walk incomplete · ${plural(graph.nodes.length, "node")} · no single route between the two names`;
  return `Walk complete · ${plural(graph.nodes.length, "node")}${ranked ? ` · ${plural(ranked, "ranked result")}` : ""}`;
}
