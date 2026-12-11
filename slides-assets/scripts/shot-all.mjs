// Adapted from the Explorer shot-all.mjs route loop.
import fs from "node:fs";
import path from "node:path";
import { assets, finish, open, shot } from "./shot.mjs";
import { captureAsk } from "./shot-ask.mjs";

fs.mkdirSync(path.join(assets, "screenshots"), { recursive: true });
const groupFile = path.join(assets, "../reports/final-exam/analysis-v3/communities/groups-organizations.csv");
const groupId = fs.readFileSync(groupFile, "utf8").match(/^(organization:[^,]+),Tsinghua University,/m)[1];
const chart = (label) => `[data-chart-label="${label}"][data-chart-rendered="true"]`;
const pages = [
  ["slide20-pulse", "/", '[data-testid="ask-overview"]', [
    ["hoi-thoai", ".ask-pane"],
    ["do-thi", '[data-testid="ask-overview"]'],
  ]],
  ["slide20-topic-diffusion", "/topics/method:Q114617315", chart("Subject annual share chart"), [
    ["ti-trong", chart("Subject annual share chart")],
    ["nhom-nghien-cuu", chart("Leading groups specialisation")],
  ], true],
  ["slide20-map", "/map", chart("Cluster map"), [
    ["ban-do", chart("Cluster map")],
    ["cum-nghien-cuu", '[data-testid="community-list"]'],
  ]],
  ["slide20-groups-tsinghua", `/groups/${groupId}`, '[data-testid="group-profile"]', [
    ["chuyen-mon", chart("Organization specialisations")],
    ["ma-tran", chart("Organization by topic matrix")],
  ]],
  ["slide22-network", "/network", '[data-testid="network-verdict"]', [
    ["small-world", 'section:has(h2:text-matches("small-world metrics"))'],
    ["duong-di", chart("Path length distribution")],
    ["bac", chart("Degree distribution")],
    ["dien-tien-l", chart("Path length by year")],
    ["dien-tien-c", chart("Clustering by year")],
    ["pagerank", chart("Centrality ranking")],
  ], true],
  ["slide20-trends", "/trends", chart("Trends heat map"), [
    ["ti-trong", chart("Trend share lines")],
    ["heat-table", chart("Trends heat map")],
    ["pulse", '[data-testid="thermal-strip"]'],
  ]],
];

async function guard(name, fn) {
  try { await fn(); }
  catch (error) { console.log(`MISSING ${name}: ${error.message.split("\n").slice(0, 5).join(" ")}`); }
}

for (const [name, route, loaded, crops, long] of pages) {
  if (process.env.ONLY && !process.env.ONLY.split(",").includes(name)) continue;
  await guard(name, async () => {
    const page = await open(route);
    page.setDefaultTimeout(9000);
    try {
      await page.locator(loaded).first().waitFor();
      const dock = page.getByTestId("collapse-ask-dock");
      if (await dock.isVisible()) await dock.click();
      await shot(page, name);
      if (route !== "/") {
        // Let locator screenshots include content taller than the internal main scroller.
        await page.addStyleTag({ content:
          ".app-shell, .shell-main, #main-content { height: auto !important; overflow: visible !important; } " +
          ".map-list ul { max-height: none !important; } .topbar { position: static !important; } " +
          ".matrix-scroll { overflow: visible !important; }" });
      }
      for (const [label, selector] of crops) {
        const crop = `${name}-crop-${label}`;
        await guard(crop, async () => {
          if (label === "ma-tran") await page.getByTestId("groups-matrix-tab").click();
          await shot(page, crop, page.locator(selector).first());
        });
      }
      if (long) {
        await page.evaluate(() => {
          for (const selector of [".app-shell", ".shell-main", "#main-content"]) {
            const el = document.querySelector(selector);
            if (el) Object.assign(el.style, { height: "auto", overflow: "visible" });
          }
          window.scrollTo(0, 0);
        });
        await shot(page, name + "-full", null, true);
      }
    } finally {
      await page.close();
    }
  });
}
if (!process.env.ONLY || process.env.ONLY.split(",").includes("slide18-ask-tsinghua")) {
  await guard("slide18-ask-tsinghua", captureAsk);
}
await finish();
