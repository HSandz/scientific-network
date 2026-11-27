/**
 * Minimal path router for the unified Research Network Explorer workspace.
 *
 * Graph is home (/). Legacy Navigator and single-page Explorer URLs (/explore, /pulse,
 * /groups, /map, /?tab=..., /?mode=..., /?view=...) canonicalize cleanly via replaceState.
 */
import { useSyncExternalStore } from "react";
import type { WorkspaceTab } from "../types/explorer";

export type PageKey =
  | "graph"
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
  /** Path parameter: "table", "release", conversation, subject, organization, community, or node id. */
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
  if (page === "graph") {
    return param === "table" ? "/table" : "/";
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
  if (head === "") {
    return { page: "graph", param: null, path: pathname || "/", search };
  }
  if (head === "table") {
    return { page: "graph", param: "table", path: pathname, search };
  }
  if (head === "explore") {
    return { page: "graph", param: rest === "table" ? "table" : null, path: pathname, search };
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
    ask: "ask",
    node: "node",
    about: "about",
  };
  const page = aliases[head] ?? "graph";
  return { page, param: page === "graph" ? null : rest, path: pathname || "/", search };
}

/** Map an old `?tab=` value (or explorer-only parameters) to a canonical path. */
export function legacyTabToPath(
  tab: string | null,
  ids: { subject?: string | null; group?: string | null; community?: string | null; node?: string | null } = {},
): string | null {
  switch (tab) {
    case "graph":
      return "/";
    case "table":
      return "/table";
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
      return "/ask";
    case "node360":
      return ids.node ? pathFor("node", ids.node) : "/node";
    case "about":
      return "/about";
    default:
      return null;
  }
}

/** Return the canonical URL if the given path/query uses a legacy route or tab param, else null. */
export function canonicalRedirectUrl(pathname: string, search = "", hash = ""): string | null {
  const parts = pathname.replace(/^\/+|\/+$/g, "").split("/").filter(Boolean);
  const head = parts[0] || "";
  const rest = parts.length > 1 ? parts.slice(1).join("/") : null;

  if (head === "explore") {
    const target = rest === "table" ? "/table" : "/";
    return `${target}${search}${hash}`;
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

  if (pathname !== "/" && pathname !== "") return null;
  const sp = new URLSearchParams(search);
  const tab = sp.get("tab");
  let target: string | null = null;
  if (tab) {
    target = legacyTabToPath(tab);
    sp.delete("tab");
  } else if (sp.has("view")) {
    try {
      const v = JSON.parse(sp.get("view") || "{}");
      target = legacyTabToPath(typeof v.workspaceTab === "string" ? v.workspaceTab : "graph") || "/";
    } catch {
      target = "/";
    }
  }
  if (!target) return null;
  const keepQs = target === "/" || target === "/table" || target.startsWith("/network/release");
  const qs = keepQs ? sp.toString() : "";
  const full = `${target}${qs ? `?${qs}` : ""}${hash}`;
  const cur = `${pathname || "/"}${search}${hash}`;
  return full === cur ? null : full;
}

/**
 * On first load, rewrite legacy URLs to canonical paths (replaceState, so Back still works).
 * Explorer parameters stay in the query string when landing on Graph, Table or Release analysis.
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
    case "graph":
      return r.param === "table" ? `Table · ${suffix}` : `Graph · ${suffix}`;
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
    case "graph":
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
