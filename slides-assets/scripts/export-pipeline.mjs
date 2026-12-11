import path from "node:path";
import { assets, browser, context } from "./shot.mjs";

try {
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await page.goto(new URL("../../docs/final-exam/ask-pipeline-diagram.html", import.meta.url).href,
    { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);
  await page.addStyleTag({ content: ".diagram-container { overflow: visible; }" });
  const content = page.locator(".container");
  const name = "slide17-ask-pipeline";
  await content.screenshot({ path: path.join(assets, "png", name + ".png"), animations: "disabled" });
  for (const [selector, suffix] of [["svg.d1", "luong-tra-loi"], ["svg.d2", "luong-goi-cong-cu"]]) {
    await page.locator(selector).screenshot({
      path: path.join(assets, "png", `${name}-crop-${suffix}.png`), animations: "disabled",
    });
  }
  await page.emulateMedia({ media: "screen" });
  await page.addStyleTag({ content: "body { padding: 0; } .container { margin: 0; }" });
  const { width, height } = await content.boundingBox();
  await page.pdf({
    path: path.join(assets, name + ".pdf"), width: Math.ceil(width), height: Math.ceil(height) + 1,
    printBackground: true, displayHeaderFooter: false, pageRanges: "1",
  });
  console.log(errors.length ? errors.join("\n") : "Pipeline export: no console or page errors.");
} finally {
  await browser.close();
}
