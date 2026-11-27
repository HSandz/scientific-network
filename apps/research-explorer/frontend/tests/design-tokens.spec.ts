/** The token file is the one palette: the canvas mirrors it, and entity text stays readable. */
import { expect, test } from "@playwright/test";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { ENTITY_HEX, getThemeTokens } from "../src/lib/colors";

const SRC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../src");
const css = fs.readFileSync(path.join(SRC, "styles/tokens.css"), "utf-8");

function hexVars(selector: string): Record<string, string> {
  const start = css.indexOf(`\n${selector} {\n`);
  const body = css.slice(start, css.indexOf("\n}", start));
  return Object.fromEntries([...body.matchAll(/--([\w-]+):\s*(#[0-9A-Fa-f]{6})/g)].map((m) => [m[1], m[2].toUpperCase()]));
}
const light = hexVars(":root");
const themes = { light, dark: { ...light, ...hexVars(":root.dark") } };

const luminance = (hex: string) =>
  [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

const ENTITY_TOKEN: Record<string, string> = {
  Researcher: "researcher", Paper: "paper-node", Organization: "org", Topic: "topic",
  Venue: "venue", Method: "method", Task: "task", Dataset: "dataset",
};

for (const theme of ["light", "dark"] as const) {
  const vars = themes[theme];

  test(`${theme}: the canvas palette equals the tokens`, () => {
    for (const [label, token] of Object.entries(ENTITY_TOKEN)) {
      expect(ENTITY_HEX[theme][label as keyof (typeof ENTITY_HEX)["light"]].toUpperCase(), label).toBe(vars[token]);
    }
    const canvas = getThemeTokens(theme === "dark");
    expect(canvas.ground.toUpperCase()).toBe(vars.page);
    expect(canvas.surface.toUpperCase()).toBe(vars.surface);
    expect(canvas.labelInk.toUpperCase()).toBe(vars.ink);
  });

  test(`${theme}: eight distinct entity colours, and text colours meet AA`, () => {
    const entities = Object.values(ENTITY_TOKEN);
    expect(new Set(entities.map((name) => vars[name])).size).toBe(8);
    for (const name of [...entities, "ink", "muted", "rising-ink", "falling-ink"]) {
      for (const background of ["page", "surface", "subtle"]) {
        expect(contrast(vars[name], vars[background]), `${name} on ${background}`).toBeGreaterThanOrEqual(4.5);
      }
    }
    expect(contrast(vars["accent-ink"], vars.accent)).toBeGreaterThanOrEqual(4.5);
  });
}

test("one sans family: no serif remains in styles or components", () => {
  const files = fs.readdirSync(SRC, { recursive: true, encoding: "utf-8" }).filter((f) => /\.(css|tsx?)$/.test(f));
  const offenders = files.filter((f) => /var\(--serif\)|font-serif|source-serif/.test(fs.readFileSync(path.join(SRC, f), "utf-8")));
  expect(offenders).toEqual([]);
});
