/**
 * The canvas follows the answer. The recorded demo runs against the real API; states that cannot
 * be asked for on demand replace only POST /api/ask. Same servers as navigator.spec.ts (Bolt 7690).
 */
import { expect, test, type Page, type Route } from "@playwright/test";
import { readFileSync } from "node:fs";

test.use({ viewport: { width: 1440, height: 900 } });

const sse = (events: Array<[string, unknown]>) => events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");
const reply = (events: Array<[string, unknown]>) => (route: Route) => route.fulfill({ status: 200, contentType: "text/event-stream", body: sse(events) });

const nodes = (page: Page) => page.getByTestId("walk-node");
const status = (page: Page) => page.getByTestId("walk-status");

async function home(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("page-ask").getByTestId("ask-input")).toBeVisible({ timeout: 20_000 });
}
async function runDemo(page: Page) {
  await home(page);
  await page.getByTestId("demo-btn-demo-01-worked-example").click();
}
async function finished(page: Page) {
  await expect(page.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 40_000 });
  await expect(status(page)).toContainText("Walk complete");
}

/** Every node is named on the canvas, and its tooltip and accessible name carry the full name. */
async function expectAllNamed(page: Page) {
  const bad = await nodes(page).evaluateAll((els) =>
    els
      .filter((el) => {
        const shown = el.querySelector(".walk-text")?.textContent?.trim();
        return !shown || !el.getAttribute("title") || !el.getAttribute("aria-label") || getComputedStyle(el.querySelector(".walk-name")!).visibility === "hidden";
      })
      .map((el) => el.getAttribute("data-node-id")),
  );
  expect(bad).toEqual([]);
}

test("the cached demo grows on the canvas before the answer finishes, with every node named", async ({ page }) => {
  // The first step is on screen for under a second, which a busy machine can miss by polling,
  // so every state the canvas passes through is recorded as the page changes.
  await page.addInitScript(() => {
    const seen: string[] = ((window as any).__states = []);
    new MutationObserver(() => {
      const nodes = [...document.querySelectorAll('[data-testid="walk-node"]')];
      const unnamed = nodes.filter((el) => !el.querySelector(".walk-text")?.textContent?.trim() || !el.getAttribute("title") || !el.getAttribute("aria-label")).length;
      const line = document.querySelector('[data-testid="walk-status"]')?.textContent || "";
      const checked = document.querySelector('[data-testid="faithfulness-badge"]') ? "checked" : "unchecked";
      seen.push(`${nodes.length} nodes, ${unnamed} unnamed, ${checked}: ${line}`);
    }).observe(document, { subtree: true, childList: true, characterData: true });
  });
  await runDemo(page);
  await finished(page);
  // The first retrieval step: as many of the 222 collaborators as fit, with the question's
  // organization, all named, before the answer is there.
  const states: string[] = await page.evaluate(() => (window as any).__states);
  expect(states).toContain("32 nodes, 0 unnamed, unchecked: Step 3 of 6 · 222 in all; 50 listed, 32 strongest shown");
  // The settled graph holds the ranked organizations, what they were counted against and
  // collaborators, and says how much it leaves out.
  await expect(nodes(page)).toHaveCount(32);
  await expect(status(page)).toContainText("Walk complete · 32 nodes");
  await expect(page.getByTestId("ask-subgraph")).toContainText("further entries are not drawn");
  await expectAllNamed(page);
  // The spoken name begins with the visible one.
  const mismatched = await nodes(page).evaluateAll((els) =>
    els.filter((el) => !el.getAttribute("aria-label")!.startsWith(el.querySelector(".walk-text")!.textContent!)).map((el) => el.getAttribute("aria-label")),
  );
  expect(mismatched).toEqual([]);

  // Real predicates stay real; links Ask drew are marked as such and are never RELATED_TO.
  const edges = await page.locator("line.walk-edge").evaluateAll((els) => els.map((el) => `${el.getAttribute("data-edge-kind")}:${el.getAttribute("data-relation")}`));
  expect(new Set(edges)).toEqual(new Set(["graph:COLLABORATED_WITH", "computed:SHARED_PAPERS"]));
  await expect(page.getByTestId("walk-key")).toContainText("counted by this query (not a graph edge)");
});

test("keyboard focus opens a cut-off name in full", async ({ page }) => {
  await runDemo(page);
  await finished(page);
  const node = page.locator('[data-testid="walk-node"][aria-label^="Beijing National Research Center"]');
  const text = node.locator(".walk-text");
  const cut = () => text.evaluate((el) => el.scrollWidth > el.clientWidth + 1);
  expect(await cut()).toBe(true);
  await node.focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await expect(node).toBeFocused();
  await expect.poll(cut).toBe(false);
});

test("pointing at or focusing a citation highlights what it names on the canvas", async ({ page }) => {
  await runDemo(page);
  await finished(page);
  const cited = page.locator('[data-testid="walk-node"][data-cited]');
  await expect(cited).toHaveCount(0);
  const second = page.getByTestId("answer-footnote").nth(1);
  await second.hover();
  await expect(cited.first()).toHaveAttribute("aria-label", /Soochow University/);
  await expect(status(page)).toContainText("citation 2");
  await page.mouse.move(1, 450);
  await expect(cited).toHaveCount(0);
  await second.focus();
  await expect(cited).not.toHaveCount(0);
});

test("a canvas node opens the card over the canvas, marks citing sentences and can be asked about", async ({ page }) => {
  await runDemo(page);
  await finished(page);
  const canvas = page.getByTestId("walk-viewport");
  const width = (await canvas.boundingBox())!.width;
  const node = page.locator('[data-testid="walk-node"][aria-label^="Beijing National Research Center"]');
  await node.click();
  const card = page.getByTestId("right-inspector");
  await expect(card.getByTestId("inspector-node-name")).toContainText("Beijing National Research Center");
  // A card over the edge: the canvas keeps its width.
  expect((await canvas.boundingBox())!.width).toBe(width);
  await expect(page.locator(".answer .is-marked")).not.toHaveCount(0);
  await expect(card.getByTestId("inspector-graph-version")).toHaveText("From the release v4 analysis");
  await expect(card.getByTestId("inspector-graph-version")).toHaveAttribute("title", /^organization_collaboration · enriched-/);
  await expect(card).toContainText("In the organization collaboration network");
  await expect(card.getByTestId("inspector-open-full-page")).toBeVisible();
  await expect(card).not.toContainText(/validation error|Traceback|pydantic/i);
  await expect(card).not.toContainText("PageRank");

  await page.keyboard.press("Escape");
  await expect(card).toHaveCount(0);
  await expect(node).toBeFocused();

  await node.press("Enter");
  await card.getByTestId("inspector-ask-about").click();
  await expect(page.getByTestId("ask-chip")).toContainText("Beijing National Research Center");
  await expect(page.getByTestId("ask-input")).toBeFocused();

  const sent: Array<{ question: string; resolved_overrides?: Record<string, string> }> = [];
  await page.route("**/api/ask", async (route) => {
    sent.push(route.request().postDataJSON());
    await reply([["final", { answer: "Done.", plan: [], steps: [], linked: [], citations: [], faithfulness: { passed: true, errors: [] } }]])(route);
  });
  await page.getByTestId("ask-input").fill("Who does it work with?");
  await page.getByTestId("ask-input").press("Enter");
  await expect(page.getByTestId("ask-chip")).toHaveCount(0);
  await expect.poll(() => sent.length).toBe(1);
  const [name, id] = Object.entries(sent[0].resolved_overrides!)[0];
  expect(sent[0].question).toBe(`About ${name}: Who does it work with?`);
  expect(id).toMatch(/^organization:/);
});

test("Open walk in Explore dashes Ask's links and names every node; Show overview restores", async ({ page }) => {
  await runDemo(page);
  await finished(page);
  await page.getByTestId("evidence-show-walk-in-graph").click();
  await expect(page).toHaveURL("/explore");
  await expect(page.getByTestId("canvas-scope-banner")).toContainText("Walk:");
  const overlay = page.locator('path[role="button"][data-edge-id^="walk:"]');
  // One dashed link for each count the query made.
  await expect(overlay).toHaveCount(13, { timeout: 20_000 });
  await expect(overlay.first()).toHaveAttribute("stroke-dasharray", "5 5");
  await expect(overlay.first()).toHaveAttribute("aria-label", /Ask walk; not a graph edge/);
  await expect(page.locator('path[aria-label*="RELATED_TO"]')).toHaveCount(0);
  await expect(page.locator("[data-focus-label-summary]")).toBeHidden();
  await expect
    .poll(() => page.evaluate(() => JSON.parse(document.querySelector<HTMLElement>("[data-rendered-labels]")?.dataset.renderedLabels || "[]").length))
    .toBe(32);

  await page.getByTestId("nav-ask").click();
  await page.getByTestId("canvas-back-to-explore").click();
  await expect(page).toHaveURL("/explore");
  await expect(page.getByTestId("canvas-scope-banner")).toHaveCount(0);
});

test("ambiguous names show the candidates on the canvas beside the choices", async ({ page }) => {
  await page.route(
    "**/api/ask",
    reply([
      [
        "ambiguous",
        {
          answer: "",
          plan: [],
          steps: [],
          linked: [],
          ambiguous: [{ slot: "Wei Zhang", query: "Wei Zhang", candidates: [{ id: "researcher:test:one", name: "Wei Zhang", paper_count: 12 }, { id: "researcher:test:two", name: "Wei Zhang", paper_count: 3 }] }],
        },
      ],
    ]),
  );
  await home(page);
  await page.getByTestId("ask-input").fill("What does Wei Zhang work on?");
  await page.getByTestId("ask-input").press("Enter");
  await expect(nodes(page)).toHaveCount(2);
  await expect(page.getByTestId("ask-subgraph")).toHaveAttribute("data-graph-mode", "candidates");
  await expect(page.locator("line.walk-edge")).toHaveCount(0);
  await expect(status(page)).toContainText("2 researchers could be meant");
});

test("after an error the canvas keeps what arrived", async ({ page }) => {
  const rows = ["Alpha Lab", "Beta Institute"].map((name, i) => ({ id: `organization:test:${i}`, name, label: "Organization", paper_count: 5 - i }));
  await page.route(
    "**/api/ask",
    reply([
      ["parsed", { linked: [{ query: "Gamma University", id: "organization:test:g", name: "Gamma University", label: "Organization", slot: "organization" }] }],
      ["plan", { plan: [{ tool: "neighbors", args: { start: "organization:test:g", relation: "COLLABORATED_WITH" } }, { tool: "aggregate", args: {} }] }],
      ["step", { step: 1, tool: "neighbors", args: { start: "organization:test:g" }, rows, row_count: 2 }],
      [
        "subgraph",
        {
          nodes: [{ id: "organization:test:g", label: "Organization", name: "Gamma University", role: "anchor" }, ...rows.map((r) => ({ id: r.id, label: "Organization", name: r.name, role: "result" }))],
          edges: rows.map((r) => ({ edge_id: `edge:${r.id}`, source: "organization:test:g", target: r.id, relation: "COLLABORATED_WITH", kind: "graph" })),
        },
      ],
      ["error", { error: "boom" }],
    ]),
  );
  await home(page);
  await page.getByTestId("ask-input").fill("A failing question");
  await page.getByTestId("ask-input").press("Enter");
  await expect(page.getByTestId("ask-retry")).toBeVisible();
  await expect(nodes(page)).not.toHaveCount(0);
  await expect(status(page)).toContainText("Showing what arrived up to step 1");
});

// demo-01 is covered above. These are the other recorded answers that draw a walk.
for (const [demo, question] of [
  ["demo-03", "Which tasks co-occur most with diffusion models, and what datasets are used with diffusion models?"],
  ["demo-05", "demo-05"],
] as const)
  test(`${demo}: every walk node is named, and no link is drawn as RELATED_TO`, async ({ page, request }) => {
    const recorded = (await (await request.get("/api/ask/demos")).json()).demos.find((d: { demo_id: string }) => d.demo_id.startsWith(demo));
    expect(recorded, `${demo} is listed`).toBeTruthy();
    if (question !== demo) expect(recorded.question).toBe(question);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(`/?q=${encodeURIComponent(recorded.question)}`);
    await expect(page.getByTestId("ask-run-mode")).toContainText("Recorded demonstration", { timeout: 40_000 });
    await expect(page.getByTestId("faithfulness-badge")).toBeVisible({ timeout: 40_000 });
    await expect(status(page)).toContainText("Walk complete");
    expect(await nodes(page).count()).toBeGreaterThan(2);
    await expectAllNamed(page);
    const relations = await page.locator("line.walk-edge").evaluateAll((els) => els.map((el) => el.getAttribute("data-relation")));
    expect(relations.length).toBeGreaterThan(0);
    expect(relations).not.toContain("RELATED_TO");
  });

// The rows of this recorded stream are both stored from Peking University, the middle of the walk.
const pathStream = JSON.parse(readFileSync(new URL("./fixtures/path-walk-stream.json", import.meta.url), "utf8"));
for (const viewport of [
  { width: 1440, height: 900 },
  { width: 390, height: 844 },
])
  test(`a path answer runs from the question's source to its target at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.route(
      "**/api/ask",
      reply([
        ...(["plan", "step", "subgraph"] as const).map((name) => [name, pathStream[name]] as [string, unknown]),
        ["final", { answer: "Done.", mode: "multi_hop", plan: pathStream.plan.plan, steps: [pathStream.step], linked: pathStream.plan.linked, subgraph: pathStream.subgraph, citations: [], faithfulness: { passed: true, errors: [] } }],
      ]),
    );
    await home(page);
    await page.getByTestId("ask-input").fill("How is Megvii connected to Zhejiang University through shared papers?");
    await page.getByTestId("ask-input").press("Enter");
    if (viewport.width < 600) await page.getByTestId("graph-strip").click();
    await expect(status(page)).toContainText("Walk complete · 3 nodes");
    // The settled picture, read top to bottom.
    const walk = () =>
      nodes(page).evaluateAll((els) =>
        els
          .map((el) => ({ y: el.getBoundingClientRect().y, name: el.querySelector(".walk-text")!.textContent!, end: el.classList.contains("is-strong") }))
          .sort((a, b) => a.y - b.y)
          .map((n) => `${n.name}${n.end ? " (end)" : ""}`),
      );
    await expect.poll(walk).toEqual(["Megvii (end)", "Peking University", "Zhejiang University (end)"]);
    await page.screenshot({ path: `${process.env.NAVIGATOR_RUN_DIR || "/tmp/playwright-test-results"}/path-walk-${viewport.width}.png` });
  });

test("no two names overlap at any moment while the walk grows", async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  await home(page);
  // Look at every frame from the click to the finished walk, not only at the clean end.
  await page.evaluate(() => {
    const record = { frames: 0, shown: 0, overlaps: new Map<string, number>() };
    (window as any).__labels = record;
    const sample = () => {
      const boxes = [...document.querySelectorAll<HTMLElement>(".walk-node .walk-name")]
        .filter((el) => Number(getComputedStyle(el).opacity) > 0.05 && getComputedStyle(el).visibility !== "hidden")
        .map((el) => ({ text: el.textContent!.trim(), r: el.getBoundingClientRect() }));
      if (boxes.length) record.frames += 1;
      record.shown = Math.max(record.shown, boxes.length);
      boxes.forEach((a, i) =>
        boxes.slice(i + 1).forEach((b) => {
          const x = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
          const y = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
          if (x > 1 && y > 1) record.overlaps.set(`${a.text} / ${b.text}`, Math.round(Math.min(x, y)));
        }),
      );
      requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  });
  await page.getByTestId("demo-btn-demo-01-worked-example").click();
  await finished(page);
  await page.waitForTimeout(600);
  const seen = await page.evaluate(() => {
    const r = (window as any).__labels;
    return { frames: r.frames, shown: r.shown, overlaps: [...r.overlaps.entries()] };
  });
  expect(seen.frames).toBeGreaterThan(30);
  expect(seen.shown).toBe(32);
  expect(seen.overlaps).toEqual([]);
});

test("the node card stays over the graph only: another evidence tab closes it", async ({ page }) => {
  await runDemo(page);
  await finished(page);
  const card = page.getByTestId("right-inspector");
  for (const tab of ["Papers", "Table", "Chart"]) {
    await nodes(page).filter({ hasText: "Beijing National Research Center" }).click();
    await expect(card).toBeVisible();
    await page.getByRole("tab", { name: new RegExp(`^${tab}`) }).click();
    await expect(card).toHaveCount(0);
    await expect(page.locator(".answer .is-marked")).toHaveCount(0);
    await page.getByRole("tab", { name: /^Graph/ }).click();
    await expect(card).toHaveCount(0);
  }
});
