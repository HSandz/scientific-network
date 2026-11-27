import type { Page } from "@playwright/test";

/**
 * In-app navigation for the unified workspace (WORK-2026-11-27-003).
 * Desktop uses top header links (`nav-explore`, `nav-network`); mobile uses the bottom tab bar
 * (`tabbar-explore`) and More sheet (`tabbar-more` -> `Network`).
 */
async function openFromNav(page: Page, key: "network" | "explore") {
  const nav = page.getByTestId(`nav-${key}`);
  if (await nav.isVisible()) {
    await nav.click();
    return;
  }
  if (key === "explore") {
    await page.getByTestId("tabbar-explore").click();
    return;
  }
  await page.getByTestId("tabbar-more").click();
  await page.getByRole("menuitem", { name: "Network" }).click();
}

export async function openReleaseAnalysis(page: Page) {
  await openFromNav(page, "network");
  await page.getByTestId("network-view-release").click();
}

export async function openExploreGraph(page: Page) {
  await openFromNav(page, "explore");
  await openExploreTab(page, "graph");
}

/** Graph and Table sit in the toolbar, or under … on phones. */
export async function openExploreTab(page: Page, tab: "graph" | "table") {
  const button = page.getByTestId(`tab-${tab}`);
  if (await button.isVisible()) return button.click();
  await page.getByTestId("open-export-menu").click();
  await button.click();
  await page.keyboard.press("Escape");
}

/** The four projections are in the view menu, the first control of the Explore toolbar. */
export async function pickProjection(page: Page, mode: "heterogeneous" | "organizations" | "researchers" | "citations") {
  await page.getByTestId("open-view-menu").click();
  await page.getByTestId(`mode-${mode}`).click();
  await page.keyboard.press("Escape");
}

/** The filter panel slides over the canvas and starts closed. */
export async function openFilters(page: Page) {
  const panel = page.getByTestId("left-sidebar");
  if (!(await panel.isVisible())) await page.getByTestId("toggle-left-sidebar").click();
  await panel.waitFor();
}
