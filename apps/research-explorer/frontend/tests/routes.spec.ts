/** Every old URL has one new home. Pure functions, so no browser or API is needed. */
import { expect, test } from "@playwright/test";
import { canonicalRedirectUrl, parsePath, pathFor, titleForRoute } from "../src/lib/router";

const redirect = (url: string) => {
  const parsed = new URL(url, "http://explorer.test");
  return canonicalRedirectUrl(parsed.pathname, parsed.search, parsed.hash);
};

test("old URLs redirect to their new routes", () => {
  const cases: Array<[string, string]> = [
    ["/ask", "/"],
    ["/ask/c123", "/?thread=c123"],
    ["/ask?q=hello", "/?q=hello"],
    ["/table", "/explore/table"],
    ["/table?mode=citations", "/explore/table?mode=citations"],
    ["/pulse", "/trends"],
    ["/groups", "/organizations"],
    ["/map", "/communities"],
    ["/?tab=graph", "/explore"],
    ["/?tab=table", "/explore/table"],
    ["/?tab=ask", "/"],
    ["/?tab=analytics", "/network/release"],
    ["/?tab=trends", "/trends"],
    ["/explore?tab=trends", "/trends"],
    ["/?mode=researchers", "/explore?mode=researchers"],
    ["/?node=n1&year_min=2023", "/explore?node=n1&year_min=2023"],
  ];
  for (const [from, to] of cases) expect(redirect(from), from).toBe(to);
});

test("a shared view link keeps its view and lands on the graph", () => {
  const view = encodeURIComponent(JSON.stringify({ workspaceTab: "graph" }));
  const target = redirect(`/?v=2&view=${view}`)!;
  expect(target.startsWith("/explore?")).toBe(true);
  expect(new URL(target, "http://explorer.test").searchParams.get("v")).toBe("2");
});

test("current routes stay put", () => {
  for (const url of ["/", "/?thread=c123", "/?q=hello", "/explore", "/explore/table", "/explore?mode=researchers", "/trends", "/network/release"]) {
    expect(redirect(url), url).toBeNull();
  }
});

test("paths and titles name the page", () => {
  expect(pathFor("ask")).toBe("/");
  expect(pathFor("ask", "c 1")).toBe("/?thread=c%201");
  expect(pathFor("explore", "table")).toBe("/explore/table");
  const title = (path: string, search = "") => titleForRoute(parsePath(path, search));
  expect(title("/")).toMatch(/^Ask · /);
  expect(title("/explore")).toMatch(/^Explore · /);
  expect(title("/explore/table")).toMatch(/^Table · /);
  expect(parsePath("/", "?thread=c123").param).toBe("c123");
});
