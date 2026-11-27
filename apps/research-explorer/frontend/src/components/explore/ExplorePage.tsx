import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { effectiveSlice } from "../../lib/effectiveGraph";
import { OVERVIEW_PRESET, overviewSize, overviewToView } from "../../lib/subjectOverview";
import { LeftSidebar } from "../filters/LeftSidebar";
import { RightInspector } from "../inspector/RightInspector";
import { ExploreToolbar } from "./ExploreToolbar";
import { explorerApi } from "../../lib/api";
import { LoadError } from "../ui/LoadError";
import { useHealth } from "../shell/StaleApiNotice";
import { canvasMessage } from "../../lib/errors";
import { registerExploreFocusHandler, takeExploreFocus } from "../../lib/exploreBridge";
import { useExplorerStore } from "../../stores/useExplorerStore";
import { GraphEdge, GraphNode } from "../../types/explorer";

const SigmaGraphCanvas = React.lazy(() => import("../graph/SigmaGraphCanvas").then((m) => ({ default: m.SigmaGraphCanvas })));
const TableView = React.lazy(() => import("../table/TableView").then((m) => ({ default: m.TableView })));

/** No left app rail remains in the unified graph-first shell. */
const railWidth = (_viewport: number) => 0;

/**
 * Explore: the Sigma graph Explorer (v4 behaviour unchanged) inside the Navigator shell.
 * Graph and Table are sub-views; Paths, Compare and Caveats are tools in its toolbar.
 */
export const ExplorePage: React.FC = () => {
  const {
    workspaceTab,
    setWorkspaceTab,
    graphVersionMode,
    viewMode,
    filters,
    extraNodes,
    extraEdges,
    graphViewScope,
    edgeFilterMode,
    leftSidebarOpen,
    setLeftSidebarOpen,
    rightSidebarOpen,
    setRightSidebarOpen,
    searchModalOpen,
    pathFinderOpen,
    compareModalOpen,
    caveatsModalOpen,
    selectNode,
    mergeSubgraph,
    enterEgoView,
    setExpansionError,
  } = useExplorerStore();

  const [isExpanding, setIsExpanding] = useState(false);
  const prevViewportWidthRef = useRef<number>(
    typeof window !== "undefined" ? window.innerWidth - railWidth(window.innerWidth) : 1440,
  );
  const anyModalOpen = searchModalOpen || pathFinderOpen || compareModalOpen || caveatsModalOpen;

  // Fold static rails cleanly across responsive breakpoint transitions
  useEffect(() => {
    const handleResize = () => {
      // Thresholds are for the Explore area, so the shell's rail width is taken off on desktop.
      const w = window.innerWidth - railWidth(window.innerWidth);
      const prevW = prevViewportWidthRef.current;
      prevViewportWidthRef.current = w;

      const state = useExplorerStore.getState();
      // Crossing from desktop (>= 1024) down to tablet/phone (< 1024):
      // close the filter panel rather than letting it become a blocking drawer.
      if (prevW >= 1024 && w < 1024 && state.leftSidebarOpen) {
        state.setLeftSidebarOpen(false);
      } else if (
        w >= 1024 &&
        w < 1264 &&
        state.leftSidebarOpen &&
        state.rightSidebarOpen
      ) {
        // At 1024–1263px the filter panel and the inspector would cover most of the graph.
        state.setLeftSidebarOpen(false);
      }
    };

    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  // Escape closes the Explorer drawers when no dialog is open
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || anyModalOpen || e.defaultPrevented) return;
      if (rightSidebarOpen) {
        e.preventDefault();
        setRightSidebarOpen(false);
        return;
      }
      if (leftSidebarOpen && window.innerWidth < 1024) {
        e.preventDefault();
        setLeftSidebarOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [anyModalOpen, leftSidebarOpen, rightSidebarOpen, setLeftSidebarOpen, setRightSidebarOpen]);

  const capabilityConflict = useExplorerStore((s) => s.capabilityConflict);

  const summaryQuery = useQuery({
    queryKey: ["graph-summary", graphVersionMode],
    queryFn: () => explorerApi.getSummary(graphVersionMode),
    staleTime: 300_000,
  });

  const viewQueryParams = useMemo(() => {
    return {
      graph: graphVersionMode,
      limit: filters.limit,
      community_id: filters.communityId || undefined,
      sector: filters.sector || undefined,
      cross_sector_only: filters.crossSectorOnly || undefined,
      country_code: filters.countryCode || undefined,
      year_min: filters.yearMin,
      year_max: filters.yearMax,
      venue: filters.venue || undefined,
      topic_id: filters.topicId || undefined,
      min_support: filters.minSupport,
      min_weight: filters.minWeight,
      include_isolates: filters.includeIsolates || undefined,
      include_topics: filters.includeTopics || undefined,
      preset: viewMode === "heterogeneous" ? filters.preset : undefined,
      node_labels:
        viewMode === "heterogeneous" && filters.preset === "custom"
          ? filters.nodeLabels
          : undefined,
      relations:
        viewMode === "heterogeneous" && filters.preset === "custom"
          ? filters.relations
          : undefined,
    };
  }, [graphVersionMode, viewMode, filters]);

  // The default enriched view has its own small endpoint; every other view is a graph slice.
  const overview =
    viewMode === "heterogeneous" && graphVersionMode === "enriched" && filters.preset === OVERVIEW_PRESET;
  const health = useHealth();
  const [size] = useState(() => overviewSize(window.innerWidth));

  const viewQuery = useQuery({
    queryKey: ["view-subgraph", graphVersionMode, viewMode, overview ? size : viewQueryParams],
    // The overview exists only on the enriched graph, so it waits to hear what the server has.
    enabled: workspaceTab === "graph" && (!overview || health.data?.supports_enriched === true || health.isError),
    queryFn: ({ signal }) =>
      overview
        ? explorerApi.getOverview(size, signal).then((data) => overviewToView(data, size.methods < 12))
        : explorerApi.getViewSubgraph(viewMode, viewQueryParams, signal),
    staleTime: 60_000,
  });

  // Derive authoritative graph slice according to active graph scope & presentation filters
  const effectiveGraph = useMemo(() => {
    let rawNodes: GraphNode[] = [];
    let rawEdges: GraphEdge[] = [];

    if (
      graphViewScope.kind === "ego" ||
      graphViewScope.kind === "path" ||
      graphViewScope.kind === "walk"
    ) {
      // In isolated Ego, Path, or Walk view, display only the bounded neighborhood or path steps
      rawNodes = extraNodes;
      rawEdges = extraEdges;
    } else {
      // Overview view: base view subgraph + any appended expansion nodes
      const baseNodes =
        viewMode === "heterogeneous" &&
        filters.preset === "custom" &&
        (!filters.nodeLabels.length || !filters.relations.length)
          ? []
          : viewQuery.data?.nodes || [];
      const baseEdges = baseNodes.length ? viewQuery.data?.edges || [] : [];

      if (extraNodes.length === 0 && extraEdges.length === 0) {
        rawNodes = baseNodes;
        rawEdges = baseEdges;
      } else {
        const nodeMap = new Map<string, GraphNode>();
        for (const n of baseNodes) nodeMap.set(n.id, n);
        for (const n of extraNodes) nodeMap.set(n.id, n);

        const edgeMap = new Map<string, GraphEdge>();
        for (const e of baseEdges) edgeMap.set(e.edge_id, e);
        for (const e of extraEdges) edgeMap.set(e.edge_id, e);

        rawNodes = Array.from(nodeMap.values());
        rawEdges = Array.from(edgeMap.values());
      }
    }

    rawNodes = rawNodes.slice(0, 250);
    return {
      ...effectiveSlice(rawNodes, rawEdges, edgeFilterMode),
      rawNodes,
      rawEdges,
    };
  }, [
    graphViewScope.kind,
    extraNodes,
    extraEdges,
    viewQuery.data,
    edgeFilterMode,
    viewMode,
    filters,
  ]);

  const expansionController = useRef<AbortController | null>(null);
  const requestKey = JSON.stringify([
    viewMode,
    filters,
    edgeFilterMode,
    graphViewScope.kind,
  ]);
  const requestKeyRef = useRef(requestKey);
  requestKeyRef.current = requestKey;
  useEffect(() => {
    expansionController.current?.abort();
    setIsExpanding(false);
  }, [requestKey]);
  useEffect(() => () => expansionController.current?.abort(), []);

  // Expand 1-hop neighborhood of any entity (even outside top-100 illustration)
  const handleExpandNode = useCallback(
    async (nodeId: string, replace = false, exploreAll = false) => {
      expansionController.current?.abort();
      const controller = new AbortController();
      expansionController.current = controller;
      const key = requestKeyRef.current;
      const current = useExplorerStore.getState();
      try {
        setIsExpanding(true);
        setExpansionError(null);
        if (exploreAll) {
          current.setViewMode("heterogeneous");
          current.updateFilters({ preset: "custom" });
          setExpansionError({
            message:
              "Switched to all relationship types. Retry to load this neighborhood in the new scope.",
            nodeId,
            replace,
          });
          return;
        }
        if (
          current.viewMode === "heterogeneous" &&
          current.filters.preset === "custom" &&
          (!current.filters.nodeLabels.length ||
            !current.filters.relations.length)
        ) {
          setExpansionError({
            message:
              "Select at least one label and predicate before expanding.",
            nodeId,
            replace,
          });
          return;
        }
        const params: Record<string, unknown> = {
          graph: current.graphVersionMode,
          limit: 60,
          year_min: current.filters.yearMin,
          year_max: current.filters.yearMax,
          venue: current.filters.venue || undefined,
          sector: current.filters.sector || undefined,
          community_id: current.filters.communityId || undefined,
          country_code: current.filters.countryCode || undefined,
          topic_id: current.filters.topicId || undefined,
          cross_sector_only: current.filters.crossSectorOnly || undefined,
        };
        if (
          current.viewMode === "researchers" ||
          current.viewMode === "organizations"
        ) {
          params.relations = [
            current.viewMode === "researchers"
              ? "COAUTHORED_WITH"
              : "COLLABORATED_WITH",
          ];
          params.node_labels = [
            current.viewMode === "researchers" ? "Researcher" : "Organization",
          ];
          params.min_support = current.filters.minSupport;
          params.min_weight = current.filters.minWeight;
        } else if (current.viewMode === "citations") {
          params.relations = ["CITES"];
          params.node_labels = ["Paper"];
        } else if (current.filters.preset === "custom") {
          params.relations = current.filters.relations;
          params.node_labels = current.filters.nodeLabels;
        }
        const res = await explorerApi.getNodeNeighbors(
          nodeId,
          params,
          controller.signal,
        );
        if (controller.signal.aborted || key !== requestKeyRef.current) return;
        if (replace) {
          const camera = document.querySelector<HTMLElement>(
            '[data-testid="sigma-canvas-container"]',
          )?.dataset.camera;
          enterEgoView(
            res.center_node,
            res.nodes,
            res.edges,
            camera ? JSON.parse(camera) : null,
            params,
          );
        } else {
          mergeSubgraph(res.nodes, res.edges, false, nodeId);
          selectNode(nodeId, res.center_node.name);
        }
      } catch (err) {
        if (controller.signal.aborted || key !== requestKeyRef.current) return;
        setExpansionError({
          message: canvasMessage(err),
          nodeId,
          replace,
        });
      } finally {
        if (expansionController.current === controller) setIsExpanding(false);
      }
    },
    [enterEgoView, mergeSubgraph, selectNode, setExpansionError],
  );

  // A restored scope must fetch its graph, not just restore its heading.
  useEffect(() => {
    if (extraNodes.length) return;
    if (graphViewScope.kind === "ego" && graphViewScope.centerId) {
      void handleExpandNode(graphViewScope.centerId, true);
    }
    if (graphViewScope.kind === "path" && graphViewScope.pathData?.mode) {
      const p = graphViewScope.pathData;
      let active = true;
      explorerApi
        .findPath({
          source_id: p.sourceId,
          target_id: p.targetId,
          mode: p.mode!,
          max_hops: p.maxHops || 4,
        })
        .then((res) => {
          if (!active) return;
          if (res.found) useExplorerStore.getState().enterPathView(res);
          else
            setExpansionError({
              message: "Shared path unavailable under the recorded traversal.",
              nodeId: p.sourceId,
              replace: false,
            });
        })
        .catch((err) => {
          if (active)
            setExpansionError({
              message: canvasMessage(err),
              nodeId: p.sourceId,
              replace: false,
            });
        });
      return () => {
        active = false;
      };
    }
  }, [
    graphViewScope.kind,
    graphViewScope.centerId,
    graphViewScope.pathData,
    extraNodes.length,
    handleExpandNode,
    setExpansionError,
  ]);

  // Focus an entity in the Graph tab (from Search, Table, Trends, Topics, Organizations, or Analytics)
  const handleFocusNodeInGraph = useCallback(
    (nodeId: string, name?: string) => {
      setWorkspaceTab("graph");
      const current = useExplorerStore.getState();
      const isEnrichedEntity =
        nodeId.startsWith("method:") ||
        nodeId.startsWith("task:") ||
        nodeId.startsWith("dataset:");
      if (isEnrichedEntity && current.supportsEnriched && current.graphVersionMode === "v4") {
        current.setGraphVersionMode("enriched");
      }
      if (isEnrichedEntity) {
        current.setViewMode("heterogeneous");
      } else if (
        nodeId.startsWith("researcher:") &&
        current.viewMode !== "researchers"
      ) {
        current.setViewMode("researchers");
      } else if (
        nodeId.startsWith("organization:") &&
        current.viewMode !== "organizations"
      ) {
        current.setViewMode("organizations");
      } else if (
        nodeId.startsWith("paper:") &&
        current.viewMode !== "citations"
      ) {
        current.setViewMode("citations");
      }
      selectNode(nodeId, name);
      const alreadyOnCanvas = effectiveGraph.nodes.some((n) => n.id === nodeId);
      if (!alreadyOnCanvas) {
        void handleExpandNode(nodeId, false);
      }
    },
    [setWorkspaceTab, selectNode, effectiveGraph.nodes, handleExpandNode],
  );


  useEffect(() => {
    registerExploreFocusHandler(handleFocusNodeInGraph);
    return () => registerExploreFocusHandler(null);
  }, [handleFocusNodeInGraph]);

  // Run a focus request queued by another page (e.g. Network's release analysis).
  useEffect(() => {
    const req = takeExploreFocus();
    if (!req) return;
    const state = useExplorerStore.getState();
    state.selectNode(req.nodeId, req.name);
    void handleExpandNode(req.nodeId, req.replace);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="explore-page" data-testid="page-explore">
      <ExploreToolbar summary={summaryQuery.data} displayedNodes={effectiveGraph.nodes} displayedEdges={effectiveGraph.edges} />
      {summaryQuery.isError && (
        <LoadError testId="summary-error" error={summaryQuery.error} onRetry={() => void summaryQuery.refetch()} />
      )}
      {capabilityConflict && (
        <p role="status" className="api-notice" data-testid="graph-version-conflict">
          {capabilityConflict}
        </p>
      )}
      <div className={`flex-1 flex min-h-0 overflow-hidden relative z-0 ${rightSidebarOpen ? "has-inspector" : ""}`}>
        {workspaceTab === "graph" && (
          <LeftSidebar summary={summaryQuery.data} availableCommunities={viewQuery.data?.available_communities || []} />
        )}
        <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden bg-ground">
          {useExplorerStore.getState().shareNotice && (
            <p role="status" className="p-2 text-xs">
              {useExplorerStore.getState().shareNotice}
            </p>
          )}
          {workspaceTab === "graph" && (
            <React.Suspense fallback={<p role="status" className="p-5">Loading graph renderer…</p>}>
              <SigmaGraphCanvas
                viewData={viewQuery.data}
                nodes={effectiveGraph.nodes}
                edges={effectiveGraph.edges}
                rawEdgesCount={effectiveGraph.rawEdges.length}
                isLoading={graphViewScope.kind !== "walk" && viewQuery.isPending}
                error={viewQuery.error as Error | null}
                onRetry={() => {
                  void viewQuery.refetch();
                }}
                onExpandNode={handleExpandNode}
                isExpanding={isExpanding}
              />
            </React.Suspense>
          )}
          {workspaceTab === "table" && (
            <React.Suspense fallback={<p role="status" className="p-5">Loading table…</p>}>
              <TableView onFocusNodeInGraph={handleFocusNodeInGraph} />
            </React.Suspense>
          )}
        </div>
        <RightInspector
          displayedNodes={effectiveGraph.nodes}
          displayedEdges={effectiveGraph.edges}
          onExpandNode={handleExpandNode}
          isExpanding={isExpanding}
        />
      </div>
    </div>
  );
};
