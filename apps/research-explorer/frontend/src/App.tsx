import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ExploreToolbar } from "./components/explore/ExploreToolbar";
import { useQuery } from "@tanstack/react-query";
import { resolveGraphSupport } from "./lib/apiStatus";
import { useHealth } from "./components/shell/StaleApiNotice";
import { AppShell } from "./components/shell/AppShell";
import { setDockOpen } from "./components/ask/AskDock";
import { useAskSession } from "./lib/askSession";
import { explorerApi } from "./lib/api";
import { exploreFocusHandler, queueExploreFocus } from "./lib/exploreBridge";
import {
  canonicalRedirectUrl,
  currentRoute,
  linkClick,
  navigate,
  normalizeLegacyUrl,
  parsePath,
  pathFor,
  pathForTab,
  tabForRoute,
  titleForRoute,
  useRoute,
  type Route,
} from "./lib/router";
import { useExplorerStore } from "./stores/useExplorerStore";
import type { WorkspaceTab } from "./types/explorer";
import { DashboardOnly } from "./components/analytics/DashboardNavigation";

const ExplorePage = React.lazy(() => import("./components/explore/ExplorePage").then((m) => ({ default: m.ExplorePage })));
const AnalyticsView = React.lazy(() => import("./components/analytics/AnalyticsView").then((m) => ({ default: m.AnalyticsView })));
const TrendsPage = React.lazy(() => import("./components/navigator/TrendsPage").then((m) => ({ default: m.TrendsPage })));
const SubjectPage = React.lazy(() => import("./components/navigator/SubjectPage").then((m) => ({ default: m.SubjectPage })));
const GroupsPage = React.lazy(() => import("./components/navigator/GroupsPage").then((m) => ({ default: m.GroupsPage })));
const CommunitiesPage = React.lazy(() => import("./components/navigator/CommunitiesPage").then((m) => ({ default: m.CommunitiesPage })));
const NetworkSciencePage = React.lazy(() => import("./components/navigator/NetworkSciencePage").then((m) => ({ default: m.NetworkSciencePage })));
const AskWorkspace = React.lazy(() => import("./components/ask/AskWorkspace").then((m) => ({ default: m.AskWorkspace })));
const Node360Page = React.lazy(() => import("./components/navigator/Node360Page").then((m) => ({ default: m.Node360Page })));
const AboutDataPage = React.lazy(() => import("./components/navigator/AboutDataPage").then((m) => ({ default: m.AboutDataPage })));
const UnifiedSearchModal = React.lazy(() => import("./components/search/UnifiedSearchModal").then((m) => ({ default: m.UnifiedSearchModal })));
const CaveatsModal = React.lazy(() => import("./components/modals/CaveatsModal").then((m) => ({ default: m.CaveatsModal })));

/** Network has two views: the enriched graph's network science and the frozen v4 release analysis. */
const NetworkViews: React.FC<{ current: "enriched" | "release" }> = ({ current }) => (
  <nav className={`network-views ${current === "release" ? "network-views--bleed" : ""}`} aria-label="Network views">
    <div className="seg">
      {(
        [
          ["enriched", "Enriched graph", pathFor("network")],
          ["release", "Release graph (v4) analysis", pathFor("network", "release")],
        ] as const
      ).map(([key, label, href]) => (
        <a
          key={key}
          href={href}
          aria-current={current === key ? "page" : undefined}
          aria-pressed={current === key}
          data-testid={`network-view-${key}`}
          onClick={(e) => linkClick(e, href)}
        >
          {label}
        </a>
      ))}
    </div>
  </nav>
);

/** v4 dashboard sections with no counterpart on the enriched Network page. */
const RELEASE_ONLY_SECTIONS = ["robustness", "sectors", "trajectories"];
const ABOUT_RELEASE_SECTIONS = ["quality"];

const PathFinderModal = React.lazy(() => import("./components/modals/PathFinderModal").then((m) => ({ default: m.PathFinderModal })));
const CompareModal = React.lazy(() => import("./components/modals/CompareModal").then((m) => ({ default: m.CompareModal })));

const EXPLORE_TABS = new Set<WorkspaceTab>(["graph", "table"]);

/** Apply a route to the store: page tab plus the selected subject, group, community or node. */
function applyRouteToStore(r: Route) {
  const s = useExplorerStore.getState();
  const tab = tabForRoute(r);
  const patch: Partial<ReturnType<typeof useExplorerStore.getState>> = {};
  if (r.page === "topics" && r.param !== s.selectedSubjectId && r.param) patch.selectedSubjectId = r.param;
  if (r.page === "organizations" && r.param !== s.selectedGroupId) patch.selectedGroupId = r.param;
  if (r.page === "communities" && r.param !== s.selectedCommunityId) patch.selectedCommunityId = r.param;
  if (r.page === "node" && r.param && r.param !== s.node360Id) patch.node360Id = r.param;
  if (Object.keys(patch).length) useExplorerStore.setState(patch);
  if (s.workspaceTab !== tab) s.setWorkspaceTab(tab);
}

/** The path the store currently describes, or null when the route already matches it. */
function pathFromStore(r: Route): string | null {
  const s = useExplorerStore.getState();
  const tab = s.workspaceTab;
  if (tabForRoute(r) === tab) {
    // Same page: follow id changes made inside a page (openSubject, openGroup, …).
    if (tab === "subjects" && s.selectedSubjectId && s.selectedSubjectId !== r.param) return pathFor("topics", s.selectedSubjectId);
    if (tab === "groups" && (s.selectedGroupId || null) !== (r.param || null)) return pathFor("organizations", s.selectedGroupId);
    if (tab === "communities" && (s.selectedCommunityId || null) !== (r.param || null)) return pathFor("communities", s.selectedCommunityId);
    if (tab === "node360" && s.node360Id && s.node360Id !== r.param) return pathFor("node", s.node360Id);
    return null;
  }
  if (tab === "pulse") return "/trends";
  const path = pathForTab(tab, {
    subject: s.selectedSubjectId,
    group: s.selectedGroupId,
    community: s.selectedCommunityId,
    node: s.node360Id,
  });
  // Moving between Graph and Table sub-views keeps the Explorer's query string.
  if (EXPLORE_TABS.has(tab) && r.page === "explore") return `${path}${r.search}`;
  return path;
}

function focusComposer() {
  const route = currentRoute();
  // Chosen by route: a page that is being replaced can stay in the DOM, hidden, while the next loads.
  const box = document.getElementById(route.page === "ask" ? "ask-input" : "ask-dock-input");
  if (box) {
    box.focus();
    return;
  }
  // The question box takes focus when it appears. Phones have no side pane, so go to Ask.
  useAskSession.getState().setWantsFocus(true);
  if (window.matchMedia("(max-width: 768px)").matches) navigate(pathFor("ask"));
  else setDockOpen(route, true);
}

let booted = false;
function bootOnce() {
  if (booted) return;
  booted = true;
  normalizeLegacyUrl();
  useExplorerStore.getState().hydrateFromUrl();
  applyRouteToStore(parsePath(window.location.pathname, window.location.search));
}

export const App: React.FC = () => {
  bootOnce();
  const route = useRoute();
  const searchModalOpen = useExplorerStore((s) => s.searchModalOpen);
  const caveatsModalOpen = useExplorerStore((s) => s.caveatsModalOpen);
  const pathFinderOpen = useExplorerStore((s) => s.pathFinderOpen);
  const compareModalOpen = useExplorerStore((s) => s.compareModalOpen);
  const darkMode = useExplorerStore((s) => s.darkMode);
  const graphVersionMode = useExplorerStore((s) => s.graphVersionMode);
  const syncCapabilities = useExplorerStore((s) => s.syncCapabilities);
  const openSubject = useExplorerStore((s) => s.openSubject);
  const openGroup = useExplorerStore((s) => s.openGroup);
  const openCommunity = useExplorerStore((s) => s.openCommunity);
  const openNode360 = useExplorerStore((s) => s.openNode360);
  const shellRef = useRef<HTMLDivElement>(null);
  const [, force] = useState(0);
  const anyModalOpen = searchModalOpen || pathFinderOpen || compareModalOpen || caveatsModalOpen;

  // Development-only instrumentation for correctness/performance regression checks.
  if (import.meta.env.DEV) (window as any).__explorerStore = useExplorerStore;

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
    force((n) => n + 1); // charts read colours from CSS variables
  }, [darkMode]);

  // Route → store + legacy path redirect + document title on every navigation.
  useLayoutEffect(() => {
    const canon = canonicalRedirectUrl(window.location.pathname, window.location.search, window.location.hash);
    if (canon) {
      navigate(canon, { replace: true, keepScroll: true });
      return;
    }
    applyRouteToStore(route);
  }, [route]);

  useEffect(() => {
    document.title = titleForRoute(route);
  }, [route]);

  // Store → route: pages and Explorer code still call openSubject / setWorkspaceTab.
  useEffect(
    () =>
      useExplorerStore.subscribe((s, prev) => {
        if (
          s.workspaceTab === prev.workspaceTab &&
          s.selectedSubjectId === prev.selectedSubjectId &&
          s.selectedGroupId === prev.selectedGroupId &&
          s.selectedCommunityId === prev.selectedCommunityId &&
          s.node360Id === prev.node360Id
        )
          return;
        const next = pathFromStore(currentRoute());
        if (next) navigate(next);
      }),
    [],
  );

  // Ctrl/Cmd+K opens search. "/" moves to the question box, opening the conversation if needed.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        useExplorerStore.getState().setSearchModalOpen(true);
      } else if (!anyModalOpen && !typing && e.key === "/") {
        e.preventDefault();
        focusComposer();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [anyModalOpen]);

  // Background inert while a dialog is open.
  useEffect(() => {
    const el = shellRef.current;
    if (!el) return;
    if (anyModalOpen) {
      el.setAttribute("inert", "");
      el.setAttribute("aria-hidden", "true");
    } else {
      el.removeAttribute("inert");
      el.removeAttribute("aria-hidden");
    }
  }, [anyModalOpen]);

  // Move focus to the page on navigation so keyboard and screen-reader users land on content.
  const lastPath = useRef<string | null>(null);
  useEffect(() => {
    const key = `${route.page}/${route.param || ""}`;
    const prev = lastPath.current;
    lastPath.current = key;
    if (prev === null || prev === key) return;
    if (route.page === "ask" || route.page === "explore") return;
    document.getElementById("main-content")?.focus({ preventScroll: true });
  }, [route.page, route.param]);

  const summaryQuery = useQuery({
    queryKey: ["graph-summary", graphVersionMode],
    queryFn: () => explorerApi.getSummary(graphVersionMode),
    staleTime: 300_000,
  });

  const health = useHealth();
  const support = resolveGraphSupport(health.data, summaryQuery.data);

  useEffect(() => {
    if (support.supportsEnriched !== null) syncCapabilities(support.supportsEnriched);
    useExplorerStore.setState({ capabilityConflict: support.conflict });
  }, [support.supportsEnriched, support.conflict, syncCapabilities]);

  const isGraphWorkspace = route.page === "explore";
  const isRelease = route.page === "network" && route.param === "release";
  const fullBleed = route.page === "ask" || isGraphWorkspace || isRelease;

  const releaseSummaryQuery = useQuery({
    queryKey: ["graph-summary", "v4"],
    queryFn: () => explorerApi.getSummary("v4"),
    enabled: isRelease || route.page === "about" || route.page === "network",
    staleTime: 300_000,
  });
  const releaseSummary = releaseSummaryQuery.data || summaryQuery.data;

  /** Drill-down: show a bounded neighbourhood in Graph. */
  const focusInGraph = (id: string, name?: string) => {
    const state = useExplorerStore.getState();
    const isEnrichedSubject =
      id.startsWith("method:") || id.startsWith("task:") || id.startsWith("dataset:");
    if (isEnrichedSubject && state.supportsEnriched && state.graphVersionMode === "v4") {
      state.setGraphVersionMode("enriched");
    }
    state.setViewMode(
      isEnrichedSubject
        ? "heterogeneous"
        : id.startsWith("researcher:")
          ? "researchers"
          : id.startsWith("organization:")
            ? "organizations"
            : id.startsWith("paper:")
              ? "citations"
              : "heterogeneous",
    );
    state.resetFilters();
    state.setEdgeFilterMode("all");
    queueExploreFocus({ nodeId: id, name, replace: true });
    state.setWorkspaceTab("graph");
  };

  const fallback = <p role="status" className="loading-line view">Loading…</p>;

  let page: React.ReactNode;
  switch (route.page) {
    case "explore":
      page = <ExplorePage />;
      break;
    case "ask":
      page = <AskWorkspace />;
      break;
    case "trends":
      page = <div className="view"><TrendsPage onOpenSubject={openSubject} onShowInGraph={focusInGraph} /></div>;
      break;
    case "topics":
      page = (
        <div className="view">
          <SubjectPage
            subjectId={route.param}
            onSelectSubject={openSubject}
            onOpenGroup={openGroup}
            onOpenCommunity={openCommunity}
            onOpenNode360={openNode360}
            onShowInGraph={focusInGraph}
          />
        </div>
      );
      break;
    case "organizations":
      page = <div className="view"><GroupsPage selectedGroupId={route.param} onSelectGroup={openGroup} onOpenNode360={openNode360} onShowInGraph={focusInGraph} /></div>;
      break;
    case "communities":
      page = <div className="view"><CommunitiesPage selectedCommunityId={route.param} onSelectCommunity={openCommunity} onOpenNode360={openNode360} onShowInGraph={focusInGraph} /></div>;
      break;
    case "network":
      page = isRelease ? (
        <div className="release-wrap">
        {/* Saved views, sharing, paths, compare and caveats stay reachable from the v4 analysis. */}
        <ExploreToolbar summary={releaseSummary} displayedNodes={[]} displayedEdges={[]} leading={<NetworkViews current="release" />} menuOnly />
        <AnalyticsView
          summary={releaseSummary}
          onFocusNodeInGraph={focusInGraph}
        />
        </div>
      ) : (
        <div className="view">
          <NetworkSciencePage
            onOpenNode360={openNode360}
            releaseSections={
              <React.Suspense fallback={fallback}>
                <DashboardOnly.Provider value={RELEASE_ONLY_SECTIONS}>
                  <AnalyticsView summary={releaseSummary} onFocusNodeInGraph={focusInGraph} />
                </DashboardOnly.Provider>
              </React.Suspense>
            }
          />
        </div>
      );
      break;
    case "node":
      page = <div className="view"><Node360Page nodeId={route.param} onSelectNode={openNode360} onShowInExplore={focusInGraph} /></div>;
      break;
    case "about":
      page = (
        <div className="view">
          <AboutDataPage
            releaseQuality={
              <React.Suspense fallback={fallback}>
                <DashboardOnly.Provider value={ABOUT_RELEASE_SECTIONS}>
                  <AnalyticsView summary={releaseSummary} onFocusNodeInGraph={focusInGraph} />
                </DashboardOnly.Provider>
              </React.Suspense>
            }
          />
        </div>
      );
      break;
  }

  return (
    <>
      <div ref={shellRef} data-testid="workspace-shell" className="contents">
        <AppShell route={route} fullBleed={fullBleed} candidate={health.data?.release_status === "candidate-staging"}>
          <React.Suspense fallback={fallback}>{page}</React.Suspense>
        </AppShell>
      </div>
      <React.Suspense fallback={null}>
        {searchModalOpen && (
          <UnifiedSearchModal
            onFocusNodeInGraph={(id, name) =>
              isGraphWorkspace && exploreFocusHandler()
                ? exploreFocusHandler()?.(id, name)
                : focusInGraph(id, name)
            }
          />
        )}
        {caveatsModalOpen && <CaveatsModal summary={summaryQuery.data} />}
        {pathFinderOpen && <PathFinderModal />}
        {compareModalOpen && <CompareModal />}
      </React.Suspense>
    </>
  );
};
