/**
 * Explore mode on the enriched graph (run with EXPLORER_NEO4J_URI=bolt://127.0.0.1:7690):
 * the connected overview, the one-row toolbar, the graph-version switch, the filter panel
 * and the single status line.
 */
import { test, expect, type Page } from "@playwright/test";
import fs from "fs";
import path from "path";
import { openFilters } from "./helpers/nav";

const OUT = path.join(process.env.NAVIGATOR_RUN_DIR || "/tmp/explore-mode", "screens");
fs.mkdirSync(OUT, { recursive: true });

type Rect = { x1: number; y1: number; x2: number; y2: number };
const canvas = (page: Page) => page.getByTestId("sigma-canvas-container");

async function drawn(page: Page) {
  return canvas(page).evaluate((el: any) => {
    const sigma = el.__sigma;
    const graph = sigma?.getGraph();
    const order: number = graph?.order || 0;
    const seen = new Set<string>(order ? [graph.nodes()[0]] : []);
    const todo = [...seen];
    while (todo.length)
      for (const next of graph.neighbors(todo.pop()!))
        if (!seen.has(next)) (seen.add(next), todo.push(next));
    return {
      order,
      connected: seen.size === order,
      labels: JSON.parse(el.dataset.renderedLabels || "[]") as Array<{ id: string; rect: Rect }>,
      degrees: Object.fromEntries((graph?.nodes() || []).map((n: string) => [n, graph.degree(n)])) as Record<string, number>,
    };
  });
}

function overlapping(rects: Rect[]) {
  let n = 0;
  for (let i = 0; i < rects.length; i++)
    for (let j = i + 1; j < rects.length; j++) {
      const a = rects[i], b = rects[j];
      if (a.x1 < b.x2 && a.x2 > b.x1 && a.y1 < b.y2 && a.y2 > b.y1) n++;
    }
  return n;
}

async function openExplore(page: Page) {
  await page.goto("/explore");
  await expect.poll(async () => (await drawn(page).catch(() => ({ order: 0 }))).order, { timeout: 45_000 }).toBeGreaterThan(0);
}

for (const [width, height, nodes] of [[1440, 900, 30], [1024, 800, 30], [390, 844, 12]] as const) {
  test(`overview at ${width}: connected, every node named, nothing overlaps or scrolls sideways`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const errors: string[] = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    await openExplore(page);
    await expect.poll(async () => {
      const d = await drawn(page);
      return d.order - d.labels.length;
    }).toBe(0);
    const d = await drawn(page);
    expect(d.order).toBeGreaterThanOrEqual(nodes);
    expect(d.connected).toBe(true);
    expect(overlapping(d.labels.map((l) => l.rect))).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);

    // One toolbar row with nothing pushed off it.
    const toolbar = page.getByTestId("explore-toolbar");
    expect((await toolbar.boundingBox())!.height).toBeLessThan(70);
    const controls = await toolbar.evaluate((el) =>
      [...el.querySelectorAll<HTMLElement>("button, select")].filter((c) => c.offsetParent).map((c) => c.getBoundingClientRect().right),
    );
    expect(Math.max(...controls)).toBeLessThanOrEqual(width);

    // One status line, clear of the zoom buttons.
    const status = (await page.getByTestId("canvas-status").boundingBox())!;
    expect(status.height).toBeLessThan(width < 640 ? 90 : 56);
    const zoom = (await page.getByRole("group", { name: "Zoom" }).boundingBox())!;
    expect(status.x + status.width).toBeLessThanOrEqual(zoom.x);
    await expect(page.getByTestId("left-sidebar")).toHaveCount(0);
    await page.screenshot({ path: path.join(OUT, `explore-overview-${width}.png`) });
    expect(errors).toEqual([]);
  });
}

test("a link in the overview says it is a count, and the inspector card clears the canvas controls", async ({ page }) => {
  await openExplore(page);
  const edge = await canvas(page).evaluate((el: any) => {
    const id = el.__sigma.getGraph().edges()[0];
    (window as any).__explorerStore.getState().selectEdge(id, "overview link");
    return id as string;
  });
  expect(edge).toMatch(/^overview:/);
  await expect(page.getByTestId("overview-edge")).toContainText("not a link stored in the graph");
  await expect(page.getByTestId("edge-evidence-panel")).toHaveCount(0);

  const card = (await page.getByTestId("right-inspector").boundingBox())!;
  for (const box of [page.getByTestId("canvas-status"), page.getByRole("group", { name: "Zoom" })]) {
    const b = (await box.boundingBox())!;
    expect(b.x + b.width).toBeLessThanOrEqual(card.x);
  }
});

test("the Enriched | v4 switch shows exactly the v4 inventory, hides Method, Task and Dataset, and restores the overview", async ({ page }) => {
  await openExplore(page);
  const versions = page.getByRole("radiogroup", { name: "Graph version" });
  await expect(versions.getByRole("radio")).toHaveCount(2);
  await expect(page.getByTestId("graph-version-badge")).toHaveText("50,144 nodes · 242,048 links");

  // Arrow keys move the choice, as in any radio group.
  await versions.getByRole("radio", { name: "Enriched" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("v4-switch")).toBeFocused();
  await expect(page.getByTestId("v4-switch")).toHaveAttribute("aria-checked", "true");
  await expect(page.getByTestId("graph-version-badge")).toHaveText("47,875 nodes · 225,731 links", { timeout: 20_000 });
  await expect(page.getByTestId("full-projection-counts")).toContainText("47,875 / 225,731", { timeout: 45_000 });
  await expect(page.getByTestId("open-view-menu")).toContainText("Core ecosystem");
  for (const label of ["Method", "Task", "Dataset"])
    await expect(page.getByTestId("graph-legend")).not.toContainText(label);

  // The core ecosystem names its busiest nodes without zooming, and only those.
  await expect.poll(async () => (await drawn(page)).labels.length).toBeGreaterThanOrEqual(18);
  const d = await drawn(page);
  const cut = Object.values(d.degrees).sort((a, b) => b - a)[24];
  expect(d.labels.length).toBeLessThanOrEqual(25);
  expect(d.labels.every((l) => d.degrees[l.id] >= cut)).toBe(true);
  expect(overlapping(d.labels.map((l) => l.rect))).toBe(0);
  await page.screenshot({ path: path.join(OUT, "explore-v4-1440.png") });

  await versions.getByRole("radio", { name: "Enriched" }).click();
  await expect(page.getByTestId("open-view-menu")).toContainText("Methods, tasks and datasets");
});

test("filters slide over the canvas; Escape closes them and the menus and returns focus", async ({ page }) => {
  await openExplore(page);
  const before = (await canvas(page).boundingBox())!;
  await openFilters(page);
  await expect(page.getByTestId("close-left-sidebar")).toBeFocused();
  expect((await canvas(page).boundingBox())!.width).toBe(before.width);
  await expect(page.getByTestId("overview-filter-note")).toBeVisible();
  await expect(page.getByTestId("filter-node-limit")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("left-sidebar")).toHaveCount(0);
  await expect(page.getByTestId("toggle-left-sidebar")).toBeFocused();

  for (const id of ["open-view-menu", "open-export-menu"]) {
    const button = page.getByTestId(id);
    await button.click();
    await expect(button).toHaveAttribute("aria-expanded", "true");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Escape");
    await expect(button).toHaveAttribute("aria-expanded", "false");
    await expect(button).toBeFocused();
  }

  // The older, wider slice is still one choice away.
  await page.getByTestId("open-view-menu").click();
  await page.getByTestId("toolbar-preset-select").selectOption("methods_tasks_datasets");
  await expect.poll(async () => (await drawn(page)).order, { timeout: 45_000 }).toBeGreaterThan(60);
});

test("the empty Ask canvas draws the overview, and a subject goes into the question box", async ({ page }) => {
  await page.goto("/");
  const map = page.getByTestId("ask-overview");
  await expect(map.getByTestId("overview-node").first()).toBeVisible({ timeout: 45_000 });
  const total = await map.getByTestId("overview-node").count();
  expect(total).toBeGreaterThanOrEqual(30);
  await expect.poll(() => map.getByTestId("overview-name").count()).toBeGreaterThanOrEqual(total - 2);
  const boxes = await map.getByTestId("overview-name").evaluateAll((els) =>
    els.map((el) => {
      const r = el.getBoundingClientRect();
      return { x1: r.left, y1: r.top, x2: r.right, y2: r.bottom };
    }),
  );
  expect(overlapping(boxes)).toBe(0);
  await page.screenshot({ path: path.join(OUT, "ask-empty-overview.png") });

  await map.getByRole("button", { name: /^graph neural networks, method/ }).press("Enter");
  await expect(page.getByTestId("ask-chip")).toContainText("graph neural networks");
  await expect(page.locator("textarea")).toBeFocused();

  await page.getByTestId("overview-open-explore").click();
  await expect(page).toHaveURL(/\/explore$/);
});
