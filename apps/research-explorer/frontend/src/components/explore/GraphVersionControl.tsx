import React from "react";
import { useExplorerStore } from "../../stores/useExplorerStore";
import type { GraphSummaryResponse } from "../../types/explorer";

/** One switch between the enriched graph and the frozen v4 layer, with the size of the one shown. */
export const GraphVersionControl: React.FC<{ summary?: GraphSummaryResponse }> = ({ summary }) => {
  const { graphVersionMode, setGraphVersionMode, supportsEnriched } = useExplorerStore();
  const current = !supportsEnriched ? "v4" : graphVersionMode;
  const matches = summary && (summary.graph_mode || "v4") === current;
  const options = [
    { id: "enriched" as const, label: "Enriched", testId: "graph-version-enriched", hint: "The enriched graph: v4 plus methods, tasks and datasets extracted from text" },
    { id: "v4" as const, label: "v4", testId: "v4-switch", hint: "Only the frozen release v4 layer" },
  ];
  const choose = (id: "enriched" | "v4", node?: HTMLElement | null) => {
    setGraphVersionMode(id);
    node?.focus();
  };
  return (
    <>
      <div
        className="seg"
        role="radiogroup"
        aria-label="Graph version"
        onKeyDown={(e) => {
          if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key) || !supportsEnriched) return;
          e.preventDefault();
          const next = current === "v4" ? "enriched" : "v4";
          choose(next, e.currentTarget.querySelector<HTMLElement>(`[data-version="${next}"]`));
        }}
      >
        {options.map((o) => (
          <button
            key={o.id}
            type="button"
            role="radio"
            aria-checked={current === o.id}
            data-active={current === o.id}
            data-version={o.id}
            data-testid={o.testId}
            tabIndex={current === o.id ? 0 : -1}
            disabled={!supportsEnriched}
            title={supportsEnriched ? o.hint : "This server has only the frozen release v4 database"}
            onClick={() => choose(o.id)}
          >
            {o.label}
          </button>
        ))}
      </div>
      <span
        data-testid="graph-version-badge"
        className="explore-version"
        title={`Graph version ${summary?.graph_version || "unavailable"}${summary?.graph_version?.startsWith("release-") ? " (frozen v4 release, D040)" : ""}. All versions are listed on About.`}
      >
        {matches ? `${summary.total_nodes.toLocaleString("en")} nodes · ${summary.total_edges.toLocaleString("en")} links` : "…"}
      </span>
    </>
  );
};
