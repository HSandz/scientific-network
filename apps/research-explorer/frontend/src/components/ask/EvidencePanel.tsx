import React, { useEffect, useMemo, useRef, useState } from "react";
import type { ChartSpec, Footnote, GNode, StepTable, TurnPresentation } from "../../lib/askModel";
import { formatCell, formatScore, graphModelToCanvasSubgraph } from "../../lib/askModel";
import { sortedOrder, tableCsv, type SortState } from "../../lib/tableData";
import { useHealth } from "../shell/StaleApiNotice";
import type { EvidenceTab } from "../../lib/askSession";
import { navigate } from "../../lib/router";
import { useExplorerStore } from "../../stores/useExplorerStore";
import { paperMeta, usePapers } from "../../lib/usePapers";
import { readPalette } from "../../lib/thermal";
import { BarList, Dumbbell, LineChart } from "../charts/charts";
import { WalkCanvas } from "./WalkCanvas";
import { OverviewMap } from "./OverviewMap";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { EntityDot } from "../ui/primitives";

const TABS: EvidenceTab[] = ["Graph", "Chart", "Table", "Papers"];

export type EvidenceData = TurnPresentation["evidence"];

/** What the canvas shows about the answer it belongs to. */
export interface CanvasState {
  running: boolean;
  status: string;
  /** The citation being pointed at, if it belongs to this answer. */
  citedNumber: number | null;
  selectedId: string | null;
  onPick: (node: GNode | null) => void;
  rightInset: number;
}

const unitFormat = (u: string) => (v: number) =>
  u === "pct" ? `${(v * 100).toFixed(1)}%` : u === "x" ? `${v.toFixed(1)}×` : u === "score" ? formatScore(v) : v.toLocaleString("en");

export const EvidencePanel: React.FC<{
  data: EvidenceData | null;
  stepTable?: StepTable;
  onClearStep?: () => void;
  tab: EvidenceTab;
  onTab: (t: EvidenceTab) => void;
  flash: { footnote: number; nonce: number } | null;
  canvas: CanvasState;
  /** The inspector card, over the canvas edge. */
  overlay?: React.ReactNode;
  /** Why there is no evidence, when that is a property of the selected turn. Replaces the overview. */
  emptyText?: string;
}> = ({ data, stepTable, onClearStep, tab, onTab, flash, canvas, overlay, emptyText }) => {
  const health = useHealth();
  /** The side canvas exists only on wide screens; narrower ones skip the overview. */
  const wide = useMediaQuery("(min-width: 1001px)");
  const emptyPane = (
    <div className="ev-empty">
      <EmptyGraphArt />
      <p data-testid="ev-empty-text">{emptyText || "The graph walk, charts, result rows and cited papers for an answer appear here."}</p>
    </div>
  );
  const exploreOverview = () => {
    const store = useExplorerStore.getState();
    if (store.graphViewScope.kind === "walk") store.restorePriorGraphScope();
    navigate("/explore");
  };
  const cited = (canvas.citedNumber != null && data?.targets[canvas.citedNumber]) || [];
  const graphTab = tab === "Graph" && !!data?.graph;
  /** Load the walk into Explore, where it can be expanded and each graph link inspected. */
  const openInExplore = () => {
    const version = health.data?.observed_graph_versions?.[0] || health.data?.expected_graph_version || "";
    const sub = graphModelToCanvasSubgraph(data!.graph!, version);
    useExplorerStore.getState().enterWalkView(sub.title, sub.nodes, sub.edges, sub.centerId);
    navigate("/explore");
  };
  const backToExplore = () => {
    const store = useExplorerStore.getState();
    if (store.graphViewScope.kind === "walk") store.restorePriorGraphScope();
    navigate("/explore");
  };
  /** An entity named in a chart or table that is also drawn on the graph can be shown there. */
  const showOnGraph = (id: string | null | undefined): (() => void) | undefined => {
    const node = id ? data?.graph?.nodes.find((n) => n.id === id) : undefined;
    return node
      ? () => {
          onTab("Graph");
          canvas.onPick(node);
        }
      : undefined;
  };
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const tabs: EvidenceTab[] = data?.excerpts.length ? [...TABS, "Excerpts"] : TABS;
  const counts: Record<EvidenceTab, string> = {
    Graph: data?.graph ? String(data.graph.nodes.length) : "",
    Chart: "",
    Table: data ? String((stepTable?.rows.length ?? data.tables.reduce((a, t) => a + t.rows.length, 0)) || "") : "",
    Papers: data ? String(new Set([...data.citedPaperIds, ...data.resultPaperIds]).size || "") : "",
    Excerpts: "",
  };
  const onKey = (e: React.KeyboardEvent, i: number) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft" && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    const n = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length;
    onTab(tabs[n]);
    tabRefs.current[n]?.focus();
  };

  return (
    <section className="evidence" aria-label="Evidence" data-testid="ask-evidence">
      <div className="ev-head">
        <h2 className="sr-only">Evidence</h2>
        <div className="tabs" role="tablist" aria-label="Evidence views">
          {tabs.map((t, i) => (
            <button
              key={t}
              ref={(el) => (tabRefs.current[i] = el)}
              type="button"
              role="tab"
              id={`ev-tab-${t}`}
              aria-selected={tab === t}
              aria-controls="ev-body"
              tabIndex={tab === t ? 0 : -1}
              disabled={!data}
              className="tab"
              onClick={() => onTab(t)}
              onKeyDown={(e) => onKey(e, i)}
              data-testid={`ev-tab-${t.toLowerCase()}`}
            >
              {t}
              {counts[t] && <span className="n">{counts[t]}</span>}
            </button>
          ))}
        </div>
        {!data && wide && (
          <div className="ev-actions">
            <button type="button" className="btn btn-secondary" onClick={exploreOverview} data-testid="overview-open-explore">
              Explore graph
            </button>
          </div>
        )}
        {data && (
          <div className="ev-actions">
            <button type="button" className="btn btn-ghost" onClick={backToExplore} data-testid="canvas-back-to-explore">
              Show overview
            </button>
            {data.graph && data.graph.edges.length > 0 && (
              <button type="button" className="btn btn-secondary" onClick={openInExplore} data-testid="evidence-show-walk-in-graph">
                Open walk in Explore
              </button>
            )}
          </div>
        )}
      </div>
      <div className="ev-stage">
        <div className={`ev-body ${graphTab || (!data && wide && !emptyText) ? "is-canvas" : ""}`} id="ev-body" role="tabpanel" aria-labelledby={`ev-tab-${tab}`} tabIndex={graphTab ? -1 : 0}>
          {!data ? (
            wide && !emptyText ? <OverviewMap fallback={emptyPane} /> : emptyPane
          ) : tab === "Graph" ? (
            data.graph ? (
              <WalkCanvas
                model={data.graph}
                revealed={data.revealed}
                running={canvas.running}
                cited={cited}
                citedNumber={canvas.citedNumber}
                selectedId={canvas.selectedId}
                onPick={canvas.onPick}
                rightInset={canvas.rightInset}
                status={canvas.status}
              />
            ) : (
              <div className="ev-empty">
                <EmptyGraphArt />
                <p>{data.graphEmptyReason}</p>
                <p className="walk-status is-inline" data-testid="walk-status">
                  {canvas.running && <span className="spin" aria-hidden="true" />}
                  <span>{canvas.status}</span>
                </p>
              </div>
            )
          ) : tab === "Chart" ? (
            <EvidenceChart spec={data.chart} showOnGraph={showOnGraph} />
          ) : tab === "Table" && stepTable ? (
            <div data-testid="ask-step-evidence">
              <div className="step-evidence-head">
                <h3>Step {stepTable.step} results</h3>
                <button type="button" className="btn btn-secondary" onClick={() => {
                  onClearStep?.();
                  document.getElementById("ev-body")?.focus();
                }}>All answer results</button>
              </div>
              <ResultTable key={stepTable.step} table={stepTable} showOnGraph={showOnGraph} />
            </div>
          ) : tab === "Table" ? (
            <>
              <EvidenceTables tables={data.tables} showOnGraph={showOnGraph} />
              {!!data.nameMatches.length && (
                <details className="ev-name-matches">
                  <summary>Name matches</summary>
                  {data.nameMatches.map((table) => <ResultTable key={table.step} table={table} showOnGraph={showOnGraph} />)}
                </details>
              )}
            </>
          ) : tab === "Excerpts" ? (
            <ul className="ev-excerpts">
              {data.excerpts.map((excerpt, i) => (
                <li key={i}>
                  {excerpt.name && <strong>{excerpt.name}</strong>}
                  <p>{excerpt.text}</p>
                </li>
              ))}
            </ul>
          ) : (
            <EvidencePapers footnotes={data.footnotes} resultPaperIds={data.resultPaperIds} flash={flash} cited={canvas.citedNumber} />
          )}
        </div>
        {overlay}
      </div>
    </section>
  );
};

const EmptyGraphArt: React.FC = () => (
  <svg viewBox="0 0 120 80" aria-hidden="true" className="ev-empty-art">
    <g stroke="var(--rule)" strokeWidth="1.5">
      <line x1="20" y1="40" x2="60" y2="20" />
      <line x1="60" y1="20" x2="100" y2="34" />
      <line x1="60" y1="20" x2="64" y2="62" />
      <line x1="20" y1="40" x2="64" y2="62" />
    </g>
    <g fill="var(--surface)" stroke="var(--decor)" strokeWidth="1.5">
      <circle cx="20" cy="40" r="6" />
      <circle cx="60" cy="20" r="8" />
      <circle cx="100" cy="34" r="5" />
      <circle cx="64" cy="62" r="5" />
    </g>
  </svg>
);

type ShowOnGraph = (id: string | null | undefined) => (() => void) | undefined;

const EvidenceChart: React.FC<{ spec: ChartSpec; showOnGraph: ShowOnGraph }> = ({ spec, showOnGraph }) => {
  if (spec.kind === "none")
    return (
      <div className="ev-empty">
        <EmptyGraphArt />
        <p>{spec.reason}</p>
      </div>
    );
  if (spec.kind === "lines") {
    const p = readPalette();
    void p;
    const maxW = Math.max(...spec.series.map((s) => Math.abs(s.weight)), 0.0001);
    return (
      <div>
        <p className="ev-caption">{spec.caption}</p>
        <div className="chart-scroll">
          <LineChart
            label="Ask answer chart"
            years={spec.years}
            unit={spec.unit}
            series={spec.series.map((s, i) => ({ name: s.name, values: s.values, t: spec.series.length > 1 ? 0.3 + 0.7 * (Math.abs(s.weight) / maxW) * Math.sign(s.weight || 1) : 0.8, emphasis: i === 0 }))}
          />
        </div>
      </div>
    );
  }
  if (spec.kind === "dumbbell")
    return (
      <div>
        <p className="ev-caption">{spec.caption}</p>
        <Dumbbell label="Ask answer chart" before={spec.before} after={spec.after} items={spec.items} />
      </div>
    );
  return (
    <div>
      <p className="ev-caption">{spec.caption}</p>
      {spec.panels.map((panel, i) => (
        <BarList
          key={i}
          label="Ask answer chart"
          title={
            panel.title ? (
              <>
                <EntityDot kind={panel.dotKind} /> {panel.title}
              </>
            ) : undefined
          }
          items={panel.items.map((it) => ({ ...it, onClick: showOnGraph(it.id) }))}
          format={unitFormat(panel.unit)}
        />
      ))}
    </div>
  );
};

const EvidenceTables: React.FC<{ tables: StepTable[]; showOnGraph: ShowOnGraph }> = ({ tables, showOnGraph }) => {
  const firstStep = tables[0]?.step;
  const [which, setWhich] = useState(firstStep);
  useEffect(() => setWhich(firstStep), [firstStep, tables[0]?.title]);
  if (!tables.length)
    return (
      <div className="ev-empty">
        <EmptyGraphArt />
        <p>No result rows for this answer.</p>
      </div>
    );
  const t = tables.find((table) => table.step === which) ?? tables[0];
  return (
    <div>
      {tables.length > 1 && (
        <div className="seg-steps" role="group" aria-label="Result step">
          {tables.map((x) => (
            <button key={x.step} type="button" aria-pressed={x.step === t.step} onClick={() => setWhich(x.step)}>
              Step {x.step}: {x.title}
            </button>
          ))}
        </div>
      )}
      {/* A new table starts in the server's order. */}
      <ResultTable key={`${t.step}-${t.title}`} table={t} showOnGraph={showOnGraph} />
    </div>
  );
};

const ResultTable: React.FC<{ table: StepTable; showOnGraph: ShowOnGraph }> = ({ table: t, showOnGraph }) => {
  const [sort, setSort] = useState<SortState>(null);
  const order = useMemo(() => sortedOrder(t, sort), [t, sort]);
  const sortBy = (key: string, numeric?: boolean) =>
    setSort((s) => {
      // Numbers are most useful largest first, names from A.
      const first = numeric ? "descending" : "ascending";
      if (s?.key !== key) return { key, dir: first };
      return { key, dir: s.dir === "ascending" ? "descending" : "ascending" };
    });
  const download = () => {
    const url = URL.createObjectURL(new Blob(["\uFEFF", tableCsv(t, order)], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `ask-result-step-${t.step}.csv`;
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };
  const sorted = sort && t.columns.find((c) => c.key === sort.key);
  return (
    <>
      <div className="table-head">
        <p className="ev-caption">
          {t.title}. {t.rows.length.toLocaleString("en")} {t.rows.length === 1 ? "row" : "rows"}
          {t.totalRows > t.rows.length ? `, of ${t.totalRows.toLocaleString("en")} found` : ""}.{t.note ? ` ${t.note}` : ""}
        </p>
        <button type="button" className="btn btn-secondary" onClick={download} data-testid="ask-table-csv">
          Download CSV
        </button>
      </div>
      <p className="sr-only" role="status">
        {sorted ? `Sorted by ${sorted.label}, ${sort!.dir}.` : ""}
      </p>
      <div className="table-scroll">
        <table className="data" data-testid="ask-table">
          <thead>
            <tr>
              {t.columns.map((c) => (
                <th key={c.key} className={c.numeric ? "num" : ""} scope="col" aria-sort={sort?.key === c.key ? sort.dir : undefined}>
                  <button type="button" className="th-sort" onClick={() => sortBy(c.key, c.numeric)}>
                    {c.label}
                    <span aria-hidden="true">{sort?.key === c.key ? (sort.dir === "ascending" ? "▲" : "▼") : ""}</span>
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {order.map((i) => {
              const r = t.rows[i];
              const show = showOnGraph(t.rowIds[i]);
              return (
                <tr key={i} className={r._context ? "is-context" : undefined}>
                  {t.columns.map((c) => {
                    const text = formatCell(r[c.key], c.format);
                    return (
                      <td key={c.key} className={c.numeric ? "num" : ""}>
                        {c.key === "name" && show ? (
                          <button type="button" className="textlink cell-link" onClick={show} title="Show on the graph">
                            {text}
                          </button>
                        ) : (
                          text
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
};

const EvidencePapers: React.FC<{ footnotes: Footnote[]; resultPaperIds: string[]; flash: { footnote: number; nonce: number } | null; cited: number | null }> = ({ footnotes, resultPaperIds, flash, cited: pointed }) => {
  const cited = useMemo(() => [...new Set(footnotes.flatMap((f) => f.papers))], [footnotes]);
  // A step's example papers leave out those an earlier footnote already lists.
  const fresh = useMemo(() => {
    const listed = new Set<string>();
    return footnotes.map((f) => {
      const shown = f.kind === "step" ? f.papers.filter((id) => !listed.has(id)) : f.papers;
      f.papers.forEach((id) => listed.add(id));
      return shown;
    });
  }, [footnotes]);
  const others = useMemo(() => resultPaperIds.filter((id) => !cited.includes(id)), [resultPaperIds, cited]);
  const papers = usePapers([...cited, ...others.slice(0, 12)]);
  const meta = papers.data || {};
  useEffect(() => {
    if (!flash) return;
    const el = document.getElementById(`fn-${flash.footnote}`);
    if (!el) return;
    el.scrollIntoView({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    el.classList.remove("flash");
    void el.offsetWidth;
    el.classList.add("flash");
  }, [flash?.nonce]);

  const paperLine = (id: string) => {
    const p = meta[id];
    return (
      <div className="paper-ref" key={id}>
        {p?.url ? (
          <a href={p.url} target="_blank" rel="noopener noreferrer">
            {p.title || "Untitled paper"}
          </a>
        ) : (
          <span className="t">{p?.title || (papers.isLoading ? "Loading title…" : "Paper details unavailable")}</span>
        )}
        <div className="meta">{paperMeta(p)}</div>
      </div>
    );
  };

  return (
    <div data-testid="ask-papers">
      <h3 className="papers-h">Cited in the answer</h3>
      {footnotes.length === 0 ? (
        <p className="note" data-testid="ask-citations-empty">
          The answer has no footnotes.
        </p>
      ) : (
        <ol className="cites" data-testid="ask-citations">
          {footnotes.map((f, i) => (
            <li key={f.n} id={`fn-${f.n}`} tabIndex={-1} className={pointed === f.n ? "is-cited" : undefined}>
              <span className="num">{f.n}</span>
              <div>
                <div className="lab">{f.label}</div>
                {f.kind === "step" && (
                  <div className="meta-line">Result table from this step; the Table tab has every row.{fresh[i].length ? " More papers behind it:" : ""}</div>
                )}
                {fresh[i].map(paperLine)}
              </div>
            </li>
          ))}
        </ol>
      )}
      <h3 className="papers-h">Other papers in this result</h3>
      {others.length ? (
        <>
          <p className="note" style={{ marginTop: 4 }} data-testid="ask-result-papers">
            {others.length.toLocaleString("en")} more {others.length === 1 ? "paper supports" : "papers support"} the result rows without being cited directly.
            {others.length > 12 ? " The first 12 are listed." : ""}
          </p>
          <ul className="plain-papers">
            {others.slice(0, 12).map((id) => (
              <li key={id}>{paperLine(id)}</li>
            ))}
          </ul>
        </>
      ) : (
        <p className="note" style={{ marginTop: 4 }} data-testid="ask-result-papers">
          None. Every paper behind this result is cited above.
        </p>
      )}
    </div>
  );
};
