/**
 * The answer's walk on the Sigma canvas. Sigma draws the entities and owns the camera. Links
 * (solid, dashed or dotted by what they are) are drawn beneath it, and names above it as real
 * buttons: every one is labelled, focusable and carries the full name as its tooltip.
 */
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import Graph from "graphology";
import Sigma from "sigma";
import { animateNodes } from "sigma/utils";
import { edgeKind, relationPhrase, type GraphModel, type GNode } from "../../lib/askModel";
import { ENTITY_HEX, getThemeTokens } from "../../lib/colors";
import { edgeControl, layoutWalk, type WalkLayout } from "../../lib/walkLayout";
import { useExplorerStore } from "../../stores/useExplorerStore";
import type { NodeLabel } from "../../types/explorer";
import { EntityDot } from "../ui/primitives";

const ENTER_MS = 240;
const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export interface WalkCanvasProps {
  model: GraphModel;
  /** Plan steps that have arrived. */
  revealed: number;
  running: boolean;
  /** Nodes behind the citation being pointed at. */
  cited: string[];
  citedNumber: number | null;
  selectedId: string | null;
  onPick: (node: GNode | null) => void;
  /** Width the inspector card covers on the right. */
  rightInset: number;
  status: string;
}

export const WalkCanvas: React.FC<WalkCanvasProps> = ({ model, revealed, running, cited, citedNumber, selectedId, onPick, rightInset, status }) => {
  const darkMode = useExplorerStore((s) => s.darkMode);
  const viewport = useRef<HTMLDivElement>(null);
  const holder = useRef<HTMLDivElement>(null);
  const lines = useRef<SVGSVGElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const graphRef = useRef<Graph | null>(null);
  const cancelMove = useRef<(() => void) | null>(null);
  const grow = useRef<number | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [noWebgl, setNoWebgl] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  const canFull = typeof document !== "undefined" && !!document.fullscreenEnabled;

  useEffect(() => {
    const read = () => setFull(document.fullscreenElement === root.current);
    document.addEventListener("fullscreenchange", read);
    return () => document.removeEventListener("fullscreenchange", read);
  }, []);

  const camera = (to: "in" | "out" | "reset") => {
    const view = sigmaRef.current?.getCamera();
    if (!view) return;
    const duration = reducedMotion() ? 0 : ENTER_MS;
    if (to === "reset") void view.animatedReset({ duration });
    else if (to === "in") void view.animatedZoom({ duration });
    else void view.animatedUnzoom({ duration });
  };
  const toggleFull = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void root.current?.requestFullscreen().catch((err) => console.warn("Walk canvas: full screen was refused.", err));
  };
  /** The details card lives outside the canvas, so leave full screen before opening it. */
  const pick = (node: GNode | null) => {
    if (node && document.fullscreenElement === root.current) void document.exitFullscreen();
    onPick(node);
  };

  useLayoutEffect(() => {
    const el = viewport.current;
    if (!el) return;
    const read = () => setSize((s) => (s.width === el.clientWidth && s.height === el.clientHeight ? s : { width: el.clientWidth, height: el.clientHeight }));
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const layout: WalkLayout | null = useMemo(
    () => (size.width ? layoutWalk(model, size.width, size.height, rightInset) : null),
    [model, size.width, size.height, rightInset],
  );
  const layoutRef = useRef(layout);
  layoutRef.current = layout;
  const modelRef = useRef(model);
  modelRef.current = model;
  const scrolls = !!layout && (layout.stacked || layout.height > size.height + 1);

  /** Move links and names to where Sigma has the dots: on every frame it draws. */
  const place = useCallback(() => {
    const current = layoutRef.current;
    const overlay = layer.current;
    const svg = lines.current;
    if (!current || !overlay || !svg) return;
    const viewportHeight = viewport.current?.clientHeight ?? current.height;
    const staticPlacement = current.stacked || current.height > viewportHeight + 1;
    const sigma = staticPlacement ? null : sigmaRef.current;
    const graph = graphRef.current;
    const point = (id: string) => {
      if (sigma && graph?.hasNode(id)) return sigma.graphToViewport(graph.getNodeAttributes(id) as { x: number; y: number });
      return current.nodes.get(id) || { x: 0, y: 0 };
    };
    for (const el of overlay.querySelectorAll<HTMLElement>("[data-node-id]")) {
      const id = el.dataset.nodeId!;
      const p = point(id);
      el.style.transform = `translate(${p.x}px, ${p.y}px)`;
      // Only the finished layout is collision-free, so a name waits until its dot is in its place.
      const at = current.nodes.get(id);
      const dot = graph?.hasNode(id) ? (graph.getNodeAttributes(id) as { x: number; y: number }) : null;
      const moving = !!at && !!sigma && (!dot || Math.abs(dot.x - at.x) > 0.5 || Math.abs(dot.y - (current.height - at.y)) > 0.5);
      el.toggleAttribute("data-moving", moving);
    }
    for (const el of svg.querySelectorAll<SVGLineElement>("line[data-from]")) {
      const a = point(el.dataset.from!);
      const b = point(el.dataset.to!);
      el.setAttribute("x1", String(a.x));
      el.setAttribute("y1", String(a.y));
      el.setAttribute("x2", String(b.x));
      el.setAttribute("y2", String(b.y));
    }
    for (const el of svg.querySelectorAll<SVGPathElement>("path[data-from]")) {
      const a = point(el.dataset.from!);
      const b = point(el.dataset.to!);
      const control = edgeControl(a, b, current.bends.get(el.dataset.edgeId!) ?? 0);
      el.setAttribute("d", `M ${a.x} ${a.y} Q ${control.x} ${control.y} ${b.x} ${b.y}`);
    }
    for (const el of svg.querySelectorAll<SVGCircleElement>("circle[data-at]")) {
      const p = point(el.dataset.at!);
      el.setAttribute("cx", String(p.x));
      el.setAttribute("cy", String(p.y));
    }
  }, []);

  // One renderer for the life of the canvas.
  useEffect(() => {
    const el = holder.current;
    if (!el) return;
    const graph = new Graph();
    graphRef.current = graph;
    try {
      const sigma = new Sigma(graph, el, {
        allowInvalidContainer: true,
        renderLabels: false,
        stagePadding: 0,
        zoomToSizeRatioFunction: (ratio) => Math.sqrt(ratio),
      });
      sigma.on("afterRender", place);
      sigmaRef.current = sigma;
      if (import.meta.env.DEV) (el as any).__sigma = sigma;
    } catch (err) {
      console.warn("Walk canvas: WebGL is not available.", err);
      setNoWebgl(true);
    }
    return () => {
      cancelMove.current?.();
      if (grow.current) cancelAnimationFrame(grow.current);
      sigmaRef.current?.kill();
      sigmaRef.current = null;
      graphRef.current = null;
    };
  }, [place]);

  const matched = useMemo(() => new Set(cited), [cited]);
  const dimmed = useCallback(
    (n: GNode) => {
      if (matched.size) return !matched.has(n.id);
      return running && n.reveal > 0 && n.touched < revealed;
    },
    [matched, running, revealed],
  );

  const dotColor = useCallback(
    (n: GNode) => {
      const palette = ENTITY_HEX[darkMode ? "dark" : "light"];
      return dimmed(n) ? getThemeTokens(darkMode).dimmedNode : palette[n.label as NodeLabel] || palette.Topic;
    },
    [darkMode, dimmed],
  );

  // Bring the dots in line with the model: new ones grow in, known ones move, the camera fits.
  const shape = useRef("");
  useLayoutEffect(() => {
    const graph = graphRef.current;
    const sigma = sigmaRef.current;
    if (!graph || !layout) return;
    const keep = new Set(model.nodes.map((n) => n.id));
    for (const id of graph.nodes()) if (!keep.has(id)) graph.dropNode(id);
    const targets: Record<string, { x: number; y: number }> = {};
    const entering: Array<[string, number]> = [];
    for (const n of model.nodes) {
      const at = layout.nodes.get(n.id)!;
      // Graph coordinates are canvas pixels with y upwards.
      const target = { x: at.x, y: layout.height - at.y };
      const color = dotColor(n);
      const dotSize = matched.has(n.id) || selectedId === n.id ? at.r + 2 : at.r;
      if (graph.hasNode(n.id)) {
        targets[n.id] = target;
        graph.mergeNodeAttributes(n.id, { color, size: dotSize });
      } else {
        graph.addNode(n.id, { ...target, color, size: dotSize });
        entering.push([n.id, dotSize]);
      }
    }
    // Sigma only follows the window, so tell it when the stage itself changes size.
    sigma?.resize();
    sigma?.setCustomBBox({ x: [0, layout.width], y: [0, layout.height] });
    const signature = `${layout.width}x${layout.height}:${model.mode}:${model.nodes.map((n) => n.id).join()}`;
    const changed = signature !== shape.current;
    shape.current = signature;
    cancelMove.current?.();
    if (reducedMotion()) {
      for (const [id, t] of Object.entries(targets)) graph.mergeNodeAttributes(id, t);
      if (changed) sigma?.getCamera().setState({ x: 0.5, y: 0.5, ratio: 1, angle: 0 });
    } else {
      if (Object.keys(targets).length) cancelMove.current = animateNodes(graph, targets, { duration: ENTER_MS });
      if (entering.length) {
        if (grow.current) cancelAnimationFrame(grow.current);
        const start = performance.now();
        const frame = (now: number) => {
          const t = Math.min(1, (now - start) / ENTER_MS);
          for (const [id, full] of entering) if (graph.hasNode(id)) graph.setNodeAttribute(id, "size", Math.max(0.1, full * t));
          if (t < 1) grow.current = requestAnimationFrame(frame);
        };
        grow.current = requestAnimationFrame(frame);
      }
      if (changed) void sigma?.getCamera().animatedReset({ duration: ENTER_MS });
    }
    sigma?.refresh();
    place();
  }, [layout, model, dotColor, matched, selectedId, place]);

  useLayoutEffect(place);

  const kinds = [...new Set(model.edges.map((e) => edgeKind(e.relation)))];
  const solid = [...new Set(model.edges.filter((e) => edgeKind(e.relation) === "graph").map((e) => relationPhrase(e.relation)))];
  const entityKinds = [...new Set(model.legend.filter((l) => !l.ring).map((l) => l.kind))];
  const ring = model.legend.find((l) => l.ring);
  const focusId = hover || selectedId;

  return (
    <div className="walk" ref={root} data-testid="ask-subgraph" data-graph-mode={model.mode} data-graph-nodes={model.nodes.length} data-graph-revealed={revealed < 0 ? 0 : Math.min(revealed, model.steps)} data-webgl={noWebgl ? "none" : "on"}>
      <p className="sr-only">{`Graph of ${model.nodes.length} entities and ${model.edges.length} links. ${model.caption}`}</p>
      <div className="walk-tools" role="group" aria-label="Graph view">
        {/* A stacked or scrolling walk is read by scrolling the page, not by moving a camera. */}
        {!noWebgl && !scrolls && (
          <>
            <button type="button" className="walk-tool" onClick={() => camera("in")} aria-label="Zoom in" title="Zoom in">+</button>
            <button type="button" className="walk-tool" onClick={() => camera("out")} aria-label="Zoom out" title="Zoom out">−</button>
            <button type="button" className="walk-tool is-text" onClick={() => camera("reset")} title="Show the whole graph">Reset view</button>
          </>
        )}
        {canFull && (
          <button type="button" className="walk-tool is-text" onClick={toggleFull} aria-pressed={full}>
            {full ? "Leave full screen" : "Full screen"}
          </button>
        )}
      </div>
      <div className="walk-viewport" ref={viewport} data-testid="walk-viewport">
        <div className={`walk-stage ${scrolls ? "is-scrolling" : ""} ${layout?.stacked ? "is-stacked" : ""}`} style={{ height: layout ? layout.height : "100%" }}>
          <svg ref={lines} className="walk-lines" aria-hidden="true">
            {layout &&
              model.edges.map((e) => {
                const kind = edgeKind(e.relation);
                const hot = model.layout === "path" || (matched.size
                  ? matched.has(e.target.id)
                  : !!focusId && (e.source.id === focusId || e.target.id === focusId));
                const faded = !hot && (matched.size > 0 || !!focusId || dimmed(e.target));
                const Edge = layout.bends.has(e.id) ? "path" : "line";
                return (
                  <Edge
                    key={e.id}
                    fill="none"
                    data-edge-id={e.id}
                    data-from={e.source.id}
                    data-to={e.target.id}
                    data-relation={e.relation ?? ""}
                    data-edge-kind={kind}
                    className={`walk-edge is-${kind} ${hot ? "is-hot" : ""} ${faded ? "is-faded" : ""}`}
                    strokeWidth={hot ? 2.4 : 1 + Math.min(2, Math.sqrt(e.weight) / 4)}
                  />
                );
              })}
            {/* In the picture even without WebGL. */}
            {layout &&
              model.nodes.map((n) => (
                <React.Fragment key={n.id}>
                  {/* Under Sigma's dots, for no WebGL and for a canvas taller than the screen,
                      where some graphics backends leave part of it blank. */}
                  {(noWebgl || scrolls) && <circle data-at={n.id} r={layout.nodes.get(n.id)!.r} fill={dotColor(n)} />}
                  {(n.highlight || matched.has(n.id) || selectedId === n.id) && (
                    <circle data-at={n.id} r={layout.nodes.get(n.id)!.r + (matched.has(n.id) || selectedId === n.id ? 6 : 3.5)} className={`walk-ring ${matched.has(n.id) || selectedId === n.id ? "is-hot" : ""}`} />
                  )}
                </React.Fragment>
              ))}
          </svg>
          <div ref={holder} className="walk-sigma" aria-hidden="true" />
          <div ref={layer} className="walk-labels">
            {layout &&
              model.nodes.map((n) => {
                const at = layout.nodes.get(n.id)!;
                const meaning = n.meaning || n.value || "";
                const described = `${n.name}${meaning ? `: ${meaning}` : ""}`;
                // The accessible name starts with the words on screen, then adds what they leave out.
                const shown = n.short || n.name;
                const spoken = [`${shown}${n.value ? ` ${n.value}` : ""}`, shown !== n.name ? n.name : "", n.meaning || "", n.label].filter(Boolean).join(", ");
                return (
                  <button
                    key={n.id}
                    type="button"
                    className={`walk-node side-${at.side} ${n.strong ? "is-strong" : ""} ${n.context ? "is-context" : ""} ${dimmed(n) ? "is-dim" : ""} ${matched.has(n.id) ? "is-cited" : ""} ${selectedId === n.id ? "is-selected" : ""}`}
                    style={{ "--r": `${at.r}px`, "--w": `${at.maxWidth}px` } as React.CSSProperties}
                    data-node-id={n.id}
                    data-testid="walk-node"
                    data-cited={matched.has(n.id) || undefined}
                    data-dim={dimmed(n) || undefined}
                    title={`${described} (${n.label})`}
                    aria-label={spoken}
                    aria-pressed={selectedId === n.id}
                    onClick={() => pick(selectedId === n.id ? null : n)}
                    onMouseEnter={() => setHover(n.id)}
                    onMouseLeave={() => setHover(null)}
                    onFocus={() => setHover(n.id)}
                    onBlur={() => setHover(null)}
                  >
                    <span className="walk-name">
                      <span className="walk-text">{n.short || n.name}</span>
                      {n.value && <b className="walk-value">{n.value}</b>}
                    </span>
                  </button>
                );
              })}
          </div>
        </div>
      </div>
      <p className="walk-status" data-testid="walk-status">
        {running && <span className="spin" aria-hidden="true" />}
        <span>
          {status}
          {citedNumber != null ? ` · citation ${citedNumber}${cited.length ? "" : " names nothing on this walk"}` : ""}
        </span>
      </p>
      <div className="walk-key" data-testid="walk-key">
        {entityKinds.map((k) => (
          <span key={k}>
            <EntityDot kind={k} />
            {k}
          </span>
        ))}
        {kinds.includes("graph") && (
          <span>
            <i className="walk-line" />
            {solid.slice(0, 3).join(", ")}
          </span>
        )}
        {kinds.includes("cooccur") && (
          <span>
            <i className="walk-line is-cooccur" />
            Appear in the same papers (not a graph edge)
          </span>
        )}
        {kinds.includes("computed") && (
          <span>
            <i className="walk-line is-computed" />
            Matching papers, counted by this query (not a graph edge)
          </span>
        )}
        {kinds.includes("walk") && (
          <span>
            <i className="walk-line is-walk" />
            Ask walk (not a graph edge)
          </span>
        )}
        {ring && (
          <span>
            <i className="walk-ringkey" />
            {ring.label}
          </span>
        )}
      </div>
      <p className="walk-caption">{model.caption}</p>
    </div>
  );
};
