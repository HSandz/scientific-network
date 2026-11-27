/**
 * What the Ask canvas shows before any question: the same overview Explore opens on, as a quiet
 * picture. Picking a subject puts it in the question box.
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { explorerApi } from "../../lib/api";
import { ENTITY_HEX } from "../../lib/colors";
import { layoutOverview, overviewLinkWidth, overviewRadius, overviewSize } from "../../lib/subjectOverview";
import { placeNames, type PlacedName } from "../../lib/overviewNames";
import { useExplorerStore } from "../../stores/useExplorerStore";
import type { OverviewResponse } from "../../types/explorer";
import { askAboutEntity } from "./askAbout";
import { useHealth } from "../shell/StaleApiNotice";

const PAD = { x: 96, y: 28 };

export const OverviewMap: React.FC<{ fallback: React.ReactNode }> = ({ fallback }) => {
  const darkMode = useExplorerStore((s) => s.darkMode);
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [fonts, setFonts] = useState(false);
  const [counts] = useState(() => overviewSize(window.innerWidth));
  const health = useHealth();
  const query = useQuery({
    queryKey: ["subject-overview", counts],
    enabled: health.data?.supports_enriched === true,
    queryFn: ({ signal }) => explorerApi.getOverview(counts, signal),
    staleTime: 300_000,
    retry: false,
  });

  useEffect(() => {
    // Names are measured with the page font, so measure again once it has loaded.
    void document.fonts?.ready.then(() => setFonts(true));
  }, []);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const read = () => setSize({ width: el.clientWidth, height: el.clientHeight });
    read();
    const observer = new ResizeObserver(read);
    observer.observe(el);
    return () => observer.disconnect();
  }, [query.data]);

  // A v4-only server has no methods, tasks or datasets to draw.
  if (query.isError || health.isError || health.data?.supports_enriched === false) return <>{fallback}</>;
  if (!query.data) return <p className="loading-line" role="status">Loading the overview…</p>;
  return (
    <div className="overview-map" data-testid="ask-overview">
      <p className="overview-caption">
        The most-used methods with their tasks and datasets. Choose one to ask about it.
      </p>
      <div ref={box} className="overview-stage">
        {size.width > 0 && <Picture data={query.data} width={size.width} height={size.height} dark={darkMode} fonts={fonts} />}
      </div>
      <p className="overview-key">
        {(["Method", "Task", "Dataset"] as const).map((label) => (
          <span key={label}>
            <i style={{ background: ENTITY_HEX[darkMode ? "dark" : "light"][label] }} />
            {label}
          </span>
        ))}
        <span>Line width: papers that mention both (not a graph link). Subjects are AI-assessed.</span>
      </p>
    </div>
  );
};

const Picture: React.FC<{ data: OverviewResponse; width: number; height: number; dark: boolean; fonts: boolean }> = ({ data, width, height, dark, fonts }) => {
  const colors = ENTITY_HEX[dark ? "dark" : "light"];
  const layout = useMemo(
    () => layoutOverview(data.nodes.map((n) => n.id), data.links, width < height),
    [data, width < height],
  );
  const { points, names } = useMemo(() => {
    const raw = [...layout.values()];
    const [x0, x1] = [Math.min(...raw.map((p) => p.x)), Math.max(...raw.map((p) => p.x))];
    const [y0, y1] = [Math.min(...raw.map((p) => p.y)), Math.max(...raw.map((p) => p.y))];
    const points = new Map(
      data.nodes.map((n) => {
        const p = layout.get(n.id)!;
        return [n.id, {
          ...n,
          r: overviewRadius(n.label, n.papers),
          x: PAD.x + ((p.x - x0) / (x1 - x0 || 1)) * Math.max(1, width - 2 * PAD.x),
          y: PAD.y + ((p.y - y0) / (y1 - y0 || 1)) * Math.max(1, height - 2 * PAD.y),
        }];
      }),
    );
    const context = document.createElement("canvas").getContext("2d");
    const measure = (text: string, strong: boolean) => {
      if (!context) return text.length * 7;
      context.font = `${strong ? 700 : 400} 13px "Atkinson Hyperlegible Next", "Atkinson Hyperlegible", sans-serif`;
      return context.measureText(text).width;
    };
    return { points, names: placeNames([...points.values()], width, height, measure) };
  }, [layout, data, width, height, fonts]);

  return (
    <>
      <svg width={width} height={height} aria-hidden="true">
        {data.links.map((l) => {
          const a = points.get(l.source)!;
          const b = points.get(l.target)!;
          return <line key={`${l.source}|${l.target}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} strokeWidth={overviewLinkWidth(l.shared_papers) * 0.8} />;
        })}
        {[...points.values()].map((p) => (
          <circle key={p.id} cx={p.x} cy={p.y} r={p.r} fill={colors[p.label]} />
        ))}
      </svg>
      {[...points.values()].map((p) => {
        const name: PlacedName | undefined = names.get(p.id);
        const hit = Math.max(24, p.r * 2 + 8);
        return (
          <React.Fragment key={p.id}>
            <button
              type="button"
              className="overview-node"
              style={{ left: p.x - hit / 2, top: p.y - hit / 2, width: hit, height: hit }}
              aria-label={`${p.name}, ${p.label.toLowerCase()}, ${p.papers} papers. Ask about this`}
              title={`${p.name} · ${p.papers} papers`}
              onClick={() => askAboutEntity({ id: p.id, name: p.name, label: p.label })}
              data-testid="overview-node"
            />
            {name && (
              // The button above carries the name for keyboards and screen readers.
              <span
                className={`overview-name ${p.label === "Method" ? "is-method" : ""}`}
                style={{ left: name.left, top: name.top }}
                aria-hidden="true"
                onClick={() => askAboutEntity({ id: p.id, name: p.name, label: p.label })}
                data-testid="overview-name"
              >
                {name.text}
              </span>
            )}
          </React.Fragment>
        );
      })}
    </>
  );
};
