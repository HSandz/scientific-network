import { useMemo } from "react";
import { buildTurnModel, type TurnPresentation } from "../../lib/askModel";
import { turnFromStored, useAskSession } from "../../lib/askSession";
import { useConversations, type Conversation } from "../../lib/conversations";
import type { TurnView } from "./askRun";

export interface Thread {
  conversation: Conversation | null;
  turns: TurnView[];
  models: TurnPresentation[];
  /** The turn whose evidence is on show: the chosen one, otherwise the newest. */
  selectedIndex: number;
}

/** The open conversation, with a running answer in place of its stored placeholder. */
export function useThread(): Thread {
  const threadId = useAskSession((s) => s.threadId);
  const selectedTurnId = useAskSession((s) => s.selectedTurnId);
  const live = useAskSession((s) => s.live);
  const conversation = useConversations((s) => s.conversations.find((c) => c.id === threadId) || null);
  const turns = useMemo(
    () => (conversation?.turns || []).map((stored) => (live && live.id === stored.id ? live : turnFromStored(stored))),
    [conversation, live],
  );
  const models = useMemo(() => turns.map(buildTurnModel), [turns]);
  const chosen = selectedTurnId ? turns.findIndex((t) => t.id === selectedTurnId) : -1;
  return { conversation, turns, models, selectedIndex: chosen >= 0 ? chosen : Math.max(0, turns.length - 1) };
}
