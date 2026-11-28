import { exportGraph, csv, download } from "../../lib/exportGraph";
import { makeViewSpec } from "../../lib/viewSpec";
import React, { useState } from "react";
import { ToolbarPopover } from "../ui/ToolbarPopover";
import { GraphVersionControl } from "./GraphVersionControl";
import { OVERVIEW_PRESET } from "../../lib/subjectOverview";
import { useMediaQuery } from "../../lib/useMediaQuery";
import {
  ChevronDown,
  SlidersHorizontal,
  GitBranch,
  Scale,
  AlertTriangle,
  Share2,
  Download,
  PanelRight,
  Check,
  Maximize2,
  Minimize2,
  MoreHorizontal,
} from "lucide-react";
import { useExplorerStore } from "../../stores/useExplorerStore";
import {
  GraphEdge,
  GraphNode,
  GraphSummaryResponse,
  LayoutMode,
  ViewMode,
  WorkspaceTab,
} from "../../types/explorer";

const PROJECTION_TABS: Array<{ id: ViewMode; label: string }> = [
  { id: "heterogeneous", label: "Knowledge Graph" },
  { id: "organizations", label: "Orgs" },
  { id: "researchers", label: "Researchers" },
  { id: "citations", label: "Citations" },
];

const SLICES_ENRICHED = [
  { id: OVERVIEW_PRESET, label: "Methods, tasks and datasets" },
  { id: "methods_tasks_datasets", label: "Papers with methods, tasks and datasets" },
  { id: "organizations_and_methods", label: "Organizations and methods" },
  { id: "paper_methods_evaluation", label: "Papers and evaluations" },
];
const SLICES_ALL = [
  { id: "topic_taxonomy_ecosystem", label: "Core ecosystem (5 labels)" },
  { id: "researcher_paper_topic", label: "Researcher → Paper → Topic" },
  { id: "researcher_organization", label: "Researcher → Affiliation" },
  { id: "academia_industry_topics", label: "Cross-sector orgs" },
  { id: "paper_venue_citation", label: "Citation chains" },
  { id: "custom", label: "Custom slice" },
];
const PROJECTION_TITLES: Record<ViewMode, string> = {
  heterogeneous: "Knowledge graph",
  organizations: "Organization collaboration",
  researchers: "Researcher collaboration",
  citations: "Citations",
};

const LAYOUT_OPTIONS: Array<{ id: LayoutMode; label: string }> = [
  { id: "seeded", label: "Force" },
  { id: "concentric", label: "Radial" },
  { id: "circular", label: "Circle" },
];

interface ExploreToolbarProps {
  summary?: GraphSummaryResponse;
  displayedNodes: GraphNode[];
  displayedEdges: GraphEdge[];
  /** Shown first in the row, e.g. the Network page's view switcher. */
  leading?: React.ReactNode;
  /** On a page that is not the canvas: Paths, Compare and Graph | Table move into the … menu. */
  menuOnly?: boolean;
}


export const ExploreToolbar: React.FC<ExploreToolbarProps> = ({
  summary,
  displayedNodes,
  displayedEdges,
  leading,
  menuOnly = false,
}) => {
  const {
    workspaceTab,
    setWorkspaceTab,
    leftSidebarOpen,
    setLeftSidebarOpen,
    rightSidebarOpen,
    setRightSidebarOpen,
    canvasExpanded,
    setCanvasExpanded,
    graphVersionMode,
    viewMode,
    setViewMode,
    filters,
    updateFilters,
    layoutMode,
    setLayoutMode,
    selectedNodeId,
    selectedEdgeId,
    setPathFinderOpen,
    setCompareModalOpen,
    setCaveatsModalOpen,
    buildShareUrl,
    savedViews,
    saveCurrentView,
    applySavedView,
  } = useExplorerStore();

  const [bookmarkName, setBookmarkName] = useState("");
  const [shareFallback, setShareFallback] = useState<string | null>(null);
  const [copiedShare, setCopiedShare] = useState(false);
  /** Phones keep only the view, version, filters and … in the row. */
  const narrow = useMediaQuery("(max-width: 639px)");

  const handleShare = async () => {
    const url = buildShareUrl();
    window.history.replaceState({}, "", url);
    try {
      await navigator.clipboard.writeText(url);
      setCopiedShare(true);
      setTimeout(() => setCopiedShare(false), 2000);
    } catch {
      setCopiedShare(false);
      setShareFallback(url);
    }
  };

  const handleExportSubgraphJson = () => {
    const payload = exportGraph(
      displayedNodes,
      displayedEdges,
      makeViewSpec(useExplorerStore.getState()),
      summary,
    );
    download(
      JSON.stringify(payload, null, 2),
      "scientific-network-slice.json",
      "application/json",
    );
  };
  const handleExportNodesCsv = () => {
    download(
      csv(displayedNodes as unknown as Record<string, unknown>[], [
        "id",
        "label",
        "name",
        "score",
        "displayed_degree",
        "displayed_neighbor_count",
        "displayed_strength",
        "year",
        "sector",
        "country_code",
        "venue",
      ]),
      "scientific-network-nodes.csv",
      "text/csv",
    );
  };
  const handleExportEdgesCsv = () => {
    download(
      csv(displayedEdges.map(e => ({ ...e,
        in_window_support_count: e.properties.in_window_support_count,
        in_window_support_paper_ids: JSON.stringify(e.properties.in_window_support_paper_ids || []),
        weight_scope: "full_period",
        evidence_ids: JSON.stringify(e.evidence_ids),
      })) as unknown as Record<string, unknown>[], [
        "edge_id",
        "source",
        "target",
        "relation",
        "directed",
        "symmetric",
        "support_count",
        "fractional_weight",
        "weight_scope",
        "in_window_support_count",
        "in_window_support_paper_ids",
        "evidence_ids",
        "evidence_kind",
        "method_version",
        "graph_version",
        "validation_status",
      ]),
      "scientific-network-edges.csv",
      "text/csv",
    );
  };

  const tabs: Array<{ id: WorkspaceTab; label: string }> = [
    { id: "graph", label: "Graph" },
    { id: "table", label: "Table" },
  ];


  const hasActiveSelection = Boolean(selectedNodeId || selectedEdgeId);
  const edgePrecisionPct =
    typeof summary?.quality?.edge_precision === "number"
      ? `${(summary.quality.edge_precision * 100).toFixed(1)}%`
      : null;

  const slices = graphVersionMode === "enriched" ? [...SLICES_ENRICHED, ...SLICES_ALL] : SLICES_ALL;
  const viewName =
    viewMode === "heterogeneous"
      ? slices.find((s) => s.id === filters.preset)?.label || PROJECTION_TITLES.heterogeneous
      : PROJECTION_TITLES[viewMode];
  const changeSlice = (p: string) =>
    updateFilters({
      preset: p,
      ...(p !== "researcher_paper_topic" && p !== "methods_tasks_datasets" && p !== "paper_methods_evaluation"
        ? { venue: "", topicId: "", yearMin: 2021, yearMax: 2025 }
        : {}),
      ...(p !== "researcher_organization" && p !== "organizations_and_methods" ? { sector: "" } : {}),
    });

  const viewSwitch = (
    <div className="seg" role="group" aria-label="Explore view">
      {tabs.map((t) => {
        const active = workspaceTab === t.id;
        return (
          <button
            key={t.id}
            type="button"
            onClick={() => setWorkspaceTab(t.id)}
            data-testid={`tab-${t.id}`}
            aria-pressed={active}
            data-active={active}
          >
            {t.label}
          </button>
        );
      })}
    </div>
  );

  const layoutSelect = (
    <label className="explore-layout">
      <span>Layout</span>
      <select
        aria-label="Graph layout"
        value={layoutMode}
        onChange={(e) => setLayoutMode(e.target.value as LayoutMode)}
        data-testid="toolbar-layout-select"
      >
        {LAYOUT_OPTIONS.map((lm) => (
          <option key={lm.id} value={lm.id}>
            {lm.label}
          </option>
        ))}
      </select>
    </label>
  );

  const item = "toolbar-menu-item";

  return (
    <div className="explore-toolbar" role="group" aria-label="Explore tools" data-testid="explore-toolbar">
      {leading}
      {workspaceTab === "graph" && (
        <ToolbarPopover
          panelLabel="What the graph shows"
          buttonProps={{
            className: "explore-tool explore-view-button",
            title: viewName,
            "data-testid": "open-view-menu",
          }}
          button={
            <>
              <span className="explore-view-name">{viewName}</span>
              <ChevronDown className="w-4 h-4 shrink-0" aria-hidden="true" />
            </>
          }
        >
          {(close) => (
            <div className="space-y-3 p-3 w-[320px] max-w-full">
              <div>
                <p className="toolbar-menu-title">Projection</p>
                <div className="seg explore-projections" role="radiogroup" aria-label="Projection switcher">
                  {PROJECTION_TABS.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      role="radio"
                      aria-checked={viewMode === m.id}
                      data-active={viewMode === m.id}
                      onClick={() => setViewMode(m.id)}
                      data-testid={`mode-${m.id}`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
              </div>
              {viewMode === "heterogeneous" && (
                <label className="block">
                  <span className="toolbar-menu-title">Knowledge graph slice</span>
                  <select
                    value={filters.preset}
                    onChange={(e) => {
                      changeSlice(e.target.value);
                      close();
                    }}
                    className="ledger-input w-full text-[13px]"
                    data-testid="toolbar-preset-select"
                  >
                    {slices.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          )}
        </ToolbarPopover>
      )}

      {workspaceTab !== "analytics" && <GraphVersionControl summary={summary} />}

      {workspaceTab === "graph" && !narrow && layoutSelect}
      {workspaceTab === "graph" && (
        <button
          type="button"
          onClick={() => setLeftSidebarOpen(!leftSidebarOpen)}
          data-testid="toggle-left-sidebar"
          aria-label="Filters"
          aria-expanded={leftSidebarOpen}
          title={leftSidebarOpen ? "Hide filters" : "Show filters"}
          className={`explore-tool ${leftSidebarOpen ? "is-on" : ""}`}
        >
          <SlidersHorizontal className="w-4 h-4" />
          {!narrow && <span>Filters</span>}
        </button>
      )}

      {!narrow && <div className="explore-toolbar-spacer" />}
      {!menuOnly && (<>
      <button
        type="button"
        onClick={() => setPathFinderOpen(true)}
        data-testid="open-path-finder"
        className="explore-tool hidden xl:inline-flex"
        title="Find the shortest connections between two entities"
      >
        <GitBranch className="w-4 h-4" />
        <span>Paths</span>
      </button>
      <button
        type="button"
        onClick={() => setCompareModalOpen(true)}
        data-testid="open-compare-modal"
        className="explore-tool hidden xl:inline-flex"
        title="Compare two researchers or organizations side by side"
      >
        <Scale className="w-4 h-4" />
        <span>Compare</span>
      </button>
      </>)}
      {!narrow && !menuOnly && viewSwitch}

      {(hasActiveSelection || rightSidebarOpen) && (
        <button
          type="button"
          onClick={() => setRightSidebarOpen(!rightSidebarOpen)}
          data-testid="toggle-right-inspector"
          aria-label="Toggle detail inspector"
          aria-expanded={rightSidebarOpen}
          className={`explore-tool-icon hidden sm:inline-flex ${rightSidebarOpen ? "is-on" : ""}`}
          title={rightSidebarOpen ? "Hide details" : "Show selected details"}
        >
          <PanelRight className="w-4 h-4" />
        </button>
      )}

      <ToolbarPopover
        align="end"
        panelLabel="Caveats, saving, export and more"
        buttonProps={{
          className: "explore-tool-icon",
          "aria-label": "More: caveats, saving and export",
          title: "Caveats, save, share, export and more",
          "data-testid": "open-export-menu",
        }}
        button={<MoreHorizontal className="w-4 h-4" />}
      >
        {(close) => (
          <div className="w-64 max-w-full py-1.5">
            {(narrow || menuOnly) && (
              <div className="px-3 pb-2 mb-1 border-b border-rule flex flex-wrap items-center gap-2">
                {viewSwitch}
                {workspaceTab === "graph" && layoutSelect}
              </div>
            )}
            <div className={menuOnly ? undefined : "xl:hidden"}>
              <button type="button" className={item} onClick={() => { close(); setPathFinderOpen(true); }}>
                <GitBranch className="w-3.5 h-3.5 text-muted" />
                <span>Shortest-path finder</span>
              </button>
              <button type="button" className={item} onClick={() => { close(); setCompareModalOpen(true); }}>
                <Scale className="w-3.5 h-3.5 text-muted" />
                <span>Compare entities</span>
              </button>
            </div>
            <button
              type="button"
              className={item}
              data-testid="open-caveats-modal"
              onClick={() => { close(); setCaveatsModalOpen(true); }}
            >
              <AlertTriangle className="w-3.5 h-3.5 text-[var(--warning)]" />
              <span>
                Quality and caveats
                {edgePrecisionPct ? ` (edge precision ${edgePrecisionPct}, AI-assessed)` : ""}
              </span>
            </button>

            <div className="px-3 py-2 my-1 border-y border-rule">
              <label htmlFor="workspace-bookmark-name" className="block text-xs font-medium text-muted mb-1">Save workspace</label>
              <div className="flex gap-1">
                <input id="workspace-bookmark-name" value={bookmarkName}
                  onChange={e => setBookmarkName(e.target.value)}
                  placeholder="Workspace name" maxLength={100}
                  className="ledger-input min-w-0 flex-1 h-8 text-xs" />
                <button type="button" disabled={!bookmarkName.trim()}
                  data-testid="save-workspace-bookmark"
                  className="ledger-btn h-8 text-xs disabled:opacity-50"
                  onClick={() => { saveCurrentView(bookmarkName.trim()); setBookmarkName(""); close(); }}>Save</button>
              </div>
              {savedViews.length > 0 && <div className="mt-2 space-y-1" aria-label="Saved workspaces">
                {savedViews.map(view => <button key={view.id} type="button"
                  className="block w-full text-left text-xs py-1.5 px-1 rounded hover:bg-raised truncate"
                  onClick={() => { applySavedView(view); close(); }}>
                  Restore {view.name}
                </button>)}
              </div>}
            </div>

            <button type="button" onClick={handleShare} data-testid="share-view-btn" className={item}>
              {copiedShare ? (
                <Check className="w-3.5 h-3.5 text-[var(--positive)]" />
              ) : (
                <Share2 className="w-3.5 h-3.5 text-muted" />
              )}
              <span>{copiedShare ? "Copied share link" : "Copy shareable URL"}</span>
            </button>
            {shareFallback && (
              <label className="block p-3 text-xs" role="alert">
                Clipboard unavailable. Select and copy this URL:
                <input
                  aria-label="Share URL to copy"
                  readOnly
                  value={shareFallback}
                  onFocus={(e) => e.target.select()}
                  className="w-full bg-ground p-2 mt-1"
                />
              </label>
            )}
            {workspaceTab !== "analytics" && (
              <>
              <button type="button" onClick={() => { handleExportEdgesCsv(); close(); }} data-testid="export-edges-csv" className={item}>
                <Download className="w-3.5 h-3.5 text-muted" />
                <span>Export displayed edges CSV</span>
              </button>
              <button type="button" onClick={() => { handleExportSubgraphJson(); close(); }} data-testid="export-subgraph-json" className={item}>
                <Download className="w-3.5 h-3.5 text-muted" />
                <span>Export subgraph JSON</span>
              </button>
              <button type="button" onClick={() => { handleExportNodesCsv(); close(); }} data-testid="export-subgraph-csv" className={item}>
                <Download className="w-3.5 h-3.5 text-muted" />
                <span>Export displayed nodes CSV</span>
              </button>
              </>
            )}
            {workspaceTab === "graph" && (
              <button type="button" className={`${item} border-t border-rule mt-1`} onClick={() => { setCanvasExpanded(!canvasExpanded); close(); }}>
                {canvasExpanded ? <Minimize2 className="w-3.5 h-3.5 text-muted" /> : <Maximize2 className="w-3.5 h-3.5 text-muted" />}
                <span>{canvasExpanded ? "Restore side panels" : "Focus full canvas"}</span>
              </button>
            )}
          </div>
        )}
      </ToolbarPopover>
    </div>
  );
};
