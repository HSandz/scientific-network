import React, { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { navigatorApi } from "../../lib/navigatorApi";
import { navigate, pathFor } from "../../lib/router";
import { orgName, subjectName } from "../../lib/names";
import { fmtPct, momentumT, readPalette, rowHue, thermal } from "../../lib/thermal";
import { displayMomentum, MIN_ORG_PAPERS, momentumSentence, MOMENTUM_WORD } from "../../config/display";
import type { TrendRow } from "../../types/navigator";
import { BarTrack, EntityDot, ErrorLine, InfoPopover, LoadingLine, MethodDrawer, MomentumChip, PageHead, Section } from "../ui/primitives";
import { HeatCells, LineChart } from "../charts/charts";
import { TrendsMethodNote } from "./methodNotes";

type Kind = "Method" | "Task" | "Dataset" | "Topic";
const KINDS: Array<[Kind, string]> = [
  ["Method", "Methods"],
  ["Task", "Tasks"],
  ["Dataset", "Datasets"],
  ["Topic", "Topics"],
];
const VENUES: Array<[string, string]> = [
  ["all", "AAAI and IJCAI"],
  ["AAAI", "AAAI only"],
  ["IJCAI", "IJCAI only"],
];
const PERIODS = ["2021-2025", "2022-2025", "2023-2025", "2021-2023"] as const;
const MAX_SERIES = 6;

function joinNames(names: string[]): string {
  if (names.length <= 1) return names[0] || "";
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

export const TrendsPage: React.FC<{
  onOpenSubject?: (id: string) => void;
  onShowInGraph?: (id: string, name?: string) => void;
}> = ({ onShowInGraph }) => {
  const [kind, setKind] = useState<Kind>("Method");
  const [venue, setVenue] = useState("all");
  const [period, setPeriod] = useState<(typeof PERIODS)[number]>("2021-2025");
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<string[] | null>(null);

  const pulse = useQuery({
    queryKey: ["nav-pulse"],
    queryFn: ({ signal }) => navigatorApi.getPulse(signal),
    staleTime: 600_000,
  });

  const q = useQuery({
    queryKey: ["nav-trends", kind, venue, period, search],
    queryFn: ({ signal }) => navigatorApi.getTrends({ kind, venue, period, q: search, limit: 200 }, signal),
    placeholderData: (prev) => prev,
  });

  const data = q.data;
  const p = readPalette();

  const maxSlope = useMemo(() => Math.max(0.000001, ...(data?.items || []).map((r) => Math.abs(r.slope_of_share))), [data]);
  const byId = useMemo(() => new Map((data?.items || []).map((r) => [r.id, r])), [data]);
  const tOf = (r: TrendRow) => momentumT(r.slope_of_share, maxSlope, r.class);
  const name = (r: { name: string; kind?: string }) => subjectName(r.name, r.kind || kind);

  const defaults = useMemo(() => {
    if (!data) return [];
    const heat = [...data.leaderboards.rising, ...data.leaderboards.emerging].sort((a, b) => b.slope_of_share - a.slope_of_share);
    return heat.slice(0, 4).map((r) => r.id);
  }, [data]);
  const chosen = (picked ?? defaults).filter((id) => byId.has(id)).slice(0, MAX_SERIES);
  const series = chosen.map((id) => byId.get(id)!).filter(Boolean);
  const years = (series[0]?.period_yearly || series[0]?.yearly || []).map((pt) => String(pt.year));

  const toggle = (id: string) => {
    const cur = picked ?? defaults;
    if (cur.includes(id)) setPicked(cur.filter((x) => x !== id));
    else setPicked([...cur, id].slice(-MAX_SERIES));
  };

  const headline = useMemo(() => {
    if (!data) return "";
    const heat = [...data.leaderboards.rising, ...data.leaderboards.emerging].sort((a, b) => b.slope_of_share - a.slope_of_share).slice(0, 2);
    const cool = data.leaderboards.declining.slice(0, 2);
    const parts: string[] = [];
    if (heat.length) parts.push(`${joinNames(heat.map((r, i) => (i ? name(r).replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase()) : name(r))))} ${heat.length > 1 ? "show" : "shows"} the steepest share increase.`);
    if (cool.length) parts.push(`${joinNames(cool.map((r, i) => (i ? name(r).replace(/^[A-Z](?=[a-z])/, (c) => c.toLowerCase()) : name(r))))} ${cool.length > 1 ? "show" : "shows"} the steepest decline.`);
    return parts.join(" ");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  const Board: React.FC<{ title: string; rows: TrendRow[]; testId: string }> = ({ title, rows, testId }) => (
    <section className="board ui-card" aria-label={title} data-testid={testId}>
      <h3>{title}</h3>
      {rows.length === 0 ? (
        <p className="note">None in this selection.</p>
      ) : (
        <ol>
          {rows.map((r) => {
            const ys = r.period_yearly || r.yearly;
            const shares = ys.map((x) => x.share);
            const on = chosen.includes(r.id);
            return (
              <li key={r.id}>
                <button type="button" className="board-name" onClick={() => navigate(pathFor("topics", r.id))}>
                  {name(r)}
                </button>
                <span className="board-change">
                  {fmtPct(shares[0] * 100)} → <b>{fmtPct(shares[shares.length - 1] * 100)}</b>
                </span>
                <div style={{ gridColumn: 2, gridRow: "1 / span 2", display: "flex", gap: 6, alignItems: "center" }}>
                  <button
                    type="button"
                    className={`plot-toggle ${on ? "is-on" : ""}`}
                    aria-pressed={on}
                    aria-label={`${on ? "Remove" : "Add"} ${name(r)} ${on ? "from" : "to"} the chart`}
                    onClick={() => toggle(r.id)}
                    style={on ? { borderColor: thermal(tOf(r), p) } : undefined}
                  >
                    {on ? "On chart" : "Chart"}
                  </button>
                  {onShowInGraph && (
                    <button
                      type="button"
                      className="plot-toggle"
                      onClick={() => onShowInGraph(r.id, name(r))}
                      title={`Show ${name(r)} in graph`}
                      data-testid={`show-in-graph-${r.id}`}
                    >
                      Graph
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );

  const pulseStrip = pulse.data?.strip || [];
  const pulseLeaders = pulse.data?.leaders || [];
  const pulseYears = (pulse.data?.years || [2021, 2022, 2023, 2024, 2025]).map(String);

  return (
    <div data-testid="page-trends">
      <PageHead
        title="Research trends"
        sub="Annual share trajectories across AAAI and IJCAI (2021–2025)"
        lede={headline || undefined}
      />

      <div className="controls" role="group" aria-label="Filters">
        <div className="seg" role="group" aria-label="Kind of subject">
          {KINDS.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => { setKind(k); setPicked(null); }} data-testid={`trends-kind-${k.toLowerCase()}`}>
              {label}
            </button>
          ))}
        </div>
        <label className="control">
          <span className="sr-only">Conference</span>
          <select value={venue} onChange={(e) => setVenue(e.target.value)} className="field-input">
            {VENUES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="control">
          <span className="sr-only">Years</span>
          <select value={period} onChange={(e) => setPeriod(e.target.value as (typeof PERIODS)[number])} className="field-input">
            {PERIODS.map((pd) => (
              <option key={pd} value={pd}>
                {pd.replace("-", "–")}
              </option>
            ))}
          </select>
        </label>
        <label className="control control-grow">
          <span className="sr-only">Filter by name</span>
          <input className="field-input" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={`Filter ${KINDS.find((k) => k[0] === kind)![1].toLowerCase()} by name…`} />
        </label>
        {data && (
          <MethodDrawer testId="trends-how">
            <TrendsMethodNote caveats={data.caveats} yearTotals={pulse.data?.year_totals} extra={pulse.data?.selection_rule ? <p>{pulse.data.selection_rule}</p> : undefined} />
          </MethodDrawer>
        )}
      </div>

      {data?.venue_note && <p className="note">{data.venue_note}</p>}
      {q.isLoading && <LoadingLine />}
      {q.isError && <ErrorLine error={q.error} onRetry={() => q.refetch()} />}

      {data && (
        <>
          <div className="boards" style={{ marginTop: 24 }}>
            <Board title="Rising" rows={data.leaderboards.rising} testId="board-rising" />
            <Board title="Emerging" rows={data.leaderboards.emerging} testId="board-emerging" />
            <Board title="Declining" rows={data.leaderboards.declining} testId="board-declining" />
          </div>

          <div className="trends-split">
            <div className="ui-card" style={{ minWidth: 0 }}>
              <h2 style={{ fontSize: "var(--s1)", margin: 0 }}>Year-by-year share heat table</h2>
              <p className="note" style={{ marginTop: 4 }}>
                Top {Math.min(25, data.heatmap.length)} {KINDS.find((k) => k[0] === kind)![1].toLowerCase()} in this slice. Click a row for its profile or compare trajectories on the chart.
              </p>
              <div className="heat-table" data-chart-label="Trends heat map" data-chart-rendered="true" data-chart-point-count={data.heatmap.length * 5}>
                <div className="heat-head" aria-hidden="true">
                  <span>{KINDS.find((k) => k[0] === kind)![0]}</span>
                  {(data.heatmap[0]?.years || []).map((y) => (
                    <span key={y.year} className="yr">
                      {y.year}
                    </span>
                  ))}
                  <span className="r">Momentum</span>
                </div>
                {data.heatmap.slice(0, 25).map((h) => {
                  const r = byId.get(h.id);
                  const t = r ? tOf(r) : 0;
                  const shares = h.years.map((y) => y.share);
                  const disp = displayMomentum(h.class, shares);
                  return (
                    <button key={h.id} type="button" className="heat-row" onClick={() => navigate(pathFor("topics", h.id))} aria-label={`${name(h)}. ${momentumSentence(h.class, shares)}.`}>
                      <span className="heat-name">
                        <EntityDot kind={kind} />
                        <span>{name(h)}</span>
                      </span>
                      <HeatCells shares={shares.map((x) => x * 100)} hue={rowHue(t, p)} years={h.years.map((y) => String(y.year))} papers={h.years.map((y) => y.papers)} size="sm" />
                      <span className="r">
                        <MomentumChip cls={h.class} t={t} label={MOMENTUM_WORD[disp]} title={momentumSentence(h.class, shares)} />
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            <section className="trends-split-chart" aria-labelledby="tc-h">
              <h2 id="tc-h" style={{ fontSize: "var(--s1)", margin: "0 0 10px" }}>
                Share trajectories over time
              </h2>
              {series.length ? (
                <>
                  <div className="chart-scroll">
                    <LineChart
                      label="Trend share lines"
                      years={years}
                      unit="pct"
                      height={380}
                      series={series.map((r, i) => ({ name: name(r), values: (r.period_yearly || r.yearly).map((x) => x.share * 100), t: tOf(r), emphasis: i === 0 }))}
                    />
                  </div>
                  <div className="series-chips" aria-label="Lines on the chart">
                    {series.map((r) => (
                      <button key={r.id} type="button" className="echip" onClick={() => toggle(r.id)} aria-label={`Remove ${name(r)} from the chart`}>
                        <span className="swatch" style={{ background: thermal(tOf(r), p) }} />
                        {name(r)} <span className="c">×</span>
                      </button>
                    ))}
                  </div>
                </>
              ) : (
                <p className="note">Select subjects from the Rising, Emerging or Declining lists to compare trajectories.</p>
              )}
              <div className="chart-foot">
                <span>Share of all proceedings papers per year (amber: rising, blue: cooling).</span>
              </div>
            </section>
          </div>
        </>
      )}

      {pulseStrip.length > 0 && (
        <Section id="cross-type-pulse" title="Cross-type momentum overview" hint="Headline movers selected across topics, methods, tasks and datasets.">
          <div className="ui-card" data-testid="thermal-strip" data-chart-label="Pulse thermal strip" data-chart-rendered="true" data-chart-point-count={pulseStrip.length * 5}>
            <div className="strip-head" aria-hidden="true">
              <span>Subject</span>
              {pulseYears.map((y) => (
                <span key={y} className="yr" data-short={`’${y.slice(2)}`}>
                  {y}
                </span>
              ))}
              <span className="lab">Momentum</span>
              <span className="r">Share of papers</span>
            </div>
            {pulseStrip.map((s) => {
              const disp = displayMomentum(s.class, s.share);
              const first = s.share[0] * 100;
              const last = s.share[s.share.length - 1] * 100;
              return (
                <button
                  key={s.id}
                  type="button"
                  className="strip-row"
                  onClick={() => navigate(pathFor("topics", s.id))}
                  data-testid="strip-row"
                >
                  <span className="s-name">
                    <EntityDot kind={s.kind} />
                    <span>{subjectName(s.name, s.kind)}</span>
                  </span>
                  <HeatCells shares={s.share.map((x) => x * 100)} hue={rowHue(s.t, p)} years={pulseYears} papers={s.papers} />
                  <span className="s-label">
                    <MomentumChip cls={s.class} t={s.t} label={MOMENTUM_WORD[disp]} title={momentumSentence(s.class, s.share)} />
                  </span>
                  <span className="s-change">
                    <span className="from">{fmtPct(first)}</span> → <b>{fmtPct(last)}</b>
                  </span>
                </button>
              );
            })}
          </div>
        </Section>
      )}

      {pulseLeaders.length > 0 && (
        <Section
          id="leaders"
          title="Leading organizations on rising subjects"
          hint={
            <>
              Top three organizations by specialisation index (share relative to corpus average; minimum {pulse.data?.thresholds?.min_org_papers || MIN_ORG_PAPERS} papers).
              <InfoPopover label="Specialisation ratio">
                <p>Specialisation compares an organization&apos;s share of papers on a subject with the corpus-wide share. 3.0× means three times average concentration.</p>
              </InfoPopover>
            </>
          }
        >
          <div className="leaders">
            {pulseLeaders.map((l) => {
              const max = Math.max(...l.organizations.map((o) => o.specialisation), 0.0001);
              return (
                <button key={l.id} type="button" className="leader" onClick={() => navigate(pathFor("topics", l.id))} data-testid="leader-card">
                  <h3>{subjectName(l.name, l.kind)}</h3>
                  {l.organizations.length ? (
                    <ol>
                      {l.organizations.map((o) => (
                        <li key={o.id}>
                          <div>{orgName(o.name)}</div>
                          <div className="val">
                            {o.specialisation.toFixed(1)}× ({o.subject_papers} papers)
                          </div>
                          <BarTrack value={o.specialisation} max={max} />
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="note">No organization meets the minimum paper threshold.</p>
                  )}
                </button>
              );
            })}
          </div>
        </Section>
      )}
    </div>
  );
};
