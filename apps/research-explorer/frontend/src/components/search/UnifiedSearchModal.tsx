import React, { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { explorerApi } from "../../lib/api";
import { LABEL_COLORS } from "../../lib/colors";
import { navigatorApi } from "../../lib/navigatorApi";
import { displayName } from "../../lib/names";
import { navigate, pathFor } from "../../lib/router";
import { useModalDialog } from "../../lib/useModalDialog";
import { useExplorerStore } from "../../stores/useExplorerStore";
import { Icon } from "../shell/icons";

interface UnifiedSearchModalProps {
  onFocusNodeInGraph: (nodeId: string, name?: string) => void;
}

const ALL_LABELS = [
  "Researcher",
  "Organization",
  "Method",
  "Task",
  "Dataset",
  "Topic",
  "Paper",
  "Venue",
] as const;

const V4_LABELS = new Set(["Researcher", "Paper", "Organization", "Topic", "Venue"]);

const QUICK_SUGGESTIONS = [
  { label: "Bo An (bridge researcher)", query: "Bo An" },
  { label: "Diffusion models (method)", query: "diffusion" },
  { label: "Shanghai Jiao Tong University", query: "Shanghai Jiao Tong University" },
  { label: "Informer (top cited paper)", query: "Informer" },
  { label: "Representation learning (topic)", query: "Representation learning" },
];

function profilePathFor(id: string, label: string): string {
  if (["Method", "Task", "Dataset", "Topic"].includes(label)) return pathFor("topics", id);
  if (label === "Organization") return pathFor("organizations", id);
  return pathFor("node", id);
}

/**
 * Single search modal shared across every workspace tab, covering v4 core entities
 * as well as enriched Method, Task and Dataset nodes.
 */
export const UnifiedSearchModal: React.FC<UnifiedSearchModalProps> = ({
  onFocusNodeInGraph,
}) => {
  const open = useExplorerStore((s) => s.searchModalOpen);
  const setOpen = useExplorerStore((s) => s.setSearchModalOpen);
  const selectNode = useExplorerStore((s) => s.selectNode);
  const graphVersionMode = useExplorerStore((s) => s.graphVersionMode);
  const supportsEnriched = useExplorerStore((s) => s.supportsEnriched);
  const effectiveMode = supportsEnriched ? graphVersionMode : "v4";
  const visibleLabels =
    effectiveMode === "enriched"
      ? ALL_LABELS
      : (["Researcher", "Organization", "Topic", "Paper", "Venue"] as const);

  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [selectedLabel, setSelectedLabel] = useState<string>("");
  const [activeIndex, setActiveIndex] = useState<number>(-1);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const dialogRef = useModalDialog({
    isOpen: open,
    onClose: () => setOpen(false),
    initialFocusRef: inputRef,
  });

  useEffect(() => {
    if (open) {
      setQuery("");
      setDebounced("");
      setActiveIndex(-1);
    }
  }, [open]);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 150);
    return () => clearTimeout(t);
  }, [query]);

  const coreQuery = useQuery({
    queryKey: ["unified-search-core", effectiveMode, debounced, selectedLabel],
    queryFn: ({ signal }) =>
      explorerApi.search(
        {
          graph: effectiveMode,
          q: debounced,
          label: selectedLabel && (effectiveMode === "enriched" || V4_LABELS.has(selectedLabel)) ? [selectedLabel] : undefined,
          limit: 25,
        },
        signal,
      ),
    enabled:
      open &&
      debounced.length >= 1 &&
      (!selectedLabel || effectiveMode === "enriched" || V4_LABELS.has(selectedLabel)),
  });

  const enrichedQuery = useQuery({
    queryKey: ["unified-search-enriched", effectiveMode, debounced, selectedLabel],
    queryFn: () =>
      navigatorApi.searchEnriched({
        q: debounced,
        label: selectedLabel || undefined,
        limit: 25,
      }),
    enabled:
      open &&
      effectiveMode === "enriched" &&
      debounced.length >= 2 &&
      (!selectedLabel || !V4_LABELS.has(selectedLabel) || selectedLabel === "Organization" || selectedLabel === "Topic"),
  });

  const results = useMemo(() => {
    const byId = new Map<
      string,
      { id: string; name: string; label: string; subtitle?: string }
    >();
    const add = (item: { id: string; name: string; label: string; subtitle?: string }) => {
      if (selectedLabel && item.label !== selectedLabel) return;
      if (!byId.has(item.id)) byId.set(item.id, item);
    };
    for (const item of coreQuery.data?.results || []) {
      add({
        id: item.id,
        name: displayName(item.name, item.label),
        label: item.label,
        subtitle: item.subtitle ?? undefined,
      });
    }
    for (const item of enrichedQuery.data?.results || []) {
      add({
        id: item.id,
        name: displayName(item.name, item.label),
        label: item.label,
        subtitle: item.year ? String(item.year) : undefined,
      });
    }
    return Array.from(byId.values()).slice(0, 30);
  }, [coreQuery.data, enrichedQuery.data, selectedLabel]);

  useEffect(() => {
    setActiveIndex(-1);
  }, [debounced, selectedLabel, results.length]);

  const askInstead = () => {
    const q = query.trim();
    setOpen(false);
    navigate(q ? `${pathFor("ask")}?q=${encodeURIComponent(q)}` : pathFor("ask"));
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    // Keys pressed while an input method is composing belong to it, not to the list.
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    if (e.key === "ArrowDown" && results.length > 0) {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % results.length);
    } else if (e.key === "ArrowUp" && results.length > 0) {
      e.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? results.length - 1 : prev - 1));
    } else if (e.key === "Enter") {
      if (activeIndex >= 0 && activeIndex < results.length) {
        e.preventDefault();
        const item = results[activeIndex];
        selectNode(item.id, item.name);
        onFocusNodeInGraph(item.id, item.name);
        setOpen(false);
      } else if (query.trim() && results.length === 0 && !coreQuery.isLoading) {
        e.preventDefault();
        askInstead();
      }
    }
  };

  if (!open) return null;

  const isLoading = coreQuery.isFetching || enrichedQuery.isFetching;

  return (
    <div
      className="search-backdrop"
      onClick={() => setOpen(false)}
      data-testid="search-modal-backdrop"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="global-search-heading"
        tabIndex={-1}
        className="search-dialog"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={handleKeyDown}
        data-testid="search-modal"
      >
        <h2 id="global-search-heading" className="sr-only">
          Search entities, methods, organizations and papers
        </h2>

        <div className="search-dialog-input">
          <Icon name="search" size={18} strokeWidth={1.8} />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search researchers, organizations, methods, tasks, datasets, or papers…"
            data-testid="global-search-input"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              className="quiet-btn"
              style={{ fontSize: "0.75rem", padding: "3px 8px" }}
            >
              Clear
            </button>
          )}
          <button
            type="button"
            onClick={() => setOpen(false)}
            data-testid="close-search-modal"
            aria-label="Close search"
            className="quiet-btn"
            style={{ fontSize: "0.75rem", padding: "4px 8px" }}
          >
            Esc
          </button>
        </div>

        <div className="px-3 py-2 border-b border-border flex flex-wrap items-center gap-1.5 bg-ground">
          <button
            type="button"
            onClick={() => setSelectedLabel("")}
            className={`px-2 py-1 rounded-[5px] text-xs font-medium border ${
              selectedLabel === ""
                ? "bg-surface border-control text-ink font-semibold"
                : "bg-transparent border-border text-muted hover:text-ink"
            }`}
          >
            All types
          </button>
          {visibleLabels.map((lbl) => {
            const active = selectedLabel === lbl;
            return (
              <button
                key={lbl}
                type="button"
                onClick={() => setSelectedLabel(active ? "" : lbl)}
                data-testid={`search-filter-${lbl}`}
                className={`px-2 py-1 rounded-[5px] text-xs font-medium border flex items-center gap-1.5 ${
                  active
                    ? "bg-surface border-control text-ink font-semibold"
                    : "bg-transparent border-border text-muted hover:text-ink"
                }`}
              >
                <span
                  className="w-2 h-2 rounded-full"
                  style={{ backgroundColor: (LABEL_COLORS as Record<string, string>)[lbl] || "var(--muted)" }}
                />
                <span>{lbl}</span>
              </button>
            );
          })}
        </div>

        <div className="overflow-y-auto flex-1 divide-y divide-border px-2">
          {!debounced ? (
            <div className="p-3 space-y-2">
              <div className="text-xs font-semibold text-muted">Suggested queries</div>
              <div className="flex flex-wrap gap-1.5">
                {QUICK_SUGGESTIONS.map((s) => (
                  <button
                    key={s.query}
                    type="button"
                    onClick={() => setQuery(s.query)}
                    className="px-2.5 py-1.5 rounded-[5px] text-xs border border-border bg-paper text-ink hover:border-control"
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>
          ) : isLoading && results.length === 0 ? (
            <div className="py-10 text-center text-xs text-muted">Searching Neo4j graph…</div>
          ) : results.length === 0 ? (
            <div className="py-10 text-center text-xs text-muted">
              No matching entities found for &ldquo;{debounced}&rdquo;.
            </div>
          ) : (
            results.map((item, idx) => {
              const isItemActive = idx === activeIndex;
              return (
                <div
                  key={item.id}
                  data-testid={`search-result-${item.id}`}
                  className={`py-2.5 px-2 flex items-center justify-between gap-3 ${
                    isItemActive ? "bg-paper" : "hover:bg-paper/70"
                  }`}
                >
                  <div
                    className="min-w-0 flex-1 cursor-pointer"
                    onClick={() => {
                      selectNode(item.id, item.name);
                      onFocusNodeInGraph(item.id, item.name);
                      setOpen(false);
                    }}
                    data-testid="search-hit"
                  >
                    <div className="flex items-center gap-2">
                      <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-raised text-xs font-medium text-ink shrink-0">
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: (LABEL_COLORS as Record<string, string>)[item.label] || "#6e7681" }}
                        />
                        <span>{item.label}</span>
                      </span>
                      <span className="text-xs font-semibold text-ink truncate">
                        {item.name}
                      </span>
                    </div>
                    <div className="text-xs text-muted mt-0.5 flex items-center gap-2 truncate">
                      <span className="font-mono text-faint">{item.id}</span>
                      {item.subtitle && (
                        <>
                          <span>·</span>
                          <span>{item.subtitle}</span>
                        </>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => {
                        selectNode(item.id, item.name);
                        setOpen(false);
                        navigate(profilePathFor(item.id, item.label));
                      }}
                      data-testid={`search-inspect-${item.id}`}
                      className="ledger-btn h-7 px-2.5 text-xs"
                    >
                      Open page
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        onFocusNodeInGraph(item.id, item.name);
                        setOpen(false);
                      }}
                      data-testid={`search-focus-graph-${item.id}`}
                      className="ledger-btn ledger-btn-primary h-7 px-2.5 text-xs"
                    >
                      Show in graph
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>

        <div className="search-foot">
          {query.trim() ? (
            <button type="button" className="textlink" onClick={askInstead}>
              Ask &ldquo;{query.trim().slice(0, 60)}&rdquo;
            </button>
          ) : (
            <span className="muted text-xs">
              Queries the complete Neo4j database. Press Enter to focus in graph.
            </span>
          )}
          <span className="text-xs text-muted font-mono">↑↓ · Enter · Esc</span>
        </div>
      </div>
    </div>
  );
};
