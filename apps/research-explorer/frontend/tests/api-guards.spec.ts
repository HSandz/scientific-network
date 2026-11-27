/** A stale or failing API must be visible, and must never print server internals. */
import { expect, test, type Page } from "@playwright/test";

const VALIDATION_TEXT =
  "2 validation errors for ConnectedEntityGroup relation Input should be 'AUTHORED' or 'CONTRIBUTES_TO_TOPIC'";
const NOTICE = "The API server is running older code. Restart it to see current data.";

async function rewriteJson(page: Page, pattern: string, edit: (body: Record<string, any>) => void) {
  await page.route(pattern, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    edit(body);
    await route.fulfill({ response, json: body });
  });
}

test.beforeEach(async ({ request }) => {
  const health = await (await request.get("/api/health")).json();
  expect(health.database_verified).toBe(true);
});

test("no stale-API notice when the API runs this checkout", async ({ page }) => {
  const health = page.waitForResponse((r) => r.url().includes("/api/health"));
  await page.goto("/explore");
  await health;
  await expect(page.getByTestId("page-explore")).toBeVisible();
  await expect(page.getByTestId("stale-api-notice")).toHaveCount(0);
});

for (const [name, build] of [["differs", "000000000000"], ["is missing", undefined]] as const) {
  test(`stale-API notice appears when api_build ${name}, and can be dismissed`, async ({ page }) => {
    await rewriteJson(page, "**/api/health", (body) => {
      if (build) body.api_build = build;
      else delete body.api_build;
    });
    await page.goto("/explore");
    await expect(page.getByTestId("stale-api-notice")).toContainText(NOTICE);
    await page.getByTestId("stale-api-notice").getByRole("button", { name: "Dismiss" }).click();
    await expect(page.getByTestId("stale-api-notice")).toHaveCount(0);
  });
}

test("a summary without supports_enriched does not switch the canvas to v4", async ({ page, request }) => {
  const health = await (await request.get("/api/health")).json();
  test.skip(health.graph_mode !== "enriched", "needs the enriched database");
  await rewriteJson(page, "**/api/graph/summary*", (body) => {
    delete body.supports_enriched;
  });
  const views: string[] = [];
  page.on("request", (r) => {
    // The default view loads from the overview, every other view from /views.
    if (r.url().includes("/api/views/") || r.url().includes("/api/graph/overview")) views.push(r.url());
  });
  await page.goto("/explore");
  await expect(page.getByTestId("graph-version-conflict")).toContainText("The graph version was not switched.");
  await expect.poll(() => views.length).toBeGreaterThan(0);
  expect(views.filter((url) => url.includes("graph=v4"))).toEqual([]);
  await expect(page.getByTestId("v4-switch")).toHaveAttribute("aria-checked", "false");
});

test("the inspector never renders validation text", async ({ page }) => {
  let fail = true;
  await page.route(/\/api\/nodes\/[^/?]+(\?.*)?$/, (route) =>
    fail ? route.fulfill({ status: 400, json: { detail: VALIDATION_TEXT } }) : route.continue(),
  );
  await page.goto("/explore");
  await page.waitForFunction(() => (window as any).__explorerStore);
  await page.evaluate(() =>
    (window as any).__explorerStore.getState().selectNode("venue:aaai", "AAAI"),
  );
  const inspector = page.getByTestId("right-inspector");
  await expect(page.getByTestId("inspector-error")).toContainText("Try again");
  await expect(inspector).not.toContainText("validation error");
  await expect(inspector).not.toContainText("ConnectedEntityGroup");
  fail = false;
  await page.getByTestId("inspector-error").getByRole("button", { name: "Try again" }).click();
  await expect(page.getByTestId("inspector-error")).toHaveCount(0);
});
