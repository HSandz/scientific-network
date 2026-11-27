import React, { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp } from "lucide-react";
import { navigatorApi } from "../../lib/navigatorApi";
import { subjectName } from "../../lib/names";
import { fmtPct, momentumT, readPalette, rowHue } from "../../lib/thermal";
import { displayMomentum, momentumSentence, MOMENTUM_WORD } from "../../config/display";
import { HeatCells } from "../charts/charts";
import { EntityDot, ErrorLine, LoadingLine, MomentumChip, PageHead } from "../ui/primitives";

const KINDS: Array<[string, string]> = [
  ["", "All"],
  ["Topic", "Topics"],
  ["Method", "Methods"],
  ["Task", "Tasks"],
  ["Dataset", "Datasets"],
];
const HEAT_T: Record<string, number> = { rising: 0.7, emerging: 0.8, stable: 0, declining: -0.7 };
const YEARS = ["2021", "2022", "2023", "2024", "2025"];
type SortCol = "name" | "kind" | "total_papers" | "recent_share" | "cagr";

/** Sortable subject table across topics, methods, tasks and datasets. */
export const TopicsIndex: React.FC<{
  onSelect: (id: string) => void;
  onShowInGraph?: (id: string, name?: string) => void;
}> = ({ onSelect, onShowInGraph }) => {
  const [kind, setKind] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortCol>("total_papers");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const q = useQuery({
    queryKey: ["nav-subjects", kind, search],
    queryFn: ({ signal }) => navigatorApi.listSubjects({ kind: kind || undefined, q: search, limit: 100 }, signal),
    placeholderData: (prev) => prev,
  });

  const toggleSort = (col: SortCol) => {
    if (sortBy === col) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortBy(col);
      setSortDir(col === "name" || col === "kind" ? "asc" : "desc");
    }
  };

  const rows = useMemo(() => {
    const items = [...(q.data?.items || [])];
    const dir = sortDir === "asc" ? 1 : -1;
    items.sort((a, b) => {
      if (sortBy === "name") return dir * subjectName(a.name, a.kind).localeCompare(subjectName(b.name, b.kind));
      if (sortBy === "kind") return dir * a.kind.localeCompare(b.kind) || a.name.localeCompare(b.name);
      return dir * ((a[sortBy] ?? 0) - (b[sortBy] ?? 0));
    });
    return items;
  }, [q.data, sortBy, sortDir]);

  const p = readPalette();
  const SortIcon: React.FC<{ col: SortCol }> = ({ col }) =>
    sortBy === col ? (sortDir === "asc" ? <ArrowUp className="w-3 h-3" /> : <ArrowDown className="w-3 h-3" />) : null;

  return (
    <>
      <PageHead title="Topics" sub="Topics, methods, tasks and datasets across AAAI and IJCAI (2021–2025)" />
      <div className="controls" role="group" aria-label="Filters">
        <div className="seg" role="group" aria-label="Kind of subject">
          {KINDS.map(([k, label]) => (
            <button key={label} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>
              {label}
            </button>
          ))}
        </div>
        <label className="control control-grow">
          <span className="sr-only">Find a subject</span>
          <input
            className="field-input"
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find a topic, method, task or dataset…"
            data-testid="topics-search"
          />
        </label>
      </div>
      {q.isLoading && <LoadingLine />}
      {q.isError && <ErrorLine error={q.error} onRetry={() => q.refetch()} />}
      {q.data && (
        <>
          <p className="note">
            {q.data.total > rows.length
              ? `Showing ${rows.length} of ${q.data.total.toLocaleString("en")}. Search to narrow the table.`
              : `${q.data.total.toLocaleString("en")} matching subjects.`}
          </p>
          <div className="table-scroll ui-card" style={{ padding: 0, overflow: "auto", marginTop: 14 }}>
            <table className="data topics-table" data-testid="topics-table">
              <thead>
                <tr>
                  <th>
                    <button type="button" className="th-sort" onClick={() => toggleSort("name")}>
                      Subject <SortIcon col="name" />
                    </button>
                  </th>
                  <th>
                    <button type="button" className="th-sort" onClick={() => toggleSort("kind")}>
                      Kind <SortIcon col="kind" />
                    </button>
                  </th>
                  <th className="num">
                    <button type="button" className="th-sort" onClick={() => toggleSort("total_papers")}>
                      Papers <SortIcon col="total_papers" />
                    </button>
                  </th>
                  <th style={{ minWidth: 136 }}>2021–2025 share</th>
                  <th className="num">
                    <button type="button" className="th-sort" onClick={() => toggleSort("recent_share")}>
                      2024–2025 <SortIcon col="recent_share" />
                    </button>
                  </th>
                  <th>
                    <button type="button" className="th-sort" onClick={() => toggleSort("cagr")}>
                      Momentum <SortIcon col="cagr" />
                    </button>
                  </th>
                  {onShowInGraph && <th className="num">Graph</th>}
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => {
                  const t = HEAT_T[s.class] ?? momentumT(0, 1, s.class);
                  const shares = s.shares || [];
                  const disp = displayMomentum(s.class, shares);
                  return (
                    <tr key={s.id}>
                      <td>
                        <button type="button" className="rowlink" onClick={() => onSelect(s.id)} data-testid="subject-row">
                          <EntityDot kind={s.kind} /> {subjectName(s.name, s.kind)}
                        </button>
                      </td>
                      <td className="muted">{s.kind}</td>
                      <td className="num">{s.total_papers.toLocaleString("en")}</td>
                      <td>
                        {shares.length ? (
                          <div style={{ display: "grid", gridTemplateColumns: `repeat(${shares.length}, minmax(16px, 1fr))`, gap: 3, maxWidth: 160 }}>
                            <HeatCells shares={shares.map((v) => v * 100)} hue={rowHue(t, p)} years={YEARS.slice(0, shares.length)} size="sm" />
                          </div>
                        ) : (
                          "–"
                        )}
                      </td>
                      <td className="num">{fmtPct(s.recent_share * 100)}</td>
                      <td>
                        <MomentumChip
                          cls={s.class}
                          t={t}
                          label={MOMENTUM_WORD[disp]}
                          title={momentumSentence(s.class, shares)}
                        />
                      </td>
                      {onShowInGraph && (
                        <td className="num">
                          <button
                            type="button"
                            className="quiet-btn"
                            onClick={() => onShowInGraph(s.id, subjectName(s.name, s.kind))}
                            data-testid={`show-in-graph-${s.id}`}
                          >
                            Show in graph
                          </button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
};
