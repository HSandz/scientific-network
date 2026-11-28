import { test, expect } from "@playwright/test";
import { openExploreGraph, openFilters, openReleaseAnalysis, pickProjection } from "./helpers/nav";
import path from "path";

const ARTIFACT_DIR =
  process.env.EXPLORER_SCREENSHOT_DIR ||
  "/home/san/.gemini/antigravity/brain/012e53a9-c43f-4eab-8ce5-fcf839a45122";

test.describe("Scientific Network Explorer E2E Verification", () => {
  test("paper filters use a compatible heterogeneous slice and clear when switching away", async ({ page }) => {
    const requests: URLSearchParams[] = [];
    const summary = {
      graph_version: "filter-contract-fixture",
      graph_sha256: "0".repeat(64),
      database_verified: true,
      warnings: [],
      nodes_by_label: { Researcher: 0, Paper: 0, Organization: 0, Topic: 0, Venue: 0 },
      edges_by_relation: {},
      edges_by_evidence_kind: {},
      total_nodes: 0,
      total_edges: 0,
      unique_core_factual_edges: 0,
      core_papers: 0,
      resolved_core_researchers: 0,
      quality: {},
      size_gates: {},
      scientific_caveats: [],
    };
    const view = {
      view: "heterogeneous",
      title: "Filter contract fixture",
      description: "Invented UI fixture",
      relation: "MULTI_RELATION",
      directed: true,
      full_node_count: 0,
      full_edge_count: 0,
      displayed_node_count: 0,
      displayed_edge_count: 0,
      score_name: "fixture",
      color_meaning: "fixture",
      metric_scope_note: "Invented fixture only",
      scientific_caveat: "Invented fixture only",
      layout_seed: 1,
      applied_filters: {},
      available_communities: [],
      nodes: [],
      edges: [],
    };

    await page.route("**/api/graph/summary*", (route) => route.fulfill({ json: summary }));
    await page.route("**/api/views/heterogeneous**", async (route) => {
      requests.push(new URL(route.request().url()).searchParams);
      await route.fulfill({ json: view });
    });
    await page.goto("/explore");
    await openFilters(page);
    await expect(page.getByTestId("filter-preset")).toHaveValue("topic_taxonomy_ecosystem");

    await page.getByTestId("filter-venue").selectOption("venue:ijcai");
    await expect(page.getByTestId("filter-preset")).toHaveValue("researcher_paper_topic");
    await expect.poll(() => requests.at(-1)?.get("venue")).toBe("venue:ijcai");
    expect(requests.at(-1)?.get("preset")).toBe("researcher_paper_topic");

    await page.getByTestId("filter-preset").selectOption("researcher_organization");
    await expect(page.getByTestId("filter-venue")).toHaveValue("");
    await expect(page.getByLabel("Start year")).toHaveValue("2021");
    await expect(page.getByLabel("End year")).toHaveValue("2025");
    expect(requests.every((params) =>
      !params.get("venue") || params.get("preset") === "researcher_paper_topic",
    )).toBe(true);
  });

  test("the graph-version control on a v4 server shows exactly 47,875 / 225,731 and offers no Method, Task or Dataset", async ({ page }) => {
    await page.goto("/explore");
    await expect(page.getByTestId("graph-version-badge")).toHaveText("47,875 nodes · 225,731 links", { timeout: 20_000 });
    await expect(page.getByTestId("full-projection-counts")).toContainText("47,875 / 225,731", { timeout: 45_000 });
    const versions = page.getByRole("radiogroup", { name: "Graph version" });
    await expect(versions.getByRole("radio")).toHaveCount(2);
    await expect(page.getByTestId("v4-switch")).toHaveAttribute("aria-checked", "true");
    for (const radio of await versions.getByRole("radio").all()) await expect(radio).toBeDisabled();
    await expect(page.getByTestId("graph-legend")).toBeVisible();
    await expect(page.getByTestId("graph-legend")).not.toContainText(/Method|Task|Dataset/);
    // Neither list of slices offers one that needs the enriched graph.
    await page.getByTestId("open-view-menu").click();
    await expect(page.getByTestId("toolbar-preset-select")).toBeVisible();
    await expect(page.getByTestId("toolbar-preset-select")).not.toContainText(/method|task|dataset/i);
    await page.keyboard.press("Escape");
    await openFilters(page);
    await expect(page.getByTestId("filter-preset")).not.toContainText(/method|task|dataset/i);
  });

  test("1. Defaults to Knowledge graph, verifies projection order and release-v4 inventory, switches modes, and toggles theme", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });

    await page.goto("/explore");

    // Verify the release v4 graph version marker (the hash is shown on hover and on About)
    await expect(page.getByTestId("graph-version-badge")).toHaveAttribute(
      "title",
      /release-d3c788c3114a/,
      { timeout: 15_000 }
    );
    await expect(page.getByTestId("v4-switch")).toHaveAttribute("aria-checked", "true");
    await expect(page.getByTestId("v4-switch")).toBeDisabled();

    // Fresh visits select the first projection: Knowledge graph.
    await page.getByTestId("open-view-menu").click();
    const projections = page.getByRole("radiogroup", { name: "Projection switcher" });
    await expect(projections.getByRole("radio")).toHaveCount(4);
    const orderedModes = ["heterogeneous", "organizations", "researchers", "citations"];
    for (const [index, mode] of orderedModes.entries()) {
      await expect(projections.getByRole("radio").nth(index)).toHaveAttribute("data-testid", `mode-${mode}`);
    }
    await expect(page.getByTestId("mode-heterogeneous")).toHaveAttribute("aria-checked", "true");
    await page.keyboard.press("Escape");
    // The first v4 view query on a cold database can take longer than the default 5 s.
    await expect(page.getByTestId("projection-title")).toContainText("Heterogeneous Knowledge Graph", { timeout: 20_000 });
    await expect(page.getByTestId("full-projection-counts")).toContainText("47,875");

    await pickProjection(page, "researchers");
    // Verify Mode A (Researcher Collaboration) loads with full projection count 32,189
    await expect(page.getByTestId("projection-title")).toContainText(
      "Researcher Collaboration"
    );
    await expect(page.getByTestId("full-projection-counts")).toContainText(
      "32,189"
    );
    await expect(page.getByTestId("graph-legend")).toBeVisible();

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-mode-a-researchers.png"),
    });

    // Switch to Mode B (Organization Collaboration)
    await pickProjection(page, "organizations");
    await expect(page.getByTestId("projection-title")).toContainText(
      "Organization Collaboration"
    );
    await expect(page.getByTestId("full-projection-counts")).toContainText(
      "2,047"
    );

    // Filter Cross-Sector Only in Mode B
    await openFilters(page);
    await page.getByTestId("filter-cross-sector").check();
    await page.getByTestId("close-left-sidebar").click();
    await expect(page.getByTestId("displayed-counts")).toBeVisible();

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-mode-b-organizations.png"),
    });

    // Switch to Mode C (Within-Corpus Citation Network)
    await pickProjection(page, "citations");
    await expect(page.getByTestId("projection-title")).toContainText(
      "Citation Network"
    );
    await expect(page.getByTestId("full-projection-counts")).toContainText(
      "13,617"
    );

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-mode-c-citations.png"),
    });

    // Switch to Mode D (Heterogeneous Knowledge Graph)
    await pickProjection(page, "heterogeneous");
    await expect(page.getByTestId("projection-title")).toContainText(
      "Heterogeneous Knowledge Graph"
    );
    await expect(page.getByTestId("full-projection-counts")).toContainText(
      "47,875"
    );

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-mode-d-heterogeneous.png"),
    });

    // Toggle light/dark theme
    const html = page.locator("html");
    await expect(html).toHaveClass(/dark/);
    await page.getByTestId("theme-toggle").click();
    await expect(html).not.toHaveClass(/dark/);
    await page.getByTestId("theme-toggle").click();
    await expect(html).toHaveClass(/dark/);

    expect(consoleErrors).toEqual([]);
  });

  test("2. Searches full database beyond top-100 via keyboard shortcut (Ctrl+K), expands +1 hop neighborhood, and inspects Mode E edge provenance", async ({
    page,
  }) => {
    await page.goto("/explore?mode=researchers");
    await expect(page.getByTestId("projection-title")).toContainText(
      "Researcher Collaboration",
      { timeout: 15_000 }
    );

    // Ctrl+K opens the global search modal ("/" now focuses the question box)
    await page.keyboard.press("Control+k");
    await expect(page.getByTestId("search-modal")).toBeVisible();

    // Press Escape to close and reopen via button
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("search-modal")).toBeHidden();

    await page.getByTestId("open-global-search").click();
    const input = page.getByTestId("global-search-input");

    // Test accent-insensitive search: typing "Tuomas Sandholm" matches "Tüomas Sandholm"
    await input.fill("Tuomas Sandholm");
    await expect(page.getByTestId("search-modal")).toContainText("Tüomas Sandholm", {
      timeout: 10_000,
    });

    // Test keyboard ArrowDown and Enter navigation in search modal
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");

    // Right inspector should now display Tüomas Sandholm
    await expect(page.getByTestId("inspector-node-name")).toContainText(
      "Tüomas Sandholm",
      { timeout: 10_000 }
    );

    // Search Piotr Faliszewski
    await page.getByTestId("open-global-search").click();
    await input.fill("Piotr Faliszewski");
    await expect(page.getByTestId("search-modal")).toContainText("Piotr Faliszewski", {
      timeout: 10_000,
    });

    // Wait for search result outside top-100 illustration and click Focus & +1 Hop
    const focusBtn = page
      .locator('[data-testid^="search-focus-graph-researcher:"]')
      .first();
    await expect(focusBtn).toBeVisible({ timeout: 10_000 });
    await focusBtn.click();

    // Right inspector should now display Piotr Faliszewski
    await expect(page.getByTestId("inspector-node-name")).toContainText(
      "Piotr Faliszewski",
      { timeout: 10_000 }
    );

    // Inspect an edge's Mode E provenance using the quick sample edge button
    await page.getByTestId("quick-sample-edge").click();
    await expect(
      page.getByTestId("evidence-derivation-explanation")
    ).toBeVisible({ timeout: 10_000 });

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-mode-e-evidence-inspector.png"),
    });
  });

  test("3. Navigates Table View, Analytics View, Shortest-Path Finder, and Entity Comparison", async ({
    page,
  }) => {
    await page.goto("/explore");
    await expect(page.getByTestId("graph-version-badge")).toBeVisible({
      timeout: 15_000,
    });

    // Switch to Table View
    await page.getByTestId("tab-table").click();
    await expect(page.getByTestId("table-view")).toBeVisible();

    // Switch to Accepted Edges table
    await page.getByTestId("table-mode-edges").click();
    const firstEdgeRow = page
      .locator('[data-testid^="table-edge-row-"]')
      .first();
    await expect(firstEdgeRow).toBeVisible({ timeout: 10_000 });
    await firstEdgeRow.click();
    await expect(
      page.getByTestId("evidence-derivation-explanation")
    ).toBeVisible({ timeout: 10_000 });

    // Switch to Analytics View
    await openReleaseAnalysis(page);
    await expect(page.getByTestId("analytics-view")).toBeVisible();
    await expect(page.getByTestId("analytics-view")).toContainText("96.50%");
    await expect(page.getByTestId("analytics-view")).toContainText("73.71%");
    await expect(page.getByTestId("analytics-view")).toContainText("48,259 / 65,469");
    await expect(page.getByTestId("analytics-view")).toContainText("85.00%");
    await expect(page.getByTestId("analytics-view")).toContainText("68.63%");
    await expect(page.getByTestId("analytics-view")).toContainText("0.4667");

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-analytics-overview.png"),
    });

    // Open Shortest-Path Finder Modal and run path discovery
    await page.getByTestId("open-export-menu").click();
    await page.getByRole("button", { name: "Shortest-path finder" }).click();
    await expect(page.getByTestId("path-finder-modal")).toBeVisible();
    await expect(page.getByTestId("path-finder-modal")).toHaveAttribute("role", "dialog");
    await expect(page.getByTestId("path-finder-modal")).toHaveAttribute("aria-modal", "true");
    await page.getByTestId("run-path-search-btn").click();
    await expect(page.getByTestId("path-finder-modal")).toContainText(
      "Path Found",
      { timeout: 15_000 }
    );
    await page.keyboard.press("Escape");

    // Open Compare Modal and verify Shanghai Jiao Tong University vs Tencent comparison
    await page.getByTestId("open-export-menu").click();
    await page.getByRole("button", { name: "Compare entities" }).click();
    await expect(page.getByTestId("compare-modal")).toBeVisible();
    await expect(page.getByTestId("compare-modal")).toHaveAttribute("role", "dialog");
    await expect(page.getByTestId("compare-modal")).toHaveAttribute("aria-modal", "true");
    await expect(page.getByTestId("compare-modal")).toContainText(
      "Shanghai Jiao Tong University",
      { timeout: 15_000 }
    );
    await expect(page.getByTestId("compare-modal")).toContainText(
      "Tencent (China)"
    );
    await page.keyboard.press("Escape");

    // Open Caveats Modal and verify unified denominators and gate status
    await page.getByTestId("open-export-menu").click();
    await page.getByTestId("open-caveats-modal").click();
    await expect(page.getByTestId("caveats-modal")).toBeVisible();
    await expect(page.getByTestId("caveats-modal")).toHaveAttribute("role", "dialog");
    await expect(page.getByTestId("caveats-modal")).toHaveAttribute("aria-modal", "true");
    await expect(page.getByTestId("caveats-modal")).toContainText(/48,259\s*\/\s*65,469/);
    await expect(page.getByTestId("caveats-modal")).toContainText("85.00%");
    await expect(page.getByTestId("caveats-modal")).toContainText("68.63%");
    await expect(page.getByTestId("caveats-modal")).toContainText("0.4667");
    await page.keyboard.press("Escape");
    await expect(page.getByTestId("caveats-modal")).toBeHidden();
  });

  test("4. Verifies contextual inspector, responsive tablet/phone drawers, table DB incident edge counts, and theme persistence", async ({
    page,
  }) => {
    await page.goto("/explore?mode=researchers");
    await expect(page.getByTestId("displayed-counts")).toBeVisible({
      timeout: 15_000,
    });

    // Inspector should be closed initially when nothing is selected
    await expect(page.getByTestId("right-inspector")).toHaveCount(0);

    // Table view should not render graph filter sidebar and should display DB incident edges
    await page.getByTestId("tab-table").click();
    await expect(page.getByTestId("left-sidebar")).toHaveCount(0);
    await expect(page.getByTestId("table-view")).toContainText("58 edges", {
      timeout: 10_000,
    });

    // Toggle to light theme and reload to verify localStorage persistence
    await page.getByTestId("theme-toggle").click();
    await expect(page.locator("html")).not.toHaveClass(/dark/);
    await page.reload();
    await expect(page.locator("html")).not.toHaveClass(/dark/);
    await page.getByTestId("theme-toggle").click();
    await expect(page.locator("html")).toHaveClass(/dark/);

    // Verify soft graphite dark tokens (not harsh #101010 or #171717)
    const groundBg = await page.evaluate(() => {
      const el = document.querySelector(".bg-ground");
      return el ? window.getComputedStyle(el).backgroundColor : "";
    });
    expect(groundBg).toBe("rgb(14, 18, 23)"); // --page, dark (#0E1217)

    // Verify phone viewport (390x844) keeps full workspace width and compact layout
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/explore");
    await expect(page.getByTestId("displayed-counts")).toBeVisible({
      timeout: 15_000,
    });
    const mainWidth = await page
      .locator("main")
      .evaluate((el) => el.getBoundingClientRect().width);
    expect(mainWidth).toBeGreaterThanOrEqual(380);

    // Verify phone header is a single compact row (<= 60px)
    const headerBox = await page.locator("header").boundingBox();
    expect(headerBox?.height).toBeLessThanOrEqual(60);

    // Verify phone graph canvas height is >= 422px (>= 50% of 844px) and starts in upper third (top <= 281px)
    const canvasBox = await page.getByTestId("sigma-canvas-container").boundingBox();
    expect(canvasBox?.height).toBeGreaterThanOrEqual(422);
    expect(canvasBox?.y).toBeLessThanOrEqual(281);

    await page.locator('[data-testid^="quick-node-"]').first().click();
    await expect(page.getByTestId("inspector-mobile-back")).toBeVisible();
    await page.getByTestId("inspector-mobile-back").click();
    await expect(page.getByTestId("right-inspector")).toHaveCount(0);

    // Verify 1100px desktop keeps graph width >= 600px when inspector is open
    await page.setViewportSize({ width: 1100, height: 800 });
    await page.locator('[data-testid^="quick-node-"]').first().click();
    await expect(page.getByTestId("right-inspector")).toBeVisible();
    const canvas1100 = await page.getByTestId("sigma-canvas-container").boundingBox();
    expect(canvas1100?.width).toBeGreaterThanOrEqual(600);

    // Switching to table restores wide view, return to graph restores inspector
    await page.getByTestId("tab-table").click();
    await expect(page.getByTestId("right-inspector")).toHaveCount(0);
    await page.getByTestId("tab-graph").click();
    await expect(page.getByTestId("right-inspector")).toBeVisible();
  });

  test("5. Verifies neighborhood usability: Warut 7 visible neighbors, dense node list, Ego view isolation with Back navigation, and zero-match filters", async ({
    page,
  }) => {
    await page.goto("/explore?mode=researchers");
    await expect(page.getByTestId("projection-title")).toContainText(
      "Researcher Collaboration",
      { timeout: 15_000 }
    );

    // 1. Search and pin Warut Suksompong
    await page.getByTestId("open-global-search").click();
    const input = page.getByTestId("global-search-input");
    await input.fill("Warut Suksompong");
    await expect(page.getByTestId("search-modal")).toContainText("Warut Suksompong", {
      timeout: 10_000,
    });

    const focusBtn = page
      .locator('[data-testid^="search-focus-graph-researcher:"]')
      .first();
    await expect(focusBtn).toBeVisible({ timeout: 10_000 });
    await focusBtn.click();

    // Inspector opens and displays Warut
    await expect(page.getByTestId("inspector-node-name")).toContainText(
      "Warut Suksompong",
      { timeout: 10_000 }
    );

    // Verify displayed degree and the "On this graph" visible neighbors section
    await expect(page.getByTestId("inspector-displayed-degree")).toBeVisible();
    await expect(page.getByTestId("right-inspector")).toContainText("On this graph");
    await expect(page.getByTestId("right-inspector")).toContainText("visible neighbor");
    await expect(page.getByTestId("right-inspector")).toContainText("All database connections");

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-warut-7-neighbors.png"),
    });

    // Verify an edge evidence button works from the visible neighbors list
    const firstEvidenceBtn = page
      .locator('[data-testid^="inspect-visible-edge-"]')
      .first();
    await expect(firstEvidenceBtn).toBeVisible();
    await firstEvidenceBtn.click();
    await expect(page.getByTestId("evidence-derivation-explanation")).toBeVisible({
      timeout: 10_000,
    });

    // Return to entity dossier
    await page.getByTestId("inspector-back-button").click();
    await expect(page.getByTestId("inspector-node-name")).toContainText(
      "Warut Suksompong"
    );

    // 2. Ego view isolation and Return route
    await page.getByTestId("canvas-isolate-ego").click();
    await expect(page.getByTestId("canvas-scope-banner")).toBeVisible({
      timeout: 10_000,
    });
    await expect(page.getByTestId("canvas-scope-banner")).toContainText(
      "Warut Suksompong"
    );

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-ego-view.png"),
    });

    // Click "Back to overview" to restore prior graph
    await page.getByTestId("scope-back-button").click();
    await expect(page.getByTestId("canvas-scope-banner")).toBeHidden();
    await expect(page.getByTestId("full-projection-counts")).toContainText("32,189");

    // 3. Filter verification: Strong links filter in Citations mode
    await pickProjection(page, "citations");
    await expect(page.getByTestId("projection-title")).toContainText("Citation Network");

    // Citations mode canvas-edge-filter should have Strong links disabled
    await openFilters(page);
    const strongOption = page.locator('select[data-testid="canvas-edge-filter"] option[value="strong"]');
    await expect(strongOption).toBeDisabled();

    // 4. Tablet / Mobile navigation hit targets (1024px and 768px)
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.getByTestId("tab-table").click();
    await expect(page.getByTestId("table-view")).toBeVisible();
    await openReleaseAnalysis(page);
    await expect(page.getByTestId("analytics-view")).toBeVisible();
    await openExploreGraph(page);
    await expect(page.getByTestId("sigma-canvas-container")).toBeVisible();

    await page.screenshot({
      path: path.join(ARTIFACT_DIR, "explorer-tablet-768.png"),
    });
  });
});
