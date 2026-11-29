/**
 * The only history the language model gets (D044): the previous research question and a few
 * names its answer listed. Never answers, rows or off-topic messages, so a follow-up costs about
 * the same however long the conversation is. The caps match the API's.
 */
import type { AskResult } from "../types/navigator";
import type { StoredTurn } from "./conversations";

const MAX_RESULTS = 3;
const QUESTION_CHARS = 300;
const RESULT_CHARS = 80;

export interface HistoryTurn {
  question: string;
  results: string[];
}

/** The first names in the last step's rows, which is what "the second one" points at. */
function topResults(result: AskResult): string[] {
  const rows = result.steps?.[result.steps.length - 1]?.rows || [];
  const names = rows
    .map((r) => r.entity_name ?? r.neighbor_name ?? r.name)
    .filter((n): n is string => typeof n === "string" && !!n.trim());
  return [...new Set(names)].slice(0, MAX_RESULTS).map((n) => n.slice(0, RESULT_CHARS));
}

/** History for a question, from the turns before it: before `turnId` when a turn runs again. */
export function historyBefore(turns: StoredTurn[], turnId?: string): HistoryTurn[] {
  const at = turnId ? turns.findIndex((t) => t.id === turnId) : -1;
  const earlier = at < 0 ? turns : turns.slice(0, at);
  for (let i = earlier.length - 1; i >= 0; i--) {
    const { result: res, error, readAs, question } = earlier[i];
    if (!res || error || res.mode === "chat" || res.mode === "fallback" || (res.ambiguous?.length && !res.steps?.length)) continue;
    return [{ question: (readAs || question).slice(0, QUESTION_CHARS), results: topResults(res) }];
  }
  return [];
}
