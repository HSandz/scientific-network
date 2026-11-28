// The analysis tabs: one menu per row, asking from a row, and layouts that follow the page's width.
// Runs against the enriched API (7690).
import { expect, test, type Page } from "@playwright/test";

const open = async (page: Page, url: string, ready: string, width = 1920) => {
  await page.setViewportSize({ width, height: width < 600 ? 844 : 1080 });
  await page.goto(url);
  await expect(page.locator(ready).first()).toBeVisible({ timeout: 20_000 });
};

test("a Topics row has one menu, and asking from it fills the question box", async ({ page }) => {
  await open(page, "/topics", '[data-testid="topics-table"]');
  const row = page.locator('[data-testid="topics-table"] tbody tr').first();
  const name = (await row.getByTestId("subject-row").innerText()).trim();
  await expect(row.getByRole("button")).toHaveCount(2); // the name and the menu
  const menu = row.getByRole("button", { name: `Actions for ${name}` });

  // Keyboard only: open, leave with Escape, then ask.
  await menu.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("group", { name: `Actions for ${name}` })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeFocused();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Ask about this" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("ask-chip")).toContainText(name);
  await expect(page.getByTestId("ask-dock").locator("textarea")).toBeFocused();
});

test("a Trends row menu adds the subject to the chart and shows it on the canvas", async ({ page }) => {
  await open(page, "/trends", '[data-testid="board-declining"] li');
  const item = page.locator('[data-testid="board-declining"] li').first();
  const menu = item.getByRole("button", { name: /^Actions for / });
  await expect(item.getByRole("button")).toHaveCount(2);
  await expect(item.locator(".on-chart")).toHaveCount(0);
  await menu.click();
  await page.getByRole("button", { name: "Add to chart" }).click();
  await expect(item.locator(".on-chart")).toHaveCount(1);
  await menu.click();
  await expect(page.getByRole("button", { name: "Remove from chart" })).toBeVisible();
  await page.getByRole("button", { name: "Show on canvas" }).click();
  await expect(page).toHaveURL("/explore");
});

test("the Topics row menu stays in view on a phone", async ({ page }) => {
  await open(page, "/topics", '[data-testid="topics-table"]', 390);
  const menu = page.locator('[data-testid="topics-table"] tbody .row-actions-btn').first();
  const box = (await menu.boundingBox())!;
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  await menu.click();
  await expect(page.getByRole("button", { name: "Show on canvas" })).toBeInViewport();
});

for (const width of [1920, 1440, 390])
  test(`share heat table keeps its row menus clear of the cells at ${width}px`, async ({ page }) => {
    await open(page, "/trends", ".heat-row", width);
    const bad = await page.evaluate(() => {
      const card = document.querySelector(".heat-table")!.closest(".ui-card")!.getBoundingClientRect();
      return [...document.querySelectorAll(".heat-line")].filter((line) => {
        const menu = line.querySelector(".row-actions")!.getBoundingClientRect();
        const cells = [...line.querySelectorAll(".heat-row *")].map((e) => e.getBoundingClientRect()).filter((r) => r.width);
        return menu.right > card.right + 1 || cells.some((r) => r.right > menu.left + 1);
      }).length;
    });
    expect(bad).toBe(0);
  });

test("Communities puts the cluster list, then the chosen cluster, beside the map", async ({ page }) => {
  await open(page, "/communities", '[data-testid^="supernode-"]');
  const beside = async (testId: string) => {
    const map = (await page.locator(".map-main").boundingBox())!;
    const side = (await page.getByTestId(testId).boundingBox())!;
    return side.x >= map.x + map.width;
  };
  expect(await beside("community-list")).toBe(true);
  await page.getByTestId("community-list").getByRole("button").first().click();
  await expect(page.getByTestId("community-panel").locator("h2")).toBeVisible();
  expect(await beside("community-panel")).toBe(true);
  await page.getByRole("button", { name: "Close cluster details" }).click();
  await expect(page.getByTestId("community-list")).toBeVisible();

  // Too narrow for two columns: the list goes under the map.
  await page.setViewportSize({ width: 800, height: 900 });
  await expect.poll(() => beside("community-list")).toBe(false);
});

test("the Organizations matrix shows every topic column without scrolling sideways at 1920px", async ({ page }) => {
  await open(page, "/organizations", ".groups-matrix-pane table.matrix");
  const overflow = await page.locator(".groups-matrix-pane .matrix-scroll").evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("analysis headings name things rather than ask questions", async ({ page }) => {
  for (const [url, ready] of [
    ["/trends", ".heat-row"],
    ["/topics", '[data-testid="topics-table"]'],
    ["/organizations", '[data-testid="group-profile"]'],
    ["/communities", '[data-testid="community-list"]'],
    ["/network", '[data-testid="network-verdict"]'],
    ["/network/release", ".analytics-section"],
  ]) {
    await open(page, url, ready);
    const questions = (await page.locator("main :is(h1, h2, h3)").allInnerTexts()).filter((t) =>
      /^(who|what|how|why|where|explore the)\b/i.test(t.trim()),
    );
    expect(questions, url).toEqual([]);
  }
});

for (const failure of ["server", "network"] as const)
  test(`a ${failure} error on a page still offers Try again`, async ({ page }) => {
    await page.route(/\/api\/subjects\/topic/, (route) => (failure === "server" ? route.fulfill({ status: 500, json: { detail: "x" } }) : route.abort()));
    await page.goto("/topics/topic%3Arepresentation-learning");
    await expect(page.getByTestId("error-recovery").getByRole("button", { name: "Try again" })).toBeVisible({ timeout: 30_000 });
  });

test("the Ask rail and the open dock are on the right of every page that has them", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  for (const path of ["/explore", "/trends", "/network"]) {
    await page.goto(path);
    const toggle = page.getByTestId("open-ask-dock");
    const dock = page.getByTestId("ask-dock");
    await expect(toggle.or(dock)).toBeVisible({ timeout: 20_000 });
    if (await dock.isVisible()) {
      expect((await dock.boundingBox())!.x + (await dock.boundingBox())!.width).toBeCloseTo(1440, -1);
      await page.getByTestId("collapse-ask-dock").click();
    }
    const rail = (await page.locator(".ask-rail").boundingBox())!;
    expect(rail.x + rail.width).toBeCloseTo(1440, -1);
    await toggle.click();
    const open = (await dock.boundingBox())!;
    expect(open.x + open.width).toBeCloseTo(1440, -1);
    // The empty pane is read from the top, and the two thread controls are named alike.
    const title = (await dock.getByRole("heading", { name: "Ask the research graph" }).boundingBox())!;
    expect(title.y - open.y).toBeLessThan(90);
    await expect(dock.getByTestId("ask-new-thread")).toHaveText("New conversation");
    await expect(dock.getByTestId("ask-threads")).toHaveText("Conversations");
    await expect(dock).not.toContainText(/thread/i);
    await page.getByTestId("collapse-ask-dock").click();
  }
});
