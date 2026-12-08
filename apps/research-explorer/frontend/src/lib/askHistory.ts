/**
 * The only history the language model gets (D044, D047): up to three earlier successful
 * questions with the calls that answered them and the names, order and restrictions of
 * their results. Never answers, rows or
 * off-topic messages, so a follow-up costs about the same however long the conversation is.
 * The server builds the context from the result; the caps match the API's.
 */
import type { AskContext, AskResult } from "../types/navigator";
import type { StoredTurn } from "./conversations";

const MAX_TURNS = 3;
const MAX_RESULTS = 10;
const QUESTION_CHARS = 300;
const RESULT_CHARS = 80;
const MAX_CALLS = 4;

export interface HistoryTurn extends Partial<AskContext> {
  question: string;
  results?: string[];
}

/** Names in the last step's rows, for results saved before the server sent a context. */
function topResults(result: AskResult): string[] {
  const rows = result.steps?.[result.steps.length - 1]?.rows || [];
  const names = rows
    .map((r) => r.entity_name ?? r.neighbor_name ?? r.name ?? (r.group_key ? r.label : null) ?? r.title)
    .filter((n): n is string => typeof n === "string" && !!n.trim());
  return [...new Set(names)].slice(0, MAX_RESULTS).map((n) => n.slice(0, RESULT_CHARS));
}

function historyTurn(question: string, result: AskResult): HistoryTurn | null {
  const context = result.context;
  if (context) {
    return {
      question,
      entities: context.entities.slice(0, MAX_RESULTS),
      subjects: context.subjects.slice(0, 6),
      ...(context.metric ? { metric: context.metric.slice(0, 60) } : {}),
      filters: context.filters || {},
      ...(context.scope ? { scope: context.scope } : {}),
      ...(context.intent ? { intent: context.intent } : {}),
      // What was run, so the model can repeat it with something changed.
      ...(context.calls?.length ? { calls: context.calls.slice(-MAX_CALLS) } : {}),
    };
  }
  // An answer that found nothing gives a follow-up nothing to point at.
  if (result.outcome && result.outcome !== "answered" && result.outcome !== "partial") return null;
  return { question, results: topResults(result) };
}

/** History for a question, oldest first, from the turns before it: before `turnId` when a turn
 * runs again. */
export function historyBefore(turns: StoredTurn[], turnId?: string): HistoryTurn[] {
  const at = turnId ? turns.findIndex((t) => t.id === turnId) : -1;
  const earlier = at < 0 ? turns : turns.slice(0, at);
  const out: HistoryTurn[] = [];
  for (let i = earlier.length - 1; i >= 0 && out.length < MAX_TURNS; i--) {
    const { result: res, error, readAs, question } = earlier[i];
    if (!res || error || res.mode === "chat" || res.mode === "fallback" || (res.ambiguous?.length && !res.steps?.length)) continue;
    const turn = historyTurn((readAs || question).slice(0, QUESTION_CHARS), res);
    if (turn) out.unshift(turn);
  }
  // Only a server that returns a result context accepts more than one earlier question. The
  // one before it refuses a longer list, and the pages and the API are deployed separately.
  const latest = out[out.length - 1];
  return latest && !latest.entities ? [latest] : out;
}
