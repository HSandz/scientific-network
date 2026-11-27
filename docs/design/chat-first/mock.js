/* Static design reference. One renderer, real data (data.js), no app code.
   ?screen=empty|running|done|explore|trends|canvas &theme=light|dark */
const M = window.MOCK;
const params = new URLSearchParams(location.search);
const screen = params.get("screen") || "empty";
document.documentElement.classList.toggle("dark", params.get("theme") === "dark");
const phone = window.matchMedia("(max-width: 700px)").matches;
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
const color = (k) => `var(--${{ Organization: "org", Method: "method", Task: "task", Dataset: "dataset" }[k] || "org"})`;
const dot = (k) => `<span class="dot" style="background:${color(k)}"></span>`;
const short = (s, n = 34) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

function header(active) {
  const tabs = ["Ask", "Explore", "Trends", "Topics", "Organizations", "Communities", "Network"];
  return `<header><div class="brand"><span class="logo"></span>Research Network Explorer</div>
    <nav class="top">${tabs.map((t) => `<a class="${t === active ? "on" : ""}">${t}</a>`).join("")}</nav>
    <div class="spacer"></div>
    <div class="search"><span>Search the graph</span><kbd>⌘K</kbd></div>
    <button class="btn icon phone-only" aria-label="Search">⌕</button>
    <button class="btn icon desk-only" aria-label="Switch theme">◐</button>
    <button class="btn icon" aria-label="Menu">⋯</button></header>`;
}
const tabbar = (active) =>
  `<div class="tabbar">${["Ask", "Explore", "Trends", "Topics", "More"].map((t) => `<span class="${t === active ? "on" : ""}">${t}</span>`).join("")}</div>`;

function composer({ chip, running, text } = {}) {
  return `<div class="composer">${chip ? `<div class="chip">${dot(chip.kind)}${esc(chip.name)} <span class="muted">✕</span></div>` : ""}
    <div class="ph">${text || "Ask about methods, organizations, researchers or trends"}</div>
    <div class="composer-row"><button class="btn ghost" aria-label="Answer settings">⚙ Settings</button>
    <span class="muted desk-only" style="font-size:12px">Press / to type</span><div class="spacer"></div>
    <span class="send" aria-label="${running ? "Stop answer" : "Send question"}">${running ? "■" : "↑"}</span></div></div>`;
}

function stepsHtml(upTo) {
  const steps = M.planSteps;
  return `<div class="steps">${steps
    .map((s, i) => {
      const state = i < upTo ? "done" : i === upTo ? "active" : "wait";
      return `<div class="step ${state}"><i>${state === "done" ? "✓" : ""}</i><div><span class="t">${esc(s.title)}</span>${state === "done" && s.result ? `<small>${esc(s.result)}</small>` : ""}</div></div>`;
    })
    .join("")}</div>`;
}

function segs(segments, activeCite) {
  return segments.map((s) => (typeof s === "string" ? esc(s) : `<span class="cite ${s.fn === activeCite ? "on" : ""}">${s.fn}</span>`)).join("");
}
function answerHtml(activeCite) {
  const paras = M.blocks.filter((b) => b.type === "p");
  const items = M.blocks.filter((b) => b.type === "li");
  const shown = phone ? 3 : 5;
  return `<div class="answer"><p>${segs(paras[0].segs, activeCite)}</p><ul>${items
    .slice(0, shown)
    .map((b) => `<li class="${b.segs.some((s) => s.fn === activeCite) ? "on" : ""}">${segs(b.segs, activeCite)}</li>`)
    .join("")}</ul><p class="muted" style="font-size:13px">The full ranking of 15 organizations is in the Table tab.</p></div>
    <div class="disclose"><span>${esc(M.aiLabel)}</span><span>✓ Numbers checked against the query results</span><span>Recorded answer</span></div>`;
}

function conversation(state, cls = "convo") {
  if (state === "empty") {
    return `<section class="${cls}"><div class="convo-head"><span class="thread-menu">Threads ▾</span><button class="btn secondary">New thread</button></div>
    <div class="convo-body empty"><div><h1>Ask the AAAI and IJCAI research graph</h1>
    <p class="muted" style="margin-top:8px">13,617 main-track papers, 2021–2025. Answers cite the graph rows they come from.</p></div>
    ${composer()}<div class="starters">${M.starters.slice(0, phone ? 4 : 5).map((q) => `<div>${esc(q)}</div>`).join("")}</div></div></section>`;
  }
  const done = state === "done";
  const body = done
    ? `<div class="q">${esc(M.question)}</div><div class="steps-fold">✓ ${M.executedCount || 2} steps run on the graph · Show steps ▾</div>${answerHtml(2)}
       <div class="follow">${M.follow.slice(0, phone ? 0 : 1).map((f) => `<span>${esc(f)}</span>`).join("")}</div>`
    : `<div class="q">${esc(M.question)}</div>${stepsHtml(2)}`;
  const strip = `<div class="strip">${miniGraph()}<div><b>Graph · ${done ? M.walk.length : 31} nodes</b><small>${done ? "Complete walk. Tap to open." : "Step 2 of 2, updating. Tap to open."}</small></div></div>`;
  return `<section class="${cls}"><div class="convo-head"><span class="thread-menu">Tsinghua collaborators and LLM share ▾</span><button class="btn ghost">New thread</button></div>
    <div class="convo-body">${body}</div>${strip}${composer({ running: !done, text: done ? "Ask a follow-up question" : "Answer in progress" })}</section>`;
}

function miniGraph() {
  let s = "";
  for (let i = 0; i < 12; i++) s += `<line x1="8" y1="20" x2="${40 + (i % 2) * 28}" y2="${3 + i * 3.1}" stroke="var(--control)"/><circle cx="${40 + (i % 2) * 28}" cy="${3 + i * 3.1}" r="2.2" fill="var(--org)"/>`;
  return `<svg viewBox="0 0 76 40" aria-hidden="true">${s}<circle cx="8" cy="20" r="5" fill="var(--org)"/></svg>`;
}

/* ---------- Walk: layered layout (question, intermediates, ranked results) ---------- */
const NS = (w, h, inner) => `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Graph">${inner}</svg>`;
const edge = (a, b, o = {}) =>
  `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke="${o.stroke || "var(--control)"}" stroke-width="${o.width || 1}" stroke-opacity="${o.opacity ?? 0.7}" ${o.walk ? 'stroke-dasharray="4 4"' : ""}/>`;
const node = (p, kind, r, ring) => `<circle cx="${p.x}" cy="${p.y}" r="${r}" fill="${color(kind)}" stroke="${ring ? "var(--ink)" : "var(--page)"}" stroke-width="${ring ? 2.5 : 1.5}"/>`;
const label = (x, y, text, o = {}) =>
  `<text x="${x}" y="${y}" text-anchor="${o.anchor || "start"}" class="${o.cls || ""}">${esc(text)}${o.value ? ` <tspan class="v">${o.value}</tspan>` : ""}</text>`;

function walkSvg(w, h, state) {
  const subject = M.walk.find((n) => n.id === M.subject);
  const results = M.walk.filter((n) => n.result);
  const method = M.walk.find((n) => n.kind === "Method");
  const others = M.walk.filter((n) => !n.result && n.id !== M.subject && n.kind !== "Method");
  let lines = "", marks = "";
  const root = { x: Math.max(150, w * 0.15), y: h / 2 };
  const column = (list, x, top, bottom) => list.map((n, i) => ({ n, x: x + (i % 2) * 0, y: top + (i * (bottom - top)) / Math.max(1, list.length - 1) }));
  if (state === "running") {
    // Only step 1 has arrived: the 30 strongest of 100 collaborators, in two ranks.
    const a = column(M.step1.slice(0, 15), w * 0.34, 22, h - 84);
    const b = column(M.step1.slice(15, 30), w * 0.69, 38, h - 68);
    [...a, ...b].forEach((p) => {
      lines += edge(root, p, { width: 0.6 + p.n.support / 20, opacity: 0.55 });
      marks += node(p, "Organization", 6) + label(p.x + 12, p.y + 4.5, p.n.short);
    });
  } else {
    const mid = column(others, w * 0.31, 16, h - 64);
    const res = column(results, w * 0.6, 28, h - 76);
    const m = { x: w - 90, y: h / 2 };
    mid.forEach((p) => {
      lines += edge(root, p, { opacity: 0.35 });
      marks += node(p, "Organization", 4.5) + label(p.x + 10, p.y + 4.5, short(p.n.short, 28), { cls: "dim" });
    });
    res.forEach((p, i) => {
      const hot = i === 0;
      lines += edge(root, p, { opacity: hot ? 1 : 0.45, width: hot ? 2.5 : 1, stroke: hot ? "var(--ink)" : undefined });
      lines += edge(p, m, { walk: true, opacity: hot ? 1 : 0.55, stroke: hot ? "var(--ink)" : "var(--muted)" });
      marks += node(p, "Organization", hot ? 9 : 7, true) + label(p.x + 13, p.y + 4.5, short(p.n.short, 30), { value: p.n.value, cls: hot ? "strong" : "" });
    });
    marks += node(m, "Method", 13) + label(m.x, m.y + 32, "Large language", { anchor: "middle", cls: "strong" }) + label(m.x, m.y + 48, "models", { anchor: "middle", cls: "strong" });
  }
  marks += node(root, "Organization", 15) + label(root.x - 22, root.y - 3, "Tsinghua", { anchor: "end", cls: "strong" }) + label(root.x - 22, root.y + 13, "University", { anchor: "end", cls: "strong" });
  return NS(w, h, lines + marks);
}

/* Phone canvas: the same layers stacked top to bottom, so every node keeps a label. */
function phoneWalkSvg(w) {
  const results = M.walk.filter((n) => n.result);
  const others = M.walk.filter((n) => !n.result && n.id !== M.subject && n.kind !== "Method");
  const root = { x: 24, y: 24 };
  let lines = "", marks = node(root, "Organization", 12) + label(44, 29, "Tsinghua University", { cls: "strong" });
  results.forEach((n, i) => {
    const p = { x: 52, y: 62 + i * 27 };
    lines += `<path d="M${root.x} ${root.y} V${p.y} H${p.x}" fill="none" stroke="var(--control)"/>`;
    marks += node(p, "Organization", 6, true) + label(66, p.y + 4.5, short(n.short, 31)) + label(w - 10, p.y + 4.5, n.value, { anchor: "end", cls: "strong" });
  });
  const base = 62 + results.length * 27 + 8;
  marks += node({ x: 24, y: base + 4 }, "Method", 9) + label(40, base + 8, "Large language models", { cls: "strong" });
  marks += label(14, base + 40, "20 other collaborators", { cls: "dim strong" });
  others.forEach((n, i) => {
    const x = 20 + (i % 2) * (w / 2), y = base + 62 + Math.floor(i / 2) * 22;
    marks += node({ x, y }, "Organization", 4) + label(x + 9, y + 4.5, short(n.short, 22), { cls: "dim" });
  });
  return { height: base + 62 + 10 * 22 + 50, svg: lines + marks };
}

/* ---------- Explore: connected, labelled overview ---------- */
function exploreGraph() {
  const methods = M.explore.methods.slice(0, phone ? 6 : 12);
  const ids = new Set(methods.map((m) => m.id));
  const nodes = new Map(methods.map((m) => [m.id, { id: m.id, name: m.name, kind: "Method", papers: m.papers }]));
  const edges = [];
  for (const m of methods) {
    for (const [kind, n] of [["Task", phone ? 1 : 2], ["Dataset", 1]]) {
      M.explore.links.filter((l) => l.method === m.id && l.label === kind && l.shared >= 2).slice(0, n).forEach((l) => {
        if (!nodes.has(l.id)) nodes.set(l.id, { id: l.id, name: l.name, kind, papers: 0 });
        edges.push([m.id, l.id, l.shared]);
      });
    }
  }
  M.explore.co.filter((c) => ids.has(c.a) && ids.has(c.b) && c.shared >= 3).forEach((c) => edges.push([c.a, c.b, c.shared]));
  // Keep the largest connected component only.
  const adj = new Map([...nodes.keys()].map((k) => [k, []]));
  edges.forEach(([a, b]) => { adj.get(a).push(b); adj.get(b).push(a); });
  let best = new Set();
  const seen = new Set();
  for (const k of nodes.keys()) {
    if (seen.has(k)) continue;
    const comp = new Set([k]), todo = [k];
    while (todo.length) for (const n of adj.get(todo.pop())) if (!comp.has(n)) { comp.add(n); todo.push(n); }
    comp.forEach((c) => seen.add(c));
    if (comp.size > best.size) best = comp;
  }
  return { nodes: [...nodes.values()].filter((n) => best.has(n.id)), edges: edges.filter(([a]) => best.has(a)) };
}

function layout(g, w, h, pad) {
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const P = new Map(g.nodes.map((n) => [n.id, { x: rnd() * 1000, y: rnd() * 1000, n }]));
  const list = [...P.values()];
  for (let it = 0; it < 700; it++) {
    const t = 30 * (1 - it / 700) + 0.5;
    list.forEach((p) => (p.f = { x: (500 - p.x) * 0.012, y: (500 - p.y) * 0.012 }));
    for (const a of list) for (const b of list) if (a !== b) {
      const dx = a.x - b.x, dy = a.y - b.y, d2 = Math.max(100, dx * dx + dy * dy);
      a.f.x += (dx / d2) * 9000; a.f.y += (dy / d2) * 9000;
    }
    for (const [s, t2] of g.edges) {
      const a = P.get(s), b = P.get(t2), dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, k = (d - 120) * 0.03;
      a.f.x += (dx / d) * k; a.f.y += (dy / d) * k; b.f.x -= (dx / d) * k; b.f.y -= (dy / d) * k;
    }
    list.forEach((p) => { const d = Math.hypot(p.f.x, p.f.y) || 1; p.x += (p.f.x / d) * Math.min(d, t); p.y += (p.f.y / d) * Math.min(d, t); });
  }
  const xs = list.map((p) => p.x), ys = list.map((p) => p.y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  list.forEach((p) => { p.x = pad.l + ((p.x - x0) / (x1 - x0)) * (w - pad.l - pad.r); p.y = pad.t + ((p.y - y0) / (y1 - y0)) * (h - pad.t - pad.b); });
  return P;
}

/* Greedy label placement: methods first; a label that cannot avoid others is left to its tooltip. */
function exploreSvg(w, h, opts = {}) {
  const g = exploreGraph();
  const P = layout(g, w, h, opts.pad || { l: 70, r: 90, t: 34, b: 60 });
  const radius = (n) => (n.kind === "Method" ? 6 + Math.sqrt(n.papers) / 2.2 : 5);
  const boxes = [...P.values()].map((p) => { const r = radius(p.n); return [p.x - r, p.y - r, p.x + r, p.y + r]; });
  const hit = (b) => b[0] < 4 || b[2] > w - (opts.reserve || 4) || b[1] < 2 || b[3] > h - 2 || boxes.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
  const ctx = document.createElement("canvas").getContext("2d");
  let lines = g.edges.map(([a, b, n]) => edge(P.get(a), P.get(b), { width: 0.8 + Math.sqrt(n) / 2, opacity: 0.65 })).join("");
  let marks = "";
  const order = [...P.values()].sort((a, b) => (b.n.kind === "Method") - (a.n.kind === "Method") || b.n.papers - a.n.papers);
  let named = 0;
  for (const p of order) {
    const r = radius(p.n), strong = p.n.kind === "Method";
    // Try the long form first, then a shorter one, so a crowded node still gets a name.
    for (const limit of phone ? [20, 14, 10] : [28, 18, 12]) {
    const text = short(p.n.name, limit);
    ctx.font = `${strong ? 700 : 400} 13px "Atkinson Hyperlegible Next", sans-serif`;
    const tw = ctx.measureText(text).width + 4;
    let placed = false;
    const spots = [[p.x + r + 5, p.y + 4, "start"], [p.x - r - 5, p.y + 4, "end"], [p.x, p.y - r - 6, "middle"], [p.x, p.y + r + 15, "middle"], [p.x + r, p.y - r - 3, "start"], [p.x - r, p.y + r + 12, "end"]];
    for (const [x, y, anchor] of spots) {
      const left = anchor === "start" ? x : anchor === "end" ? x - tw : x - tw / 2;
      const box = [left, y - 12, left + tw, y + 4];
      if (!hit(box)) { boxes.push(box); marks += label(x, y, text, { anchor, cls: strong ? "strong" : "" }); named++; placed = true; break; }
    }
    if (placed) break;
    }
    marks = node(p, p.n.kind, r) + marks;
  }
  return { svg: NS(w, h, lines + marks), nodes: g.nodes.length, edges: g.edges.length, named, positions: P };
}

const legend = (items) => `<div class="legend">${items}</div>`;
const walkLegend = legend(`<span>${dot("Organization")}Organization</span><span>${dot("Method")}Method</span><span><i class="line"></i>Co-authored with</span><span><i class="line walk"></i>Ask walk (not a graph edge)</span><span>Ringed: ranked results, share change in points</span>`);
const evidenceTabs = `<div class="seg"><span class="on">Graph</span><span>Chart</span><span>Table</span><span>Papers</span></div>`;

function canvasPane(state) {
  const bar =
    state === "empty"
      ? `<div class="canvas-bar"><div class="seg"><span class="on">Graph</span></div><span class="muted desk-only">Overview: most-used methods with their tasks and datasets</span><div class="spacer"></div><button class="btn secondary">Explore graph</button></div>`
      : `<div class="canvas-bar">${evidenceTabs}<div class="spacer"></div><button class="btn ghost">Back to explore</button><button class="btn secondary">Explore graph</button></div>`;
  return `<div class="resize desk-only"></div><main class="canvas desk-only">${bar}<div class="stage" id="stage"></div>${
    state === "empty" ? legend(`<span>${dot("Method")}Method</span><span>${dot("Task")}Task</span><span>${dot("Dataset")}Dataset</span><span>Line width: papers that mention both</span>`) : walkLegend
  }</main>`;
}

function exploreScreen() {
  const I = M.inspector;
  const max = Math.max(...I.yearly);
  const spark = `<svg viewBox="0 0 296 48" style="width:100%;height:48px"><polyline fill="none" stroke="var(--rising)" stroke-width="2.5" points="${I.yearly.map((v, i) => `${6 + i * 71},${42 - (v / max) * 36}`).join(" ")}"/></svg>`;
  return `${header("Explore")}<div class="work"><div class="rail"><button class="btn icon" aria-label="Open conversation">»</button><span class="vert">Ask</span></div>
  <main class="canvas"><div class="canvas-bar">
    <button class="btn secondary">Methods, tasks and datasets ▾</button>
    <div class="seg" aria-label="Graph version"><span class="on">Enriched</span><span>v4</span></div>
    <button class="btn ghost desk-only">Layout: Force ▾</button><button class="btn ghost">Filters</button>
    <div class="spacer desk-only"></div>
    <button class="btn ghost desk-only">Paths</button><button class="btn ghost desk-only">Compare</button>
    <div class="seg desk-only"><span class="on">Graph</span><span>Table</span></div><button class="btn icon" aria-label="Caveats, zoom, export and more">⋯</button></div>
    <div class="stage" id="stage"></div>
    ${legend(`<span>${dot("Method")}Method</span><span>${dot("Task")}Task</span><span>${dot("Dataset")}Dataset</span><span>Line width: papers that mention both</span>`)}
    <aside class="inspector desk-only"><div style="display:flex;justify-content:space-between;gap:8px"><div><span class="chip">${dot("Method")}Method</span><h2 style="margin-top:6px">${esc(I.name)}</h2><div class="muted num">${I.papers} papers · trend: ${I.class}</div></div><button class="btn icon" aria-label="Close">✕</button></div>
      <div style="display:flex;gap:8px"><button class="btn primary">Ask about this</button><button class="btn secondary">Open full page</button></div>
      <div><h3>Share of papers, 2021–2025</h3>${spark}</div>
      <div><h3>Leading organizations (specialization · papers)</h3>${I.orgs.map((o) => `<div class="kv"><span>${esc(o.name)}</span><span class="num">${o.v.toFixed(1)} · ${o.s} of ${o.t}</span></div>`).join("")}</div>
      <div><h3>Related subjects</h3><div class="chips">${I.related.map((r) => `<span class="chip">${esc(r)}</span>`).join("")}</div></div>
      <div class="desk-only"><h3>Most cited in this corpus</h3>${I.top.map((t) => `<div class="kv"><span>${esc(t)}</span></div>`).join("")}</div>
      <div class="muted" style="font-size:12px;margin-top:auto">Graph enriched-cb371912e308 · extracted method labels are AI-assessed</div></aside>
  </main></div>${tabbar("Explore")}`;
}

function trendsScreen() {
  const T = M.trends;
  const rows = T.strip.slice(0, phone ? 9 : 12);
  const max = Math.max(...rows.flatMap((r) => r.share));
  const cls = (c) => (c === "declining" ? "var(--falling)" : c === "rising" || c === "emerging" ? "var(--rising)" : "var(--muted)");
  const years = phone ? [2021, 2023, 2025] : T.years;
  const table = `<div class="card"><table><thead><tr><th style="width:${phone ? 40 : 34}%">Method or task</th>${phone ? "" : '<th style="width:12%">Trend</th>'}${years.map((y) => `<th style="text-align:center">${y}</th>`).join("")}<th style="width:${phone ? 40 : 190}px"></th></tr></thead><tbody>${rows
    .map((r, i) => {
      const fill = r.class === "declining" ? "var(--falling-fill)" : r.class === "stable" ? "120 132 146" : "var(--rising-fill)";
      const acts = i === 1 && !phone
        ? `<div class="rowacts"><button class="btn secondary">Ask</button><button class="btn secondary">Show on canvas</button></div>`
        : `<div class="rowacts"><button class="btn icon" aria-label="Row actions">⋯</button></div>`;
      return `<tr class="${i === 1 && !phone ? "hover" : ""}"><td>${dot(r.kind)} ${esc(short(r.name, phone ? 18 : 34))}</td>${phone ? "" : `<td style="color:${cls(r.class)}">${r.class}</td>`}${years
        .map((y) => { const v = r.share[T.years.indexOf(y)]; return `<td><span class="heat" style="background:rgb(${fill} / ${0.05 + (v / max) * 0.4})">${(v * 100).toFixed(1)}%</span></td>`; })
        .join("")}<td>${acts}</td></tr>`;
    })
    .join("")}</tbody></table></div>`;
  return `${header("Trends")}<div class="work"><main class="page"><div class="page-title"><h1>Method and task trends</h1><button class="btn ghost">Methods and caveats</button></div>
    <p class="muted">Share of all main-track AAAI and IJCAI papers each year. Trend classes are descriptive (p ≤ 0.10 per subject, no multiple-testing correction).</p>${table}
    <p class="muted" style="font-size:12px">Method and task labels are extracted by a model and AI-assessed; they cover only part of the papers. The chart and leaderboards follow below the table at this width.</p></main>
    <div class="desk-only" style="display:contents">${conversation("empty-dock", "convo dock")}</div></div>${tabbar("Trends")}`;
}

function dockedEmpty() {
  return `<section class="convo dock"><div class="convo-head"><span class="thread-menu">Threads ▾</span><button class="btn ghost" aria-label="Collapse conversation">Collapse »</button></div>
    <div class="convo-body" style="justify-content:flex-end"><p class="muted">Ask about a row, or type a question. “Show on canvas” opens the answer's walk in Ask.</p></div>
    ${composer({ chip: { kind: "Method", name: "Large Language Models (LLMs)" }, text: "Which organizations specialize in this?" })}</section>`;
}

function sheet() {
  const s = phoneWalkSvg(window.innerWidth);
  return `<div class="scrim"></div><div class="sheet"><div class="canvas-bar">${evidenceTabs}<div class="spacer"></div><button class="btn secondary">Close graph</button></div>
    <div class="stage" style="overflow:hidden"><svg viewBox="0 0 ${window.innerWidth} ${s.height}" style="position:static;width:100%;height:${s.height}px">${s.svg}</svg></div>
    <div class="legend" style="padding-top:6px"><span>${dot("Organization")}Organization</span><span>${dot("Method")}Method</span><span>Ringed: ranked results, share change in points. Scroll for all 37 nodes.</span></div></div>`;
}

function render() {
  const app = $("#app");
  if (screen === "explore") app.innerHTML = `<div class="frame">${exploreScreen()}</div>`;
  else if (screen === "trends") {
    app.innerHTML = `<div class="frame">${trendsScreen()}</div>`;
    const d = document.querySelector(".dock");
    if (d) d.outerHTML = phone ? "" : dockedEmpty();
  } else {
    const state = screen === "canvas" ? "done" : screen;
    app.innerHTML = `<div class="frame">${header("Ask")}<div class="work">${conversation(state)}${canvasPane(state)}</div>${tabbar("Ask")}</div>${screen === "canvas" ? sheet() : ""}`;
  }
  const stage = $("#stage");
  if (!stage || !stage.clientWidth) return;
  const w = stage.clientWidth, h = stage.clientHeight;
  if (screen === "explore") {
    const g = exploreSvg(w, h, phone ? { pad: { l: 60, r: 70, t: 24, b: 70 } } : { pad: { l: 90, r: 520, t: 30, b: 70 }, reserve: 354 });
    stage.innerHTML = g.svg + `<div class="status"><span class="num">${g.nodes} nodes · ${g.edges} links · ${g.named} named at this zoom</span></div>`;
  } else if (screen === "empty") {
    const g = exploreSvg(w, h);
    stage.innerHTML = g.svg + `<div class="status">Ask a question to see its walk drawn here.</div>`;
  } else if (screen === "running") {
    stage.innerHTML = walkSvg(w, h, "running") + `<div class="status"><span class="pulse"></span><span class="num">Step 2 of 2 · comparing paper shares · 100 collaborators found, 30 strongest shown</span></div>`;
  } else {
    stage.innerHTML = walkSvg(w, h, "done") + `<div class="status num">Walk complete · 37 nodes · 15 ranked results · citation 2 highlighted</div>`;
  }
}
document.fonts.ready.then(() => { render(); document.body.dataset.ready = "1"; });
