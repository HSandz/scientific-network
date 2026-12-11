/**
 * The one conversation (Ask page and dock). Graph data comes from the real API; where a state
 * cannot be asked for on demand (ambiguity, a failed or endless stream) only POST /api/ask is
 * replaced by scripted events. Same servers as navigator.spec.ts (Bolt 7690).
 */
import { expect, test, type Page, type Route } from "@playwright/test";

const sse = (events: Array<[string, unknown]>) => events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");

const answer = (text: string, extra: Record<string, unknown> = {}) => ({
  answer: text,
  plan: [{ tool: "aggregate", args: {} }],
  steps: [{ step: 1, tool: "aggregate", args: {}, rows: [], total: 0 }],
  linked: [],
  citations: [],
  result_papers: [],
  paper_ids: [],
  faithfulness: { passed: true, errors: [] },
  from_cache: false,
  ...extra,
});

const AMBIGUOUS = {
  answer: "",
  plan: [],
  steps: [],
  linked: [],
  ambiguous: [
    {
      slot: "Wei Zhang",
      query: "Wei Zhang",
      candidates: [
        { id: "researcher:test:one", name: "Wei Zhang", paper_count: 12 },
        { id: "researcher:test:two", name: "Wei Zhang", paper_count: 3 },
      ],
    },
  ],
};

type AskBody = { question: string; mode: string; use_cache: boolean; resolved_overrides?: Record<string, string> };

/** Answer each POST /api/ask from a list of scripts, recording what was sent. */
async function script(page: Page, replies: Array<(route: Route) => Promise<void> | void>) {
  const sent: AskBody[] = [];
  await page.route("**/api/ask", async (route) => {
    sent.push(route.request().postDataJSON() as AskBody);
    await replies[Math.min(sent.length, replies.length) - 1](route);
  });
  return sent;
}
const reply = (events: Array<[string, unknown]>) => (route: Route) => route.fulfill({ status: 200, contentType: "text/event-stream", body: sse(events) });
/** Never answers, so the run stays open until it is stopped. */
const hang = () => () => new Promise<void>(() => {});

async function home(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("page-ask").getByTestId("ask-input")).toBeVisible({ timeout: 20_000 });
}
async function send(page: Page, text: string) {
  await page.getByTestId("ask-input").fill(text);
  await page.getByTestId("ask-input").press("Enter");
}

// The "chromium" project's device profile is 1280x720; the dock opens by default from 1440.
test.use({ viewport: { width: 1440, height: 900 } });

test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
});

test("empty state: product and corpus, composer and suggested questions from /ask/demos", async ({ page }) => {
  await home(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Ask the AAAI and IJCAI research graph");
  await expect(page.locator(".welcome")).toContainText("2021–2025");
  await expect(page.getByRole("heading", { name: "Suggested questions" })).toBeVisible();
  const starters = page.locator("[data-starter]");
  await expect(starters.first()).toBeVisible();
  expect(await starters.count()).toBeGreaterThanOrEqual(4);
  expect(await starters.count()).toBeLessThanOrEqual(7);
  await expect(page.locator(".welcome .composer")).toBeVisible();
  await expect(page.getByTestId("ask-submit")).toBeDisabled();
  await expect(page.locator(".composer button.send")).toHaveCount(1);
});

test("settings popover sends the chosen mode and cache setting; Escape closes it", async ({ page }) => {
  const sent = await script(page, [reply([["final", answer("Done.")]])]);
  await home(page);
  await page.getByTestId("ask-settings").click();
  await expect(page.getByRole("group", { name: "Answer settings" })).toContainText("Reuse saved results");
  await page.getByRole("radiogroup", { name: "How to search" }).getByText("Global").click();
  await page.getByTestId("ask-use-cache").uncheck();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("group", { name: "Answer settings" })).toHaveCount(0);
  await expect(page.getByTestId("ask-settings")).toBeFocused();
  await send(page, "What is here?");
  await expect(page.getByTestId("ask-answer-text")).toContainText("Done.");
  expect(sent[0]).toMatchObject({ mode: "global", use_cache: false });
});

test("stop ends the run, keeps the question, and Try again runs it in place", async ({ page }) => {
  const sent = await script(page, [hang(), reply([["final", answer("Second attempt.")]])]);
  await home(page);
  await send(page, "A slow question");
  await page.getByTestId("ask-stop").click();
  await expect(page.getByTestId("ask-failed")).toContainText("You stopped this answer.");
  await expect(page.getByTestId("ask-stop")).toHaveCount(0);
  await expect(page.getByTestId("ask-submit")).toBeVisible();
  await page.getByTestId("ask-retry").click();
  await expect(page.getByTestId("ask-answer-text")).toContainText("Second attempt.");
  await expect(page.getByTestId("ask-turn")).toHaveCount(1);
  expect(sent.map((s) => s.question)).toEqual(["A slow question", "A slow question"]);
});

test("a stream error shows a short message, keeps what arrived (also after reload), and never shows server text", async ({ page }) => {
  const partial: Array<[string, unknown]> = [
    ["plan", { plan: [{ tool: "aggregate", args: {} }, { tool: "aggregate", args: {} }] }],
    ["step", { step: 1, tool: "aggregate", args: {}, rows: [], total: 0 }],
  ];
  await script(page, [reply([...partial, ["error", { error: "ValidationError: 2 validation errors for ConnectedEntityGroup" }]])]);
  await home(page);
  await send(page, "A failing question");
  for (const pass of ["live", "reloaded"]) {
    await expect(page.getByTestId("ask-failed"), pass).toContainText("The answer could not be finished.");
    await expect(page.getByTestId("ask-retry"), pass).toBeVisible();
    await expect(page.getByTestId("ask-trace"), pass).toBeVisible();
    await expect(page.getByTestId("page-ask"), pass).not.toContainText(/validation error|ConnectedEntityGroup/i);
    if (pass === "live") await page.reload();
  }
});

test("a failed request and a stream that ends early both offer Try again", async ({ page }) => {
  await script(page, [(route) => route.fulfill({ status: 429, body: "slow down" }), reply([["status", { stage: "parsing" }]])]);
  await home(page);
  await send(page, "First");
  await expect(page.getByTestId("ask-failed")).toContainText("Too many requests.");
  await page.getByTestId("ask-retry").click();
  await expect(page.getByTestId("ask-failed")).toContainText("The answer could not be finished.");
});

test("a step error is flagged and offers Try again beside the answer", async ({ page }) => {
  const failed = answer("Partial answer.", { steps: [{ step: 1, tool: "aggregate", args: {}, rows: [], total: 0, error: "boom" }] });
  await script(page, [reply([["final", failed]])]);
  await home(page);
  await send(page, "One bad step");
  await expect(page.getByTestId("ask-answer-text")).toContainText("Partial answer.");
  await expect(page.getByTestId("ask-trace").locator('[data-state="error"]').first()).toBeVisible();
  await expect(page.getByTestId("ask-retry")).toBeVisible();
});

test("the trace exposes reported status, dependencies and intermediate evidence", async ({ page }) => {
  const steps = [
    { step: 1, tool: "find", args: { text: "A university" }, status: "ok", rows: [{ name: "A university" }] },
    { step: 2, tool: "neighbors", args: { node_id: "organization:example", limit: 50 }, status: "empty", rows: [], depends_on: [1] },
    { step: 3, tool: "aggregate", args: {}, status: "skipped", rows: [], depends_on: [2], note: "Step 2 returned no IDs." },
    { step: 4, tool: "aggregate", args: {}, status: "error", rows: [], note: "The query could not be run." },
  ];
  const final = answer("Results cover part of the question.", {
    steps, plan: steps.map(({ tool, args }) => ({ tool, args })), outcome: "partial",
    answer_source: "results", answer_steps: [4], from_cache: true,
  });
  await script(page, [reply([["status", { stage: "cached" }], ["final", final]])]);
  await home(page);
  await send(page, "A recorded research question");
  const trace = page.getByTestId("ask-trace");
  const toggle = trace.getByRole("button", { name: /Execution trace/ });
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(trace.locator('[data-state="empty"]')).toContainText("No matching records");
  await expect(trace.locator('[data-state="skipped"]')).toContainText("Step 2 returned no IDs.");
  await expect(trace.locator('[data-state="error"]')).toContainText("Failed");
  await expect(page.getByTestId("ask-partial-answer")).toContainText("Limited evidence");
  await expect(toggle).toContainText("Limited evidence");
  const empty = trace.locator('[data-state="empty"]');
  await empty.locator("summary").click();
  await expect(empty.getByText("organization:example")).toBeVisible();
  await expect(empty.getByText("50", { exact: true })).toBeVisible();
  await empty.getByRole("button", { name: "Step 1", exact: true }).click();
  await expect(trace.locator('[data-kind="find"]')).toBeFocused();
  await trace.getByRole("button", { name: "View step 1 results" }).click();
  await expect(page.getByTestId("ask-step-evidence")).toContainText("A university");
  await page.getByRole("button", { name: "All answer results" }).click();
  await expect(page.getByTestId("ask-step-evidence")).toHaveCount(0);
  await toggle.click();
  await expect(trace.locator(".trace-list")).toBeHidden();
  await toggle.click();
  await expect(empty.getByText("organization:example")).toBeVisible();
});

test("ambiguous names are choices; each choice is sent with the ones before it", async ({ page }) => {
  const second = { ...AMBIGUOUS, ambiguous: [{ ...AMBIGUOUS.ambiguous[0], slot: "Li Wang", query: "Li Wang" }] };
  const sent = await script(page, [reply([["ambiguous", AMBIGUOUS]]), reply([["ambiguous", second]]), reply([["final", answer("Connected.")]])]);
  await home(page);
  await send(page, "How is Wei Zhang connected to Li Wang?");
  await expect(page.getByTestId("ask-candidate")).toHaveCount(2);
  await page.getByTestId("ask-candidate").first().click();
  await expect(page.getByTestId("ask-ambiguous").last()).toContainText("Li Wang");
  await page.getByTestId("ask-ambiguous").last().getByTestId("ask-candidate").nth(1).click();
  await expect(page.getByTestId("ask-answer-text")).toContainText("Connected.");
  expect(sent[2].resolved_overrides).toEqual({ "Wei Zhang": "researcher:test:one", "Li Wang": "researcher:test:two" });
  expect(sent[2].use_cache).toBe(false);
});

test("threads: new thread, switching, and the thread survives navigation and the dock", async ({ page }) => {
  await script(page, [reply([["final", answer("Alpha answer.")]]), reply([["final", answer("Beta answer.")]])]);
  await home(page);
  await send(page, "Alpha question");
  await expect(page).toHaveURL(/\?thread=/);
  const alpha = page.url();
  await page.getByTestId("ask-new-thread").click();
  await expect(page).toHaveURL("/");
  await expect(page.getByTestId("ask-turn")).toHaveCount(0);
  await expect(page.getByTestId("ask-input")).toBeFocused();
  await send(page, "Beta question");
  await expect(page.getByTestId("ask-answer-text")).toContainText("Beta answer.");
  await page.getByTestId("ask-threads").click();
  await expect(page.getByTestId("ask-thread-item")).toHaveCount(2);
  await page.getByTestId("ask-thread-item").filter({ hasText: "Alpha" }).click();
  await expect(page).toHaveURL(alpha);
  await expect(page.getByTestId("ask-answer-text")).toContainText("Alpha answer.");

  // Trends docks the same thread, open by default at 1440 and foldable.
  await page.getByTestId("nav-trends").click();
  const dock = page.getByTestId("ask-dock");
  await expect(dock.getByTestId("ask-answer-text")).toContainText("Alpha answer.");
  await page.getByTestId("collapse-ask-dock").click();
  await expect(dock).toHaveCount(0);
  await expect(page.getByTestId("open-ask-dock")).toBeVisible();
  await page.getByTestId("nav-topics").click();
  await expect(dock).toHaveCount(0);

  await page.getByTestId("nav-ask").click();
  await expect(page).toHaveURL(alpha);
  await expect(page.getByTestId("ask-turn")).toHaveCount(1);
});

test("an answer started in the dock keeps streaming across pages", async ({ page }) => {
  let release: () => void = () => {};
  const gate = new Promise<void>((resolve) => (release = resolve));
  await script(page, [
    async (route) => {
      await gate;
      await reply([["final", answer("Arrived after navigation.")]])(route);
    },
  ]);
  await page.goto("/trends");
  const dock = page.getByTestId("ask-dock");
  await dock.getByTestId("ask-input").fill("Keep going");
  await dock.getByTestId("ask-input").press("Enter");
  await expect(dock.getByTestId("ask-stop")).toBeVisible();
  await page.getByTestId("nav-organizations").click();
  await expect(dock.getByTestId("ask-stop")).toBeVisible();
  release();
  await expect(dock.getByTestId("ask-answer-text")).toContainText("Arrived after navigation.");
});

test("a citation opens the Papers view, from the page and from the dock; ?q= asks once", async ({ page }) => {
  const sent = await script(page, [reply([["final", answer("Unused.")]])]);
  await page.goto("/?q=From%20search");
  await expect(page.getByTestId("ask-answer-text")).toContainText("Unused.");
  await expect(page).toHaveURL(/\/\?thread=/);
  await page.reload();
  await expect(page.getByTestId("ask-turn")).toHaveCount(1);
  expect(sent).toHaveLength(1);

  await page.unroute("**/api/ask");
  await page.goto("/trends");
  const dock = page.getByTestId("ask-dock");
  await dock.locator("[data-starter]").filter({ hasText: /Tsinghua/i }).click();
  await expect(dock.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 30_000 });
  await dock.getByTestId("answer-footnote").first().click();
  await expect(page).toHaveURL(/\/\?thread=/);
  await expect(page.getByTestId("ev-tab-papers")).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("ask-papers")).toContainText("Cited in the answer");
});

test("the conversation pane resizes by keyboard, stays at least 380px and is remembered", async ({ page }) => {
  await home(page);
  const pane = page.locator(".ask-pane");
  const expectWidth = (px: number) => expect.poll(async () => Math.round((await pane.boundingBox())!.width)).toBe(px);
  await expectWidth(480);
  const handle = page.getByTestId("ask-resizer");
  await handle.focus();
  await page.keyboard.press("ArrowRight");
  await expectWidth(496);
  await page.keyboard.press("Home");
  await expectWidth(380);
  await page.keyboard.press("ArrowLeft");
  await expectWidth(380);
  await page.keyboard.press("ArrowRight");
  await page.reload();
  await expect(handle).toHaveAttribute("aria-valuenow", "396");
  const box = (await handle.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + 200);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 100, box.y + 200, { steps: 5 });
  await page.mouse.up();
  await expectWidth(496);
});

test("below 1440 the dock starts folded; / opens it and focuses the question box", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/trends");
  await expect(page.getByTestId("open-ask-dock")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("ask-dock")).toHaveCount(0);
  await page.getByTestId("brand-home").focus();
  await page.keyboard.press("/");
  await expect(page.getByTestId("ask-dock").getByTestId("ask-input")).toBeFocused();
});

test("Enter that confirms an input-method conversion does not send, also as Safari reports it", async ({ page }) => {
  const sent = await script(page, [reply([["final", answer("Done.")]])]);
  await home(page);
  const box = page.getByTestId("ask-input");
  await box.fill("図の方法");
  // Safari delivers compositionend first: isComposing is already false and only keyCode 229 remains.
  for (const init of [{ isComposing: true }, { keyCode: 229 }])
    await box.evaluate((el, extra) => el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true, ...extra })), init);
  await expect(page.getByTestId("ask-turn")).toHaveCount(0);
  await expect(box).toHaveValue("図の方法");
  await box.press("Enter");
  await expect(page.getByTestId("ask-answer-text")).toContainText("Done.");
  expect(sent).toHaveLength(1);
});

test("popups close when keyboard focus leaves them, and picking a thread keeps focus", async ({ page }) => {
  await script(page, [reply([["final", answer("Done.")]])]);
  await home(page);
  const settings = page.getByRole("group", { name: "Answer settings" });
  await page.getByTestId("ask-settings").click();
  await expect(settings).toBeVisible();
  await page.getByTestId("ask-input").focus();
  await expect(settings).toHaveCount(0);
  await send(page, "Only question");
  await expect(page.getByTestId("ask-answer-text")).toContainText("Done.");
  await page.getByTestId("ask-threads").click();
  await page.getByTestId("ask-new-thread").focus();
  await expect(page.getByTestId("ask-thread-list")).toHaveCount(0);
  await page.getByTestId("ask-threads").press("Enter");
  await page.getByTestId("ask-thread-item").press("Enter");
  await expect(page.getByTestId("ask-thread-list")).toHaveCount(0);
  await expect(page.getByTestId("ask-threads")).toBeFocused();
});

test("a saved thread opens at its latest question", async ({ page }) => {
  const long = Array.from({ length: 40 }, (_, i) => `Line ${i + 1} of a long answer.`).join("\n\n");
  await script(page, [reply([["final", answer(long)]])]);
  await home(page);
  for (const [i, q] of ["First question", "Second question"].entries()) {
    await send(page, q);
    await expect(page.getByTestId("ask-turn")).toHaveCount(i + 1);
    await expect(page.getByTestId("ask-submit")).toBeVisible();
  }
  const latest = () => page.getByTestId("ask-turn").last().locator(".msg-user");
  await page.reload();
  await expect(latest()).toBeInViewport({ timeout: 20_000 });
  await page.getByTestId("nav-trends").click();
  await expect(page.getByTestId("ask-dock").getByTestId("ask-turn")).toHaveCount(2);
  await expect(latest()).toBeInViewport();
});

test("Escape closes the overlaying dock even when focus is on the page behind it", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/trends");
  await page.getByTestId("open-ask-dock").click({ timeout: 20_000 });
  await expect(page.getByTestId("ask-dock")).toBeVisible();
  await page.getByTestId("nav-trends").focus();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("ask-dock")).toHaveCount(0);
});
