/**
 * The Explore inspector card over the Ask canvas. It keeps its own selection, so Explore's
 * canvas and selection stay as they were left; actions that need Explore take you there.
 */
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { graphModelToCanvasSubgraph, type GraphModel } from "../../lib/askModel";
import { useHealth } from "../shell/StaleApiNotice";
import { queueExploreFocus } from "../../lib/exploreBridge";
import { navigate } from "../../lib/router";
import { useExplorerStore } from "../../stores/useExplorerStore";

const RightInspector = React.lazy(() => import("../inspector/RightInspector").then((m) => ({ default: m.RightInspector })));

export const WalkInspector: React.FC<{ nodeId: string; graph: GraphModel | null; onSelect: (id: string) => void; onClose: () => void }> = ({ nodeId, graph, onSelect, onClose }) => {
  const [history, setHistory] = useState<string[]>([]);
  const [edgeId, setEdgeId] = useState<string | null>(null);
  const health = useHealth();
  const version = health.data?.observed_graph_versions?.[0] || "";
  // What is "displayed" for the card here is the walk: its links and neighbours.
  const walk = useMemo(() => (graph ? graphModelToCanvasSubgraph(graph, version) : null), [graph, version]);
  useEffect(() => setEdgeId(null), [nodeId]);
  const select = useCallback(
    (next: string | null) => {
      if (!next) return onClose();
      setHistory((h) => [...h, nodeId]);
      onSelect(next);
    },
    [nodeId, onSelect, onClose],
  );
  const openExplore = (id: string, replace = false) => {
    queueExploreFocus({ nodeId: id, replace });
    navigate("/explore");
  };
  return (
    <React.Suspense fallback={null}>
      <RightInspector
        displayedNodes={walk?.nodes || []}
        displayedEdges={walk?.edges || []}
        isExpanding={false}
        onExpandNode={openExplore}
        controller={{
          rightSidebarOpen: true,
          selectedNodeId: nodeId,
          selectedEdgeId: edgeId,
          // The walk is read from the enriched graph.
          graphVersionMode: "enriched",
          viewMode: "heterogeneous",
          selectionHistory: [...history, nodeId].map((id) => ({ type: "node" as const, id, label: id })),
          goBackSelection: () => {
            const previous = history[history.length - 1];
            if (!previous) return;
            setHistory((h) => h.slice(0, -1));
            onSelect(previous);
          },
          selectNode: select,
          selectEdge: (id: string | null) => setEdgeId(id),
          clearSelection: onClose,
          setRightSidebarOpen: (open: boolean) => !open && onClose(),
          setWorkspaceTab: () => {},
          setViewMode: (mode) => {
            useExplorerStore.getState().setViewMode(mode);
            navigate("/explore");
          },
          setPathFinderOpen: (open: boolean) => {
            useExplorerStore.getState().selectNode(nodeId);
            useExplorerStore.getState().setPathFinderOpen(open);
            navigate("/explore");
          },
          setCompareModalOpen: (open: boolean, left?: string, right?: string) => {
            useExplorerStore.getState().setCompareModalOpen(open, left, right);
            navigate("/explore");
          },
        }}
      />
    </React.Suspense>
  );
};
