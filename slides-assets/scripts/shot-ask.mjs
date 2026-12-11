// Adapted from the Explorer shot-ask.mjs demo capture.
import { open, shot } from "./shot.mjs";

export async function captureAsk() {
  const page = await open("/ask");
  try {
    await page.getByTestId("demo-btn-demo-01-worked-example").click();
    await page.getByTestId("faithfulness-badge").waitFor({ timeout: 45_000 });
    const trace = page.getByTestId("ask-trace");
    const plan = trace.getByRole("button", { name: /^Plan/ });
    if (await plan.getAttribute("aria-expanded") === "false") await plan.click();
    await trace.locator("ol li").first().waitFor();
    await page.getByTestId("ev-tab-graph").click();
    await page.getByTestId("walk-node").first().waitFor();
    const pane = page.locator(".convo-scroll");
    await pane.evaluate((el) => { el.scrollTop = 0; });
    await shot(page, "slide18-ask-tsinghua-full");
    await shot(page, "slide18-ask-tsinghua-evidence", page.getByTestId("ask-evidence"));
    // Capture the conversation through its last trace step, including the question.
    const turn = page.getByTestId("ask-turn");
    const css = await page.addStyleTag({ content:
      ".convo-scroll { flex: none !important; overflow: visible !important; } " +
      ".ask-turn, .convo { overflow: visible !important; } " +
      '[data-testid="ask-turn"] > :not(.msg-user):not(.read-as):not(.plan) { display: none !important; }' });
    await pane.evaluate((el) => { el.scrollTop = 0; });
    await shot(page, "slide18-ask-tsinghua-plan", turn);
    await css.evaluate((element) => element.remove());
    await shot(page, "slide18-ask-tsinghua-crop-answer", page.getByTestId("ask-answer-text"));
    for (const tab of ["chart", "table"]) {
      await page.getByTestId(`ev-tab-${tab}`).click();
      const panel = page.getByTestId("ask-evidence");
      await panel.locator(tab === "table" ? "table" : '[data-chart-rendered="true"], canvas, svg[role="img"]').first().waitFor();
      await shot(page, `slide18-ask-tsinghua-${tab}`, panel);
      if (tab === "chart") {
        const crop = panel.locator('[data-chart-rendered="true"]').first();
        await shot(page, "slide18-ask-tsinghua-crop-chart", crop);
      }
    }
    const compact = await page.addStyleTag({ content:
      '.ev-body .table-scroll { overflow: visible !important; } ' +
      '.ev-body .table-scroll table.data th { position: static !important; } ' +
      '.ev-body table.data { min-width: 0 !important; width: 100% !important; } ' +
      '.ev-body table.data th, .ev-body table.data td { white-space: normal !important; } ' +
      '.ev-body table.data tbody tr:nth-child(n+9) { display: none !important; }' });
    const table = page.getByTestId("ask-table").filter({visible: true}).first();
    await shot(page, "slide18-ask-tsinghua-crop-table", table);
    const shareStep = page.getByRole("group", {name: "Result step"})
      .getByRole("button", {name: /change in share/i}).first();
    if (await shareStep.isVisible()) {
      await shareStep.click();
      await shot(page, "slide18-ask-tsinghua-crop-share", table);
      console.log(`DEMO SHARE TABLE: ${(await table.innerText()).replace(/\s+/g, " ")}`);
    }
    await compact.evaluate((element) => element.remove());
    const caveat = await page.getByText("Part of this question could not be answered", { exact: false }).allTextContents();
    if (caveat.length) console.log(`DEMO CAVEAT: ${caveat.join(" ")}`);
  } finally {
    await page.close();
  }
}
