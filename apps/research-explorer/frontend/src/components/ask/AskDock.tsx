import React, { Suspense, useRef } from "react";
import { useAskSession } from "../../lib/askSession";
import { navigate, pathFor, useRoute, type Route } from "../../lib/router";
import { Icon } from "../shell/icons";

const Conversation = React.lazy(() => import("./Conversation").then((m) => ({ default: m.Conversation })));

/** Pages with room and reason for an open conversation on a wide screen. */
const OPEN_BY_DEFAULT = new Set(["trends", "topics", "organizations", "communities"]);
const WIDE = 1440;

export function isDockOpen(route: Route, pref: "open" | "closed" | null, exploreOpen: boolean): boolean {
  if (route.page === "explore") return exploreOpen;
  if (pref) return pref === "open";
  return OPEN_BY_DEFAULT.has(route.page) && window.innerWidth >= WIDE;
}

export function setDockOpen(route: Route, open: boolean): void {
  const session = useAskSession.getState();
  if (route.page === "explore") session.setExploreDockOpen(open);
  else session.setDockPref(open ? "open" : "closed");
}

/**
 * The conversation beside every page but Ask: a pane that folds to a 48px rail. It sits on
 * the right of the analysis pages and on the left of Explore, where Ask keeps it.
 * Phones have no dock; the Ask tab is the conversation.
 */
export const AskDock: React.FC = () => {
  const route = useRoute();
  const pref = useAskSession((s) => s.dockPref);
  const exploreOpen = useAskSession((s) => s.exploreDockOpen);
  const running = useAskSession((s) => s.live?.status === "running");
  const rail = useRef<HTMLButtonElement>(null);
  if (route.page === "ask") return null;
  const open = isDockOpen(route, pref, exploreOpen);
  const side = route.page === "explore" ? "is-left" : "is-right";
  const collapse = () => {
    setDockOpen(route, false);
    requestAnimationFrame(() => rail.current?.focus());
  };

  if (!open)
    return (
      <div className={`ask-rail ${side}`}>
        <button
          ref={rail}
          type="button"
          className="ask-rail-btn"
          onClick={() => {
            useAskSession.getState().setWantsFocus(true);
            setDockOpen(route, true);
          }}
          aria-expanded={false}
          aria-keyshortcuts="/"
          title="Open the conversation (/)"
          data-testid="open-ask-dock"
        >
          <Icon name="ask" size={18} strokeWidth={1.8} />
          <span>Ask</span>
          {running && <span className="spin" role="img" aria-label="An answer is being written" />}
        </button>
      </div>
    );

  return (
    <aside
      className={`ask-dock ${side}`}
      aria-label="Conversation"
      data-testid="ask-dock"
      onKeyDown={(e) => {
        if (e.key === "Escape") collapse();
      }}
    >
      <Suspense fallback={<p className="loading-line">Loading…</p>}>
        <Conversation
          placement="dock"
          onCollapse={collapse}
          onOpenEvidence={(turnId, footnote) => {
            const session = useAskSession.getState();
            session.showEvidence(turnId, footnote == null ? undefined : "Papers", footnote);
            navigate(pathFor("ask", session.threadId));
          }}
        />
      </Suspense>
    </aside>
  );
};
