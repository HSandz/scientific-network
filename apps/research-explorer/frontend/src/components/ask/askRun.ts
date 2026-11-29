import { navigatorApi } from "../../lib/navigatorApi";
import type { AskCitationsEvent, AskResult } from "../../types/navigator";
import type { LinkedEntity, SubgraphData, TraceStep } from "../../lib/askModel";
import type { HistoryTurn } from "../../lib/askHistory";

export type AskMode = "auto" | "local" | "global";

export interface TurnView {
  id: string;
  question: string;
  mode: AskMode;
  status: "running" | "done" | "error" | "ambiguous";
  stage: string | null;
  fromCache: boolean;
  parsed: Record<string, any> | null;
  linked: LinkedEntity[];
  plan: Array<{ tool: string; args: Record<string, any>; purpose?: string }> | null;
  planArrived: boolean;
  steps: TraceStep[];
  subgraph: SubgraphData | null;
  answer: string;
  answerDone: boolean;
  evidence: AskCitationsEvent;
  result: AskResult | null;
  error: string | null;
  startedAt: number;
  elapsedSeconds: number | null;
  restored: boolean;
  /** Researcher or subject choices already made for this question. */
  overrides?: Record<string, string>;
  /** The complete question a follow-up was read as. */
  readAs?: string;
  /** Not a research question: a short reply, with no plan, check or evidence. */
  chat?: boolean;
  /** Tokens the language model has used for this run of the question. */
  tokens?: number;
}

export function emptyTurn(id: string, question: string, mode: AskMode): TurnView {
  return {
    id,
    question,
    mode,
    status: "running",
    stage: "parsing",
    fromCache: false,
    parsed: null,
    linked: [],
    plan: null,
    planArrived: false,
    steps: [],
    subgraph: null,
    answer: "",
    answerDone: false,
    evidence: {},
    result: null,
    error: null,
    startedAt: performance.now(),
    elapsedSeconds: null,
    restored: false,
  };
}

/** A finished turn rebuilt from a stored or cached result (no replay animation). */
export function turnFromResult(id: string, question: string, mode: AskMode, result: AskResult | null, elapsed?: number | null, error?: string | null): TurnView {
  const t = emptyTurn(id, question, mode);
  if (!result) return { ...t, status: error ? "error" : "done", error: error || null, restored: true, answerDone: true, elapsedSeconds: elapsed ?? null };
  const linked = Array.isArray(result.linked) ? (result.linked as unknown as LinkedEntity[]) : [];
  return {
    ...t,
    status: result.ambiguous?.length && !result.steps?.length ? "ambiguous" : "done",
    stage: null,
    fromCache: !!result.from_cache,
    parsed: ((result as any).parsed as Record<string, any>) || null,
    linked,
    plan: (result.plan as any) || [],
    planArrived: true,
    steps: (result.steps as unknown as TraceStep[]) || [],
    subgraph: (result.subgraph as SubgraphData) || null,
    answer: result.answer || "",
    answerDone: true,
    evidence: { citations: result.citations, result_papers: result.result_papers, paper_ids: result.paper_ids, evidence_labelling: result.evidence_labelling },
    result,
    elapsedSeconds: elapsed ?? (result as any).latency_s ?? null,
    restored: true,
    readAs: result.read_as,
    chat: result.mode === "chat",
  };
}

const reducedMotion = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

type QueuedEvent = { type: string; data: any };

/** How a turn ended without an answer. Anything else in `error` is raw detail for the console. */
export const STOPPED = "stopped";
export const INTERRUPTED = "interrupted";

/** Fold one stream event into the turn. */
export function applyEvent(t: TurnView, ev: QueuedEvent): TurnView {
  const d = ev.data || {};
  const seconds = () => (performance.now() - t.startedAt) / 1000;
  const failed = (error: string): TurnView => ({ ...t, status: "error", stage: null, error, answerDone: true, elapsedSeconds: seconds() });
  switch (ev.type) {
    case "status":
      return { ...t, stage: String(d.stage || t.stage), fromCache: t.fromCache || d.stage === "cached" };
    case "understood":
      return { ...t, chat: d.category !== "research_question", readAs: d.read_as || t.readAs };
    case "usage":
      return { ...t, tokens: Math.max(t.tokens || 0, Number(d.question_tokens) || 0) };
    case "parsed":
      return { ...t, parsed: d.parsed || t.parsed, linked: Array.isArray(d.linked) ? d.linked : t.linked };
    case "plan":
      return { ...t, plan: Array.isArray(d.plan) ? d.plan : [], planArrived: true, linked: Array.isArray(d.linked) && d.linked.length ? d.linked : t.linked };
    case "step":
      return { ...t, planArrived: true, steps: [...t.steps.filter((s) => s.step !== d.step), d as TraceStep].sort((a, b) => a.step - b.step) };
    case "subgraph":
      return { ...t, subgraph: { nodes: d.nodes || [], edges: d.edges || [] } };
    case "token":
      return { ...t, stage: "writing", answer: t.answer + (d.text || "") };
    case "citations":
      return { ...t, evidence: d || {} };
    case "ambiguous": {
      const res = d as AskResult;
      return {
        ...t,
        status: "ambiguous",
        stage: null,
        result: res,
        answer: res.answer || "",
        answerDone: true,
        elapsedSeconds: seconds(),
        readAs: res.read_as || t.readAs,
        tokens: Math.max(t.tokens || 0, res.usage?.question_tokens || 0),
      };
    }
    case "final": {
      const res = d as AskResult;
      return {
        ...t,
        status: res.ambiguous?.length && !res.steps?.length ? "ambiguous" : "done",
        stage: null,
        result: res,
        answer: res.answer || t.answer,
        answerDone: true,
        steps: (res.steps as unknown as TraceStep[])?.length ? (res.steps as unknown as TraceStep[]) : t.steps,
        plan: (res.plan as any)?.length ? (res.plan as any) : t.plan,
        subgraph: (res.subgraph as SubgraphData) || t.subgraph,
        linked: Array.isArray(res.linked) && (res.linked as unknown[]).length ? (res.linked as unknown as LinkedEntity[]) : t.linked,
        evidence: { citations: res.citations, result_papers: res.result_papers, paper_ids: res.paper_ids, evidence_labelling: res.evidence_labelling },
        fromCache: !!res.from_cache || t.fromCache,
        elapsedSeconds: seconds(),
        readAs: res.read_as || t.readAs,
        chat: res.mode === "chat",
        tokens: Math.max(t.tokens || 0, res.usage?.question_tokens || 0),
      };
    }
    case "error":
      return failed(String(d.error || "Something went wrong."));
    // The stream closed. Without an answer by now, none is coming.
    case "end":
      return t.status === "running" ? failed("The answer stream ended early.") : t;
    default:
      return t;
  }
}

function delayFor(turn: TurnView, ev: QueuedEvent): number {
  if (reducedMotion()) return 0;
  if (ev.type === "token") return 22;
  if (!turn.fromCache) return 0;
  if (ev.type === "plan") return 450;
  if (ev.type === "step") return 800;
  if (ev.type === "citations" || ev.type === "final") return 120;
  return 0;
}

export interface Run {
  /** Abort the stream and return the turn as it stands, marked as stopped. */
  stop: () => TurnView;
}

/**
 * Runs one question over the SSE stream. It lives outside React, so an answer keeps arriving
 * while the person moves between pages. Cached demo answers arrive all at once; they are paced
 * here (one plan step at a time, then the answer typed out) so the hop-by-hop reveal reads the
 * same as a live run. With prefers-reduced-motion everything is shown at once.
 */
export function startRun(
  initial: TurnView,
  useCache: boolean,
  context: { history: HistoryTurn[]; tokensUsed: number },
  onChange: (turn: TurnView) => void,
  onSettle: (turn: TurnView) => void,
): Run {
  let turn = initial;
  const queue: QueuedEvent[] = [];
  let pumping = false;
  let stopped = false;
  let timer: number | null = null;
  const ctrl = new AbortController();

  const apply = (ev: QueuedEvent) => {
    const next = applyEvent(turn, ev);
    if (next === turn) return;
    turn = next;
    onChange(turn);
    if (turn.status !== "running" && (ev.type === "final" || ev.type === "ambiguous" || ev.type === "error" || ev.type === "end")) onSettle(turn);
  };

  const pump = () => {
    if (pumping) return;
    pumping = true;
    const next = () => {
      if (stopped) return;
      const ev = queue.shift();
      if (!ev) {
        pumping = false;
        return;
      }
      // Token chunks are split further so the answer types out word by word.
      if (ev.type === "token" && !reducedMotion()) {
        const words = String(ev.data?.text || "").split(/(?<=\s)/);
        if (words.length > 3) {
          const chunks: QueuedEvent[] = [];
          for (let i = 0; i < words.length; i += 3) chunks.push({ type: "token", data: { text: words.slice(i, i + 3).join("") } });
          queue.unshift(...chunks);
          next();
          return;
        }
      }
      const wait = delayFor(turn, ev);
      const go = () => {
        if (stopped) return;
        apply(ev);
        next();
      };
      if (wait) timer = window.setTimeout(go, wait);
      else go();
    };
    next();
  };

  const enqueue = (type: string, data: any) => {
    if (stopped) return;
    // The cached flag must be known before pacing decisions, so status is applied at once. So are
    // the reading of the question and the token count, which must not be lost to Stop.
    if (type === "status" || type === "understood" || type === "usage") {
      apply({ type, data });
      return;
    }
    queue.push({ type, data });
    pump();
  };

  void navigatorApi
    .askStream(
      {
        // A turn that was already read as a complete question is sent that way, and needs no history.
        question: initial.readAs || initial.question,
        mode: initial.mode,
        use_cache: useCache,
        resolved_overrides: initial.overrides,
        history: initial.readAs ? [] : context.history,
        tokens_used: context.tokensUsed,
      },
      {
        onStatus: (d) => enqueue("status", d),
        onUnderstood: (d) => enqueue("understood", d),
        onUsage: (d) => enqueue("usage", d),
        onParsed: (d) => enqueue("parsed", d),
        onPlan: (d) => enqueue("plan", d),
        onStep: (d) => enqueue("step", d),
        onSubgraph: (d) => enqueue("subgraph", d),
        onToken: (d) => enqueue("token", d),
        onCitations: (d) => enqueue("citations", d),
        onAmbiguous: (d) => enqueue("ambiguous", d),
        onFinal: (d) => enqueue("final", d),
        onError: (e) => enqueue("error", { error: e }),
      },
      ctrl.signal,
    )
    .then(
      () => enqueue("end", null),
      (e) => {
        if (!ctrl.signal.aborted) enqueue("error", { error: e instanceof Error ? e.message : String(e) });
      },
    );

  return {
    stop: () => {
      stopped = true;
      ctrl.abort();
      queue.length = 0;
      if (timer) window.clearTimeout(timer);
      return { ...turn, status: "error", stage: null, error: STOPPED, answerDone: true, elapsedSeconds: (performance.now() - turn.startedAt) / 1000 };
    },
  };
}
