/**
 * The node card speaks plain words: no internal codes, no "unknown" badge and no metric that was
 * not computed, for every label in both graph versions. Same servers as navigator.spec.ts
 * (Bolt 7690). Read only.
 */
import { expect, test, type APIRequestContext } from "@playwright/test";

test.use({ viewport: { width: 1440, height: 900 } });

const SHENZHEN = "organization:I4210145761"; // sector unknown, betweenness 0 as computed
const V4_NODES: Record<string, string> = {
  Researcher: "researcher:openalex:A5082525642",
  Paper: "paper:aaai:2021:17325",
  Organization: SHENZHEN,
  Topic: "topic:representation-learning",
  Venue: "venue:aaai",
};
const TILES: Record<string, string[]> = {
  Researcher: ["Degree", "Weighted degree", "Betweenness"],
  Paper: ["Degree", "PageRank", "Betweenness"],
  Organization: ["Degree", "Weighted degree", "Betweenness"],
  Topic: ["Degree", "Betweenness"],
  Venue: ["Degree"],
  Method: ["Degree"],
  Task: ["Degree"],
  Dataset: ["Degree"],
};
const JARGON = /\bunknown\b|org-community:|community:\d|Full-projection|Total DB|Full betweenness|Full PageRank|Louvain|Centrality metrics|organization_collaboration|researcher_collaboration|core_citations|paper_topics|release-d3c|enriched-cb|Mode E|dossier|incident|\(R\d|\bR\d{1,2}\b|[A-Z]{3,}_[A-Z]{2,}|validation error|Traceback/i;

async function enrichedNode(request: APIRequestContext, label: string) {
  const found = await (await request.get(`/api/explorer-enriched/search?label=${label}&limit=1`)).json();
  return found.results[0].id as string;
}

for (const graph of ["enriched", "v4"] as const)
  for (const label of Object.keys(TILES)) {
    if (graph === "v4" && !V4_NODES[label]) continue;
    test(`${graph} graph, ${label}: plain words and only computed metrics`, async ({ page, request }) => {
      const id = V4_NODES[label] || (await enrichedNode(request, label));
      await page.goto(`/explore?node=${encodeURIComponent(id)}`);
      const card = page.getByTestId("right-inspector");
      await expect(card.getByTestId("inspector-metrics")).toBeVisible({ timeout: 30_000 });
      if (graph === "v4") {
        await page.getByTestId("v4-switch").click();
        await expect(page.getByTestId("v4-switch")).toHaveAttribute("aria-checked", "true");
        await expect(page.getByTestId("graph-version-badge")).toContainText("47,875 nodes · 225,731 links", { timeout: 30_000 });
      }
      const metrics = card.getByTestId("inspector-metrics");
      await expect(metrics).toBeVisible({ timeout: 30_000 });
      await expect(metrics.locator("dt")).toHaveText(TILES[label]);
      for (const help of await metrics.locator("dl > div dd:last-child").allTextContents()) expect(help.length).toBeGreaterThan(10);
      const clustered = graph === "enriched" && (label === "Researcher" || label === "Organization");
      if (clustered) await expect(card.getByTestId("inspector-cluster").getByRole("button")).toHaveAttribute("title", /^N[12]:\d+$/);
      else await expect(card.getByTestId("inspector-cluster")).toHaveCount(0);
      if (graph === "v4") await expect(card.getByTestId("inspector-graph-version")).toHaveAttribute("title", /release v4 view of enriched-/);
      // What a reader sees, without the identifiers disclosure at the foot, which exists to show the id.
      const text = await card.evaluate((el) => {
        const copy = el.cloneNode(true) as HTMLElement;
        copy.querySelectorAll("details").forEach((d) => d.remove());
        document.body.appendChild(copy);
        const seen = copy.innerText;
        copy.remove();
        return seen;
      });
      expect(text.match(JARGON)?.[0], text).toBeUndefined();
      await card.screenshot({ path: `${process.env.NAVIGATOR_RUN_DIR || "/tmp/playwright-test-results"}/card-${graph}-${label}.png` });
    });
  }

test("the card's cluster name is the Communities tab's, and links to it", async ({ page }) => {
  await page.goto(`/explore?node=${SHENZHEN}`);
  const card = page.getByTestId("right-inspector");
  await expect(card.getByTestId("inspector-metrics")).toContainText("22.328", { timeout: 30_000 });
  await expect(card.getByTestId("inspector-release-community")).toHaveText("Show its 93 members on the graph");
  await expect(card.getByTestId("inspector-release-community")).toHaveAttribute("title", "org-community:00006");
  const link = card.getByTestId("inspector-cluster").getByRole("button");
  const name = (await link.textContent())!.trim();
  const id = (await link.getAttribute("title"))!;
  await link.click();
  await expect(page).toHaveURL(new RegExp(`/communities/${id.replace(":", "(:|%3A)")}$`));
  await expect(page.getByTestId("community-panel").getByRole("heading", { level: 2 })).toHaveText(name);
});
