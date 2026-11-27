/** "Ask about this": put an entity in the question box, opening the conversation if need be. */
import { useAskSession, type AskChip } from "../../lib/askSession";
import { currentRoute, navigate, pathFor } from "../../lib/router";
import { setDockOpen } from "./AskDock";

export function askAboutEntity(entity: AskChip): void {
  const session = useAskSession.getState();
  session.setChip(entity);
  session.setWantsFocus(true);
  const route = currentRoute();
  if (route.page === "ask") return;
  // Phones have no dock: the Ask tab is the conversation.
  if (window.matchMedia("(max-width: 768px)").matches) navigate(pathFor("ask", session.threadId || undefined));
  else setDockOpen(route, true);
}
