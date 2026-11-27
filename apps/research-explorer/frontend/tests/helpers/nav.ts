import type { Page } from "@playwright/test";

/**
 * In-app navigation for the unified graph-first workspace (WORK-2026-11-27-001).
 * Desktop uses top header links (`nav-graph`, `nav-network`); mobile uses the bottom tab bar
 * (`tabbar-graph`) and More sheet (`tabbar-more` -> `Network`).
 */
async function openFromNav(page: Page, key: "network" | "graph") {
  const nav = page.getByTestId(`nav-${key}`);
  if (await nav.isVisible()) {
    await nav.click();
    return;
  }
  if (key === "graph") {
    await page.getByTestId("tabbar-graph").click();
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
  await openFromNav(page, "graph");
  await page.getByTestId("tab-graph").click();
}
