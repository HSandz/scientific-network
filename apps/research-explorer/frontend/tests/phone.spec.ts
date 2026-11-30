/**
 * Phones: the conversation fills the screen, a preview strip follows the walk and opens it as a
 * sheet. Same servers as navigator.spec.ts (Bolt 7690). The recorded demo needs no language model.
 */
import { expect, test, type Page, type Route } from "@playwright/test";

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

const sse = (events: Array<[string, unknown]>) => events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");
const reply = (events: Array<[string, unknown]>) => (route: Route) => route.fulfill({ status: 200, contentType: "text/event-stream", body: sse(events) });

const strip = (page: Page) => page.getByTestId("graph-strip");
const sheet = (page: Page) => page.getByTestId("canvas-sheet");

async function home(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("ask-input")).toBeVisible({ timeout: 20_000 });
}
async function runDemo(page: Page) {
  await home(page);
  await page.getByTestId("demo-btn-demo-01-worked-example").click();
}
async function finishedDemo(page: Page) {
  await runDemo(page);
  await expect(page.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 40_000 });
}

/** The page itself stays still; the question box rests on the tab bar and shows its whole text. */
async function expectFullScreenConversation(page: Page, label: string) {
  const m = await page.evaluate(() => {
    const main = document.getElementById("main-content")!;
    const box = document.querySelector<HTMLTextAreaElement>('[data-testid="ask-input"]')!;
    const composer = box.closest("form")!.getBoundingClientRect();
    return {
      sideways: document.documentElement.scrollWidth - window.innerWidth,
      pageScroll: main.scrollHeight - main.clientHeight,
      inputCut: box.scrollHeight - box.clientHeight,
      gap: document.querySelector("nav.tabbar")!.getBoundingClientRect().top - composer.bottom,
    };
  });
  expect(m.sideways, `${label}: sideways overflow`).toBeLessThanOrEqual(0);
  expect(m.pageScroll, `${label}: the page scrolls`).toBeLessThanOrEqual(1);
  expect(m.inputCut, `${label}: placeholder cut off`).toBeLessThanOrEqual(1);
  return m;
}

/** Nothing sticks out past the screen or loses part of its words. */
async function expectNothingClipped(page: Page, label: string) {
  const bad = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>(".graph-strip, .graph-strip small, .canvas-sheet-head .btn, .ev-actions .btn, .tab, .convo-head .btn, .composer-row > *")]
      .filter((el) => el.offsetParent && (el.scrollWidth > el.clientWidth + 1 || el.getBoundingClientRect().right > window.innerWidth + 0.5))
      .map((el) => el.textContent?.trim().slice(0, 40)),
  );
  expect(bad, label).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `${label}: sideways overflow`).toBeLessThanOrEqual(0);
}

test("empty phone screen: the conversation alone, with no side canvas and no preview strip", async ({ page }) => {
  await home(page);
  await expect(page.locator(".welcome .composer")).toBeVisible();
  await expect(page.getByTestId("ask-evidence")).toHaveCount(0);
  await expect(page.getByTestId("ask-resizer")).toHaveCount(0);
  await expect(strip(page)).toHaveCount(0);
  await expectFullScreenConversation(page, "empty");
});

/*
 * A recorded answer arrives all at once and is then paced on purpose (450 ms to the plan, 800 ms to
 * a step), so its first step bytes say nothing about speed. Reduced motion turns the pacing off and
 * leaves the time the app itself takes from receiving a step to showing it.
 */
test("without replay pacing, the strip names its nodes within a second of the first step arriving", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  // Time the first step event as the browser receives it, and the strip naming its nodes.
  await page.addInitScript(() => {
    const w = window as unknown as { __step?: number; __shown?: number };
    const original = window.fetch.bind(window);
    window.fetch = async (...args) => {
      const response = await original(...args);
      if (!String(args[0]).includes("/api/ask") || !response.body) return response;
      const [mine, theirs] = response.body.tee();
      void (async () => {
        const reader = mine.pipeThrough(new TextDecoderStream()).getReader();
        let seen = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          seen += value;
          if (!w.__step && /event: ?step\b/.test(seen)) w.__step = performance.now();
        }
      })();
      return new Response(theirs, { status: response.status, headers: response.headers });
    };
    new MutationObserver(() => {
      if (!w.__shown && /\d+ nodes?$/.test(document.querySelector('[data-testid="graph-strip-title"]')?.textContent || "")) w.__shown = performance.now();
    }).observe(document, { childList: true, subtree: true, characterData: true });
  });
  await runDemo(page);
  await expect(page.getByTestId("graph-strip-title")).toHaveText("Graph · 32 nodes", { timeout: 20_000 });
  const lag = await page.evaluate(() => {
    const w = window as unknown as { __step?: number; __shown?: number };
    return w.__step && w.__shown ? w.__shown - w.__step : null;
  });
  console.log(`first step to strip, unpaced: ${lag == null ? lag : Math.round(lag)} ms`);
  expect(lag).not.toBeNull();
  expect(lag!).toBeLessThan(1000);
});

test("the preview strip grows with the walk while the answer runs, then opens the canvas sheet", async ({ page }) => {
  await runDemo(page);
  await expect(page.getByTestId("graph-strip-title")).toHaveText("Graph · 32 nodes", { timeout: 20_000 });
  await expect(page.getByTestId("graph-strip-note")).toContainText("Step 3 of 6");
  await expect(page.getByTestId("faithfulness-badge")).toHaveCount(0);
  await expect(page.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 40_000 });
  await expect(page.getByTestId("graph-strip-title")).toHaveText("Graph · 32 nodes");
  await expect(page.getByTestId("graph-strip-note")).toHaveText("Complete walk. Tap to open.");
  const done = await expectFullScreenConversation(page, "done");
  expect(done.gap, "the question box sits on the tab bar").toBeLessThanOrEqual(12);

  // No canvas runs until the sheet is opened.
  await expect(page.getByTestId("walk-node")).toHaveCount(0);
  await strip(page).tap();
  await expect(sheet(page)).toBeVisible();
  expect(await sheet(page).evaluate((el) => el.matches(":modal"))).toBe(true);
  await expect(page.getByTestId("walk-node")).toHaveCount(32);
  await expect(page.getByTestId("walk-status")).toContainText("Walk complete · 32 nodes");
  const box = (await sheet(page).boundingBox())!;
  expect(box.width).toBe(390);
  expect(box.y + box.height).toBe(844);
  // The question heads the sheet in full.
  expect(await page.locator("#canvas-sheet-title").evaluate((el) => el.scrollHeight - el.clientHeight)).toBeLessThanOrEqual(1);
  await expectNothingClipped(page, "sheet");
  for (const tab of ["chart", "table", "papers", "graph"]) {
    await page.getByTestId(`ev-tab-${tab}`).tap();
    await expect(page.getByTestId(`ev-tab-${tab}`)).toHaveAttribute("aria-selected", "true");
    await expectNothingClipped(page, `sheet ${tab}`);
  }
  await page.getByTestId("canvas-sheet-close").tap();
  await expect(sheet(page)).toHaveCount(0);
  await expect(strip(page)).toBeFocused();
});

test("Escape closes the node card first, then the sheet", async ({ page }) => {
  await finishedDemo(page);
  await strip(page).tap();
  await page.getByTestId("walk-node").first().tap();
  await expect(page.getByTestId("right-inspector")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("right-inspector")).toHaveCount(0);
  await expect(sheet(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(sheet(page)).toHaveCount(0);
  await expect(strip(page)).toBeFocused();
});

test("tapping a citation opens the sheet on that source", async ({ page }) => {
  await finishedDemo(page);
  await page.getByTestId("answer-footnote").nth(1).tap();
  await expect(sheet(page)).toBeVisible();
  await expect(page.getByTestId("ev-tab-papers")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#fn-2")).toBeInViewport();
});

test("Ask about this on a node closes the sheet and puts the entity in the question box", async ({ page }) => {
  await finishedDemo(page);
  await strip(page).tap();
  await page.locator('[data-testid="walk-node"][aria-label^="Shenzhen University"]').tap();
  await page.getByTestId("right-inspector").getByRole("button", { name: "Ask about this" }).tap();
  await expect(sheet(page)).toHaveCount(0);
  await expect(page.getByTestId("ask-chip")).toContainText("Shenzhen University");
  await expect(page.getByTestId("ask-input")).toBeFocused();
});

test("a wider screen takes the side canvas back, and the sheet does not return by itself", async ({ page }) => {
  await finishedDemo(page);
  await strip(page).tap();
  await expect(sheet(page)).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(sheet(page)).toHaveCount(0);
  await expect(strip(page)).toHaveCount(0);
  await expect(page.getByTestId("ask-evidence")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(strip(page)).toBeVisible();
  await expect(sheet(page)).toHaveCount(0);
});

test("a stream that fails keeps what arrived behind the strip; an answer with nothing to show has none", async ({ page }) => {
  let calls = 0;
  const row = { id: "organization:test:a", name: "Example Institute" };
  await page.route("**/api/ask", (route) =>
    reply(
      ++calls === 1
        ? [["step", { step: 1, tool: "aggregate", args: {}, rows: [row], total: 1 }], ["error", { error: "boom" }]]
        : [["final", { answer: "Done.", plan: [], steps: [], linked: [], citations: [], result_papers: [], paper_ids: [], faithfulness: { passed: true, errors: [] }, from_cache: false }]],
    )(route),
  );
  await home(page);
  await page.getByTestId("ask-input").fill("A failing question");
  await page.getByTestId("ask-input").press("Enter");
  await expect(page.getByTestId("ask-failed")).toBeVisible();
  await expect(page.getByTestId("graph-strip-note")).toHaveText("What arrived before the answer stopped. Tap to open.");
  await page.getByTestId("ask-input").fill("A plain question");
  await page.getByTestId("ask-input").press("Enter");
  await expect(page.getByTestId("ask-answer-text")).toContainText("Done.");
  await expect(strip(page)).toHaveCount(0);
});

test.describe("320px", () => {
  test.use({ viewport: { width: 320, height: 568 } });

  test("the question box, preview strip and sheet fit", async ({ page }) => {
    await home(page);
    await expectFullScreenConversation(page, "320 empty");
    await expectNothingClipped(page, "320 empty");
    await page.getByTestId("demo-btn-demo-01-worked-example").tap();
    await expect(page.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 40_000 });
    await expectFullScreenConversation(page, "320 done");
    await expectNothingClipped(page, "320 done");
    await strip(page).tap();
    await expect(page.getByTestId("walk-node")).toHaveCount(32);
    // The graph keeps a usable height under the sheet's controls.
    expect((await page.getByTestId("walk-viewport").boundingBox())!.height).toBeGreaterThanOrEqual(200);
    for (const tab of ["graph", "table", "papers"]) {
      await page.getByTestId(`ev-tab-${tab}`).tap();
      await expectNothingClipped(page, `320 sheet ${tab}`);
    }
  });
});

test("320px and 390px: view names, filters and paper counts are not cut off", async ({ page }) => {
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 568 });
    await page.goto("/explore");
    const name = page.locator(".explore-view-name");
    await expect(name).toBeVisible({ timeout: 20_000 });
    expect(await name.evaluate((el) => el.scrollWidth - el.clientWidth), `${width}: view name`).toBeLessThanOrEqual(1);

    await page.goto("/topics");
    const row = page.locator('[data-testid="topics-table"] tbody tr').first();
    await expect(row).toBeVisible({ timeout: 20_000 });
    const papers = (await row.locator("td.num").first().boundingBox())!;
    const menu = (await row.locator("td.actions").boundingBox())!;
    expect(papers.x + papers.width, `${width}: the paper count is not under the row menu`).toBeLessThanOrEqual(menu.x);
    const outside = await page.locator(".view .seg button").evaluateAll((els) => els.filter((el) => el.getBoundingClientRect().right > window.innerWidth).map((el) => el.textContent));
    expect(outside, `${width}: filters`).toEqual([]);

    await page.goto("/network/release");
    const views = page.locator(".network-views a");
    await expect(views.first()).toBeVisible({ timeout: 20_000 });
    expect(await views.evaluateAll((els) => els.filter((el) => el.getBoundingClientRect().right > window.innerWidth).length), `${width}: Network views`).toBe(0);
  }
});

test("the scroll area ends above the tab bar, so a focused row is never behind it", async ({ page }) => {
  for (const path of ["/", "/groups", "/about"]) {
    await page.goto(path);
    await expect(page.locator(".tabbar")).toBeVisible();
    const bottom = (await page.locator(".main-content").boundingBox())!;
    const bar = (await page.locator(".tabbar").boundingBox())!;
    expect(bottom.y + bottom.height, path).toBeLessThanOrEqual(bar.y + 0.5);
  }
});
