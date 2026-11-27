/**
 * Minimal path router for the Research Network Explorer.
 *
 * Ask is home (/, with ?thread=<id> for a stored conversation); the graph is /explore.
 * Older URLs (/ask, /ask/<id>, /table, /pulse, /groups, /map, /?tab=..., and / links that
 * carry graph parameters) canonicalize with replaceState.
 */
import { useSyncExternalStore } from "react";
import type { WorkspaceTab } from "../types/explorer";

export type PageKey =
  | "explore"
  | "trends"
  | "topics"
  | "organizations"
  | "communities"
  | "network"
  | "ask"
  | "node"
  | "about";

export interface Route {
  page: PageKey;
  /** "table", "release", or a conversation, subject, organization, community or node id. */
  param: string | null;
  path: string;
  search: string;
}

const ROUTE_EVENT = "rtn:navigate";

function decode(s: string | undefined): string | null {
  if (!s) return null;
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}

export function pathFor(page: PageKey, param?: string | null): string {
  if (page === "ask") {
    return param ? `/?thread=${encodeURIComponent(param)}` : "/";
  }
  const base = `/${page}`;
  if (!param) return base;
  // Keep ":" readable in ids such as method:Q3621696; encode everything else that needs it.
  return `${base}/${encodeURIComponent(param).replace(/%3A/gi, ":")}`;
}

export function parsePath(pathname: string, search = ""): Route {
  const parts = pathname.replace(/^\/+|\/+$/g, "").split("/").filter(Boolean);
  const head = parts[0] || "";
  const rest = parts.length > 1 ? decode(parts.slice(1).join("/")) : null;
  const path = pathname || "/";
  if (head === "explore" || head === "table") {
    const table = head === "table" || rest === "table";
    return { page: "explore", param: table ? "table" : null, path, search };
  }
  const aliases: Record<string, PageKey> = {
    pulse: "trends",
    trends: "trends",
    topics: "topics",
    groups: "organizations",
    organizations: "organizations",
    map: "communities",
    communities: "communities",
    network: "network",
    node: "node",
    about: "about",
  };
  const page = aliases[head];
  if (page) return { page, param: rest, path, search };
  const thread = head === "ask" ? rest : new URLSearchParams(search).get("thread");
  return { page: "ask", param: thread, path, search };
}

/** Map an old `?tab=` value (or explorer-only parameters) to a canonical path. */
export function legacyTabToPath(
  tab: string | null,
  ids: { subject?: string | null; group?: string | null; community?: string | null; node?: string | null } = {},
): string | null {
  switch (tab) {
    case "graph":
      return "/explore";
    case "table":
      return "/explore/table";
    case "analytics":
      return "/network/release";
    case "pulse":
    case "trends":
      return "/trends";
    case "subjects":
      return ids.subject ? pathFor("topics", ids.subject) : "/topics";
    case "groups":
      return ids.group ? pathFor("organizations", ids.group) : "/organizations";
    case "communities":
      return ids.community ? pathFor("communities", ids.community) : "/communities";
    case "network":
      return "/network";
    case "ask":
      return "/";
    case "node360":
      return ids.node ? pathFor("node", ids.node) : "/node";
    case "about":
      return "/about";
    default:
      return null;
  }
}

/** Query parameters that only the graph reads. A "/" link carrying one is an old graph link. */
const GRAPH_PARAMS = [
  "v", "view", "mode", "limit", "preset", "community", "sector", "cross_sector", "country",
  "venue", "topic", "min_support", "min_weight", "year_min", "year_max", "layout",
  "edge_filter", "node", "edge", "scope", "center", "graph",
];

function withQuery(path: string, sp: URLSearchParams, hash: string): string {
  const qs = sp.toString();
  return `${path}${qs ? `?${qs}` : ""}${hash}`;
}

/** Return the canonical URL if the given path/query uses a legacy route or parameter, else null. */
export function canonicalRedirectUrl(pathname: string, search = "", hash = ""): string | null {
  const parts = pathname.replace(/^\/+|\/+$/g, "").split("/").filter(Boolean);
  const head = parts[0] || "";
  const rest = parts.length > 1 ? parts.slice(1).join("/") : null;
  const sp = new URLSearchParams(search);

  if (head === "ask") {
    if (rest) sp.set("thread", decode(rest) as string);
    return withQuery("/", sp, hash);
  }
  if (head === "table") {
    return withQuery("/explore/table", sp, hash);
  }
  if (head === "pulse") {
    return `/trends${hash}`;
  }
  if (head === "groups") {
    return `${rest ? `/organizations/${rest}` : "/organizations"}${hash}`;
  }
  if (head === "map") {
    return `${rest ? `/communities/${rest}` : "/communities"}${hash}`;
  }

  // "/" and "/explore" may carry the older ?tab= and ?view= forms.
  const atRoot = head === "";
  if (!atRoot && !(head === "explore" && !rest)) return null;
  const tab = sp.get("tab");
  let target: string | null = null;
  if (tab) {
    target = legacyTabToPath(tab) || "/explore";
    sp.delete("tab");
  } else if (sp.has("view")) {
    try {
      const v = JSON.parse(sp.get("view") || "{}");
      target = legacyTabToPath(typeof v.workspaceTab === "string" ? v.workspaceTab : "graph") || "/explore";
    } catch {
      target = "/explore";
    }
    if (target === "/") target = "/explore";
  } else if (atRoot && GRAPH_PARAMS.some((key) => sp.has(key))) {
    target = "/explore";
  }
  if (!target) return null;
  const keepQs = target.startsWith("/explore") || target.startsWith("/network/release");
  const full = keepQs ? withQuery(target, sp, hash) : `${target}${hash}`;
  const cur = `${pathname || "/"}${search}${hash}`;
  return full === cur ? null : full;
}

/**
 * On first load, rewrite legacy URLs to canonical paths (replaceState, so Back still works).
 * Graph parameters stay in the query string when landing on Explore, Table or Release analysis.
 */
export function normalizeLegacyUrl(): void {
  if (typeof window === "undefined") return;
  const next = canonicalRedirectUrl(window.location.pathname, window.location.search, window.location.hash);
  if (next) {
    window.history.replaceState(window.history.state, "", next);
  }
}

export function titleForRoute(r: Route): string {
  const suffix = "AI Research Network Explorer";
  switch (r.page) {
    case "explore":
      return r.param === "table" ? `Table · ${suffix}` : `Explore · ${suffix}`;
    case "trends":
      return `Trends · ${suffix}`;
    case "topics":
      return r.param ? `Topic profile · ${suffix}` : `Topics · ${suffix}`;
    case "organizations":
      return r.param ? `Organization profile · ${suffix}` : `Organizations · ${suffix}`;
    case "communities":
      return r.param ? `Community profile · ${suffix}` : `Communities · ${suffix}`;
    case "network":
      return r.param === "release" ? `Release v4 analysis · ${suffix}` : `Network metrics · ${suffix}`;
    case "ask":
      return `Ask · ${suffix}`;
    case "node":
      return `Entity profile · ${suffix}`;
    case "about":
      return `About · ${suffix}`;
  }
}

function snapshot(): string {
  if (typeof window === "undefined") return "/";
  return `${window.location.pathname}${window.location.search}`;
}

function subscribe(cb: () => void): () => void {
  window.addEventListener("popstate", cb);
  window.addEventListener(ROUTE_EVENT, cb);
  return () => {
    window.removeEventListener("popstate", cb);
    window.removeEventListener(ROUTE_EVENT, cb);
  };
}

let cachedKey = "";
let cachedRoute: Route = parsePath("/");

export function currentRoute(): Route {
  const key = snapshot();
  if (key !== cachedKey) {
    cachedKey = key;
    cachedRoute = parsePath(window.location.pathname, window.location.search);
  }
  return cachedRoute;
}

export function useRoute(): Route {
  useSyncExternalStore(subscribe, snapshot, () => "/");
  return currentRoute();
}

export function navigate(to: string, opts: { replace?: boolean; keepScroll?: boolean } = {}): void {
  if (typeof window === "undefined") return;
  const u = new URL(to, window.location.origin);
  const canon = canonicalRedirectUrl(u.pathname, u.search, u.hash);
  const finalTo = canon ?? to;
  const cur = snapshot();
  if (finalTo === cur) return;
  if (opts.replace) window.history.replaceState(null, "", finalTo);
  else window.history.pushState(null, "", finalTo);
  window.dispatchEvent(new Event(ROUTE_EVENT));
  if (!opts.keepScroll) {
    document.getElementById("main-content")?.scrollTo?.({ top: 0 });
    window.scrollTo?.({ top: 0 });
  }
}

/** Anchor click handler: left-click without modifiers navigates in-app, others open normally. */
export function linkClick(e: React.MouseEvent<HTMLAnchorElement>, to: string): void {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  navigate(to);
}

/** Store tab for each page, so the Explorer's internal tab logic keeps working. */
export function tabForRoute(r: Route): WorkspaceTab {
  switch (r.page) {
    case "explore":
      return r.param === "table" ? "table" : "graph";
    case "trends":
      return "trends";
    case "topics":
      return "subjects";
    case "organizations":
      return "groups";
    case "communities":
      return "communities";
    case "network":
      return r.param === "release" ? "analytics" : "network";
    case "ask":
      return "ask";
    case "node":
      return "node360";
    case "about":
      return "about";
  }
}

/** Path for a store tab (used when Explorer code calls setWorkspaceTab directly). */
export function pathForTab(
  tab: WorkspaceTab,
  ids: { subject?: string | null; group?: string | null; community?: string | null; node?: string | null },
): string {
  return legacyTabToPath(tab, ids) || "/";
}
