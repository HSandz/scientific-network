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
  await page.getByTestId("tab-graph").click();
}
