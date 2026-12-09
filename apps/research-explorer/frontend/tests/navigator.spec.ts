import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * End-to-end verification of the unified graph-first workspace against the enriched graph
 * (neo4j-enriched, Bolt 7690). The live Ask test also requires the local language model
 * on port 8081 and skips cleanly when unavailable.
 */
const HERE = path.dirname(fileURLToPath(import.meta.url));
const RUN_DIR =
  process.env.NAVIGATOR_RUN_DIR ||
  path.resolve(HERE, "../../../../reports/runs/WORK-2026-11-27-001");
const LLM_URL = process.env.NAVIGATOR_LLM_URL || "http://127.0.0.1:8081/v1";
const LOAD_BUDGET_MS = 2500;
const timings: Record<string, number> = {};
const coldTimings: Record<string, number> = {};
const pageErrors = new WeakMap<Page, string[]>();

async function open(page: Page, route: string, ready: string) {
  if (page.url() === "about:blank") {
    const cold0 = Date.now();
    await page.goto("/about");
    await expect(page.getByTestId("about-versions")).toBeVisible({ timeout: 20_000 });
    coldTimings[route] = Date.now() - cold0;
    if (route === "/explore") {
      // Also record cold lazy-chunk load of SigmaGraphCanvas without counting Vite dev transform against the budget
      const tCold = Date.now();
      await page.evaluate((to) => {
        window.history.pushState({}, "", to);
        window.dispatchEvent(new PopStateEvent("popstate"));
      }, route);
      await expect(page.locator(ready).first()).toBeVisible({ timeout: 20_000 });
      coldTimings[route] = Date.now() - tCold;
      return;
    }
  }
  const t0 = Date.now();
  await page.evaluate((to) => {
    window.history.pushState({}, "", to);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, route);
  await expect(page.locator(ready).first()).toBeVisible({ timeout: 12_000 });
  const ms = Date.now() - t0;
  timings[route] = ms;
  expect(ms, `${route} load time`).toBeLessThan(LOAD_BUDGET_MS);
}

async function expectChart(page: Page, label: string) {
  const chart = page.locator(`[data-chart-label="${label}"]`).first();
  await chart.scrollIntoViewIfNeeded();
  await expect(chart).toHaveAttribute("data-chart-rendered", "true", { timeout: 10_000 });
  expect(Number(await chart.getAttribute("data-chart-point-count"))).toBeGreaterThan(0);
  const marks = await chart.evaluate(
    (el) =>
      Array.from(el.querySelectorAll("*")).filter((m) => {
        const b = m.getBoundingClientRect();
        if (!(b.width > 0 || b.height > 0)) return false;
        if (m instanceof SVGGeometryElement) return true;
        const bg = getComputedStyle(m).backgroundColor;
        return bg !== "transparent" && bg !== "rgba(0, 0, 0, 0)";
      }).length,
  );
  expect(marks, `${label}: painted marks`).toBeGreaterThan(0);
}

async function expectVisibleFocus(page: Page, stops = 4) {
  await page.locator("#main-content").focus();
  for (let i = 0; i < stops; i++) {
    await page.keyboard.press("Tab");
    const ring = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el || el === document.body) return "nothing focused";
      const has = (n: Element) => {
        const s = getComputedStyle(n);
        return (
          (s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0) ||
          s.boxShadow !== "none"
        );
      };
      const wrapper = el.parentElement;
      return has(el) || (wrapper && has(wrapper)) ? "ok" : el.outerHTML.slice(0, 160);
    });
    expect(ring).toBe("ok");
  }
}

test.describe("Graph-first workspace & Research Trend Navigator (Bolt 7690)", () => {
  test.use({ colorScheme: "light", viewport: { width: 1440, height: 900 } });

  test.beforeAll(async ({ request }) => {
    for (const url of [
      "/api/graph/summary?graph=enriched",
      "/api/views/heterogeneous?limit=120",
      "/api/pulse",
      "/api/trends?kind=Method",
      "/api/groups",
      "/api/communities",
      "/api/network-science",
      "/api/subjects?limit=5",
      "/api/about-data",
    ]) {
      await request.get(url, { timeout: 40_000 }).catch(() => undefined);
    }
  });

  test.beforeEach(async ({ page }) => {
    const errors: string[] = [];
    pageErrors.set(page, errors);
    page.on("pageerror", (e) => errors.push(e.message));
  });

  test.afterEach(async ({ page }) => {
    expect(pageErrors.get(page)).toEqual([]);
  });

  test.afterAll(() => {
    fs.mkdirSync(RUN_DIR, { recursive: true });
    fs.writeFileSync(
      path.join(RUN_DIR, "load-timings.json"),
      JSON.stringify(
        {
          budget_ms: LOAD_BUDGET_MS,
          in_app_ms: timings,
          cold_dev_server_shell_ms: coldTimings,
        },
        null,
        2,
      ) + "\n",
    );
  });

  test("Explore (/explore): enriched default, v4 switch, rich inspector & Open full page", async ({
    page,
  }) => {
    await open(page, "/explore", '[data-testid="sigma-canvas-container"] canvas');
    await expect(page).toHaveTitle(/^Explore .*Research Network Explorer/);
    await expect(page.getByTestId("full-projection-counts")).toContainText("50,144", {
      timeout: 15_000,
    });
    const v4Switch = page.getByTestId("v4-switch");
    await expect(v4Switch).toBeEnabled();
    await expect(v4Switch).toHaveAttribute("aria-checked", "false");
    await expect(page.getByTestId("graph-legend")).toContainText("Method");

    // Toggle to frozen release v4 layer and verify 47,875 node count, then restore enriched
    await v4Switch.click();
    await expect(v4Switch).toHaveAttribute("aria-checked", "true");
    await expect(page.getByTestId("full-projection-counts")).toContainText("47,875", {
      timeout: 15_000,
    });
    await page.getByTestId("graph-version-enriched").click();
    await expect(v4Switch).toHaveAttribute("aria-checked", "false");
    await expect(page.getByTestId("full-projection-counts")).toContainText("50,144", {
      timeout: 15_000,
    });

    // Open rich RightInspector and navigate via Open full page
    await page.locator('[data-testid^="quick-node-"]').first().click();
    await expect(page.getByTestId("right-inspector")).toBeVisible();
    await expect(page.getByTestId("inspector-open-full-page")).toBeVisible();
    await page.getByTestId("inspector-open-full-page").click();
    await expect(page).toHaveURL(/\/(topics|organizations|node)\/.+/);
  });

  test("Trends (/trends): thermal strip, leaderboards, charts and Methods dialog", async ({
    page,
  }) => {
    await open(page, "/trends", '[data-testid="strip-row"]');
    await expect(page).toHaveTitle(/Trends/);
    await expectChart(page, "Pulse thermal strip");
    await expectChart(page, "Trend share lines");
    await expectChart(page, "Trends heat map");
    await expect(page.getByTestId("leader-card").first()).toBeVisible();
    for (const board of ["board-rising", "board-emerging", "board-declining"]) {
      await expect(page.getByTestId(board)).toBeVisible();
    }
    await page.getByTestId("trends-kind-task").click();
    await expect(page.getByTestId("trends-kind-task")).toHaveAttribute("aria-pressed", "true");
    await expectVisibleFocus(page);
    await page.getByTestId("trends-how").click();
    await expect(page.getByRole("dialog")).toContainText("AI-assessed");
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("trends-how")).toBeFocused();
  });

  test("Topics (/topics): sortable table, Show on canvas, subject profile & unknown ID recovery", async ({
    page,
  }) => {
    await open(page, "/topics", '[data-testid="topics-table"]');
    await expect(page).toHaveTitle(/Topics/);
    await page.getByTestId("topics-search").fill("diffusion");
    await expect(page.getByTestId("subject-row").first()).toContainText(/diffusion/i);
    await page.getByTestId("subject-row").first().click();
    await expect(page).toHaveURL(/\/topics\/.+/);
    await expect(page.getByTestId("topic-headline")).toBeVisible();
    await expect(page.getByTestId("show-in-graph-btn")).toBeVisible();

    await open(page, "/topics/method:Q3621696", '[data-testid="topic-headline"]');
    await expectChart(page, "Leading groups specialisation");
    await expect(page.getByTestId("topic-brief")).toContainText(
      /Large language models appear in \d+ papers/,
    );
    await expect(page.getByTestId("page-subjects")).toContainText("not by a language model");

    // Show on canvas returns to canvas with focused center
    await page.getByTestId("show-in-graph-btn").click();
    await expect(page).toHaveURL("/explore");
    await expect(page.getByTestId("sigma-canvas-container")).toBeVisible();

    // Unknown topic id offers structured recovery instead of dead end
    await open(page, "/topics/does-not-exist", '[data-testid="error-recovery"]');
    await expect(page.getByTestId("error-recovery")).toContainText("Browse all topics");
    // Asking again cannot find a missing page.
    await expect(page.getByTestId("error-recovery").getByRole("button", { name: "Try again" })).toHaveCount(0);
    await expect(page.getByTestId("error-recovery").getByRole("link", { name: "Open Explore" })).toBeVisible();
    await page.getByTestId("error-recovery").getByRole("link", { name: "Browse all topics" }).click();
    await expect(page).toHaveURL("/topics");
  });

  test("Organizations (/organizations) & Communities (/communities): detail, matrix & Show on canvas", async ({
    page,
  }) => {
    await open(page, "/organizations", '[data-testid="org-row"]');
    await expect(page).toHaveTitle(/Organizations/);
    await page.getByTestId("groups-search").fill("Chinese Academy of Sciences");
    await page.getByTestId("org-row").first().click();
    await expect(page).toHaveURL(/\/organizations\/organization/);
    await expect(page.getByTestId("group-profile")).toContainText("Chinese Academy of Sciences");
    await expect(page.getByTestId("show-in-graph-btn")).toBeVisible();
    await expectChart(page, "Organization specialisations");
    await expectChart(page, "Organization partners");
    await page.getByTestId("groups-matrix-tab").click();
    await expectChart(page, "Organization by topic matrix");

    await open(page, "/communities", '[data-testid^="supernode-"]');
    await expect(page).toHaveTitle(/Communities/);
    await expectChart(page, "Cluster map");
    await page.locator('[data-testid^="supernode-"]').first().focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/communities\/.+/);
    await expect(page.getByTestId("community-panel")).toBeVisible();
    await page.getByTestId("expand-community-members").click();
    await expect(page.getByTestId("community-members-panel")).toBeVisible();
  });

  test("Network, Node profile, About & Legacy route redirects", async ({ page }) => {
    await open(page, "/network", '[data-testid="network-verdict"]');
    await expect(page).toHaveTitle(/Network/);
    await expect(page.getByTestId("network-verdict")).not.toBeEmpty();
    await expect(page.getByTestId("page-network-science")).toContainText(/Clustering|PageRank/);
    for (const label of [
      "Path length distribution",
      "Degree distribution",
      "Centrality ranking",
    ]) {
      await expectChart(page, label);
    }
    await page.getByTestId("network-N2").click();
    await expect(page.getByTestId("network-N2")).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByTestId("network-view-release")).toBeVisible();

    await open(page, "/node/researcher:openalex:A5008056593", '[data-testid="node-connection"]');
    await expect(page.getByTestId("node-name")).not.toContainText("researcher:");
    await expect(page.getByTestId("show-in-graph-btn")).toBeVisible();
    await expectChart(page, "Papers per year");
    await page.getByTestId("node-all-data").locator("summary").click();
    await expect(page.getByTestId("node-all-data")).toContainText("graph_version");

    await open(page, "/about", '[data-testid="about-versions"]');
    await expect(page).toHaveTitle(/About/);
    const about = page.getByTestId("page-about-data");
    await expect(page.getByTestId("about-ai-statement")).toContainText("AI-assessed");
    await expect(about).toContainText("enriched-cb371912e308");
    await expect(about).toContainText(
      "37ee8c59d8245d452e42575b7afbb13808b5f835d51c9ee838bd5581434633e3",
    );
    await expect(page.getByTestId("about-quality")).toContainText("95.1%");
    await expect(about).toContainText("CC BY-SA 4.0");

    // Legacy paths redirect canonically
    for (const [legacy, expected] of [
      ["/pulse", "/trends"],
      ["/ask/c123", "/?thread=c123"],
      ["/?mode=researchers", "/explore?mode=researchers"],
      ["/groups", "/organizations"],
      ["/map", "/communities"],
    ]) {
      await page.goto(legacy);
      await expect(page).toHaveURL(expected);
    }
  });

  test("Header, titles, the / key and the phone bar", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("page-ask")).toBeVisible({ timeout: 20_000 });
    await expect(page).toHaveTitle(/^Ask · /);
    const tabs = page.getByRole("navigation", { name: "Main" }).first().getByRole("link");
    await expect(tabs).toHaveText(["Ask", "Explore", "Trends", "Topics", "Organizations", "Communities", "Network"]);
    await expect(page.getByTestId("nav-ask")).toHaveAttribute("aria-current", "page");
    await expect(page.getByTestId("open-ask-dock")).toHaveCount(0);
    await page.getByTestId("brand-home").focus();
    await page.keyboard.press("/");
    await expect(page.getByTestId("ask-input")).toBeFocused();

    await page.getByTestId("nav-explore").click();
    await expect(page).toHaveURL("/explore");
    await expect(page.getByTestId("nav-explore")).toHaveAttribute("aria-current", "page");
    await page.getByTestId("brand-home").focus();
    await page.keyboard.press("/");
    await expect(page.getByTestId("ask-dock").getByTestId("ask-input")).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("ask-dock")).toHaveCount(0);
    await expect(page.getByTestId("open-ask-dock")).toBeFocused();

    await page.getByTestId("header-overflow-btn").click();
    await expect(page.getByTestId("header-overflow-menu").getByRole("menuitem")).toHaveText(["About", "v4 release analysis"]);
    await page.keyboard.press("Escape");

    await page.setViewportSize({ width: 390, height: 844 });
    const bar = page.locator("nav.tabbar");
    await expect(bar.locator("a, button")).toHaveText(["Ask", "Explore", "Trends", "Topics", "More"]);
    await bar.getByTestId("tabbar-ask").click();
    await expect(page).toHaveURL("/");
    await bar.getByTestId("tabbar-more").click();
    await expect(page.getByRole("menuitem")).toHaveText(["Organizations", "Communities", "Network", "v4 release analysis", "About"]);
  });

  test("The selected answer opens its chart and keeps name matches under a disclosure", async ({ page }) => {
    await page.addInitScript(() => {
      const time = new Date().toISOString();
      const row = { id: "organization:fixture", name: "Example university", type: "Organization", paper_count: 9 };
      const columns = [{ key: "name", label: "Organization", format: "text" }, { key: "paper_count", label: "Papers", format: "int" }];
      localStorage.setItem("rtn-conversations-v1", JSON.stringify([{
        id: "view-contract", title: "Fixture", createdAt: time, updatedAt: time,
        turns: [{ id: "fixture", question: "Which organization leads?", mode: "auto", askedAt: time,
          result: {
            mode: "multi_hop", answer: "Example university leads.", outcome: "answered",
            answer_steps: [2], plan: [], citations: [], faithfulness: { passed: true, errors: [] },
            steps: [
              { step: 1, tool: "find", status: "ok", rows: [row], columns, title: "Matches" },
              { step: 2, tool: "aggregate", status: "ok", result_kind: "ranking", rows: [row], columns,
                title: "Papers by organization", view: { primary: "chart", graph_layout: "layered",
                  chart: { type: "bars", value: "paper_count", format: "int", label: "Papers" } } },
            ],
          },
        }],
      }]));
    });
    await page.goto("/?thread=view-contract");
    await expect(page.getByTestId("ev-tab-chart")).toHaveAttribute("aria-selected", "true");
    await page.getByTestId("ev-tab-table").click();
    const matches = page.locator("details").filter({ hasText: "Name matches" });
    await expect(matches).not.toHaveAttribute("open", "");
    await matches.getByText("Name matches", { exact: true }).click();
    await expect(matches.getByRole("table")).toBeVisible();
  });

  test("Docked conversation (cached answer): show on canvas, walk in graph, full Ask view", async ({ page }) => {
    await page.goto("/explore");
    await expect(page.getByTestId("sigma-canvas-container")).toBeVisible({ timeout: 15_000 });
    await page.getByTestId("open-ask-dock").click();
    const dock = page.getByTestId("ask-dock");
    await expect(dock).toBeVisible();

    // Run a recorded starter in the dock, then open its walk on the canvas
    await dock.locator("[data-starter]").filter({ hasText: /Tsinghua/i }).first().click();
    await expect(dock.getByTestId("ask-turn").first()).toBeVisible({ timeout: 25_000 });
    await expect(dock.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 30_000 });
    await dock.getByTestId("show-on-canvas").first().click();
    await expect(page).toHaveURL(/\/\?thread=.+/);
    await expect(page.getByTestId("ask-subgraph")).toBeVisible();
    await expect(page.getByTestId("ask-turn")).toHaveCount(1);
    await page.getByTestId("evidence-show-walk-in-graph").click();
    await expect(page).toHaveURL("/explore");
    await expect(page.getByTestId("canvas-scope-banner")).toContainText("Walk:");

    // Full Ask view recorded flow, in a new thread
    await open(page, "/", '[data-testid="ask-new-thread"]');
    await page.getByTestId("ask-new-thread").click();
    await page.getByTestId("demo-btn-demo-01-worked-example").click();
    await expect(page.getByTestId("ask-answer-text")).not.toBeEmpty({ timeout: 30_000 });
    await expect(page.getByTestId("faithfulness-badge")).toHaveAttribute("data-passed", "true", {
      timeout: 30_000,
    });
    await expect(page.getByTestId("ask-subgraph")).toBeVisible();
    await expect(page.getByTestId("evidence-show-walk-in-graph")).toBeVisible();
    await page.getByTestId("ev-tab-papers").click();
    await expect(page.getByTestId("ask-papers")).toContainText("Cited in the answer");
    await page.getByTestId("ask-how").click();
    await expect(page.getByRole("dialog")).toContainText("only when an author listed it on that paper");
    await page.keyboard.press("Escape");
  });

  test("Ask (live): the local model streams steps before the checked answer", { tag: "@live" }, async ({
    page,
    request,
  }) => {
    const up = await request
      .get(`${LLM_URL}/models`, { timeout: 3000 })
      .then((r) => r.ok())
      .catch(() => false);
    test.skip(!up, "local language model is not running");
    test.setTimeout(240_000);
    await open(page, "/", '[data-testid="ask-input"]');
    await page.getByTestId("ask-settings").click();
    await page.getByTestId("ask-use-cache").uncheck();
    await page.keyboard.press("Escape");
    await page
      .getByTestId("ask-input")
      .fill("Which datasets are used most by papers on knowledge graph completion?");
    await page.getByTestId("ask-input").press("Enter");
    await expect(page.getByTestId("ask-trace")).toBeVisible({ timeout: 120_000 });
    await expect(page.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 180_000 });
    await expect(page.getByTestId("ask-answer-text")).not.toBeEmpty();
    await expect(page.getByTestId("faithfulness-badge")).not.toContainText("recorded answer");
  });

  test("Narrow phones (320px and 390px): zero horizontal overflow across all routes", async ({
    page,
  }) => {
    test.setTimeout(90_000);
    await page.goto("/about");
    await expect(page.getByTestId("about-versions")).toBeVisible({ timeout: 20_000 });
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 568 });
      for (const route of ["/", "/explore", "/trends", "/topics", "/organizations", "/communities", "/network", "/about"]) {
        await page.evaluate((to) => {
          window.history.pushState({}, "", to);
          window.dispatchEvent(new PopStateEvent("popstate"));
        }, route);
        await page.waitForTimeout(250);
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        expect(overflow, `overflow at ${width}px on ${route}`).toBeLessThanOrEqual(1);
      }
    }
  });
});
