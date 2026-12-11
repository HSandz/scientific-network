// Adapted from the Explorer shot.mjs helper. Desktop light at 2x.
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const require = createRequire(new URL("../../apps/research-explorer/frontend/package.json", import.meta.url));
const { chromium } = require("@playwright/test");
export const assets = fileURLToPath(new URL("../", import.meta.url));
export const base = (process.env.BASE || "https://scientific-network-explorer.pages.dev").replace(/\/$/, "");
export const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH || "/usr/bin/google-chrome", args: ["--no-sandbox"],
});
export const context = await browser.newContext({
  viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2,
  colorScheme: "light", reducedMotion: "reduce",
});
await context.addInitScript(() => localStorage.setItem("scientific-network-theme-v1", "light"));
const errors = new Set();

export async function open(route) {
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.add(`${route} | pageerror | ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") errors.add(`${route} | console.error | ${message.text()}`);
  });
  page.on("response", (response) => {
    if (response.status() >= 400) {
      errors.add(`${route} | HTTP ${response.status()} | ${response.url()}`);
    }
  });
  await page.goto(base + route, { waitUntil: "networkidle" });
  await page.locator("#main-content > *").first().waitFor();
  await page.evaluate(() => document.fonts.ready);
  console.log(`ROUTE ${route} → ${new URL(page.url()).pathname}`);
  return page;
}

export async function ready(page) {
  await page.mouse.move(0, 0);
  await page.waitForFunction(() => {
    const visible = (el) => !!el.getBoundingClientRect().width && !!el.getBoundingClientRect().height;
    const transient = document.querySelectorAll('#main-content [aria-busy="true"], #main-content .skeleton, #main-content .loading, #main-content .loading-line, [data-testid="stale-api-notice"], #main-content [aria-label="Working"], [role="dialog"], [role="tooltip"]');
    return ![...transient].some(visible);
  });
  const errorText = /stale API|failed to load|network error|service unavailable/i;
  const [dark, mainText] = await Promise.all([
    page.locator("html").evaluate((html) => html.classList.contains("dark")),
    page.locator("#main-content").innerText(),
  ]);
  if (dark || errorText.test(mainText)) throw Error("Page has dark theme or a visible loading error");
}

export async function shot(page, name, locator, fullPage = false) {
  if (locator) await locator.waitFor();
  await ready(page);
  const opts = { path: path.join(assets, "screenshots", name + ".png"), animations: "disabled", caret: "hide" };
  if (locator) await locator.screenshot(opts);
  else await page.screenshot({ ...opts, fullPage });
  console.log(`SHOT ${name}.png`);
}

export async function finish() {
  console.log(errors.size ? [...errors].join("\n") : "No console errors, uncaught page errors or HTTP errors.");
  await browser.close();
}
