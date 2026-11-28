/**
 * A node's centrality values in reader's words. They come from the release v4 analysis in both
 * graph versions. A metric the analysis did not compute is left out, never shown as 0.
 */
import React from "react";
import { useQuery } from "@tanstack/react-query";
import { navigatorApi } from "../../lib/navigatorApi";
import { clusterTitle } from "../../lib/communityModel";
import { navigate, pathFor } from "../../lib/router";
import type { NodeDetailResponse } from "../../types/explorer";

interface Projection {
  title: string;
  /** Links of the network itself, for degree; null where every link weighs 1, so the strength is the degree. */
  relation: "COAUTHORED_WITH" | "COLLABORATED_WITH" | null;
  degreeHelp: string;
}

const PROJECTIONS: Record<string, Projection> = {
  researcher_collaboration: { title: "In the co-authorship network", relation: "COAUTHORED_WITH", degreeHelp: "Researchers it has written a paper with." },
  organization_collaboration: { title: "In the organization collaboration network", relation: "COLLABORATED_WITH", degreeHelp: "Organizations it has shared a paper with." },
  core_citations: { title: "In the citation network of the corpus", relation: null, degreeHelp: "Citation links to and from other corpus papers." },
  paper_topics: { title: "In the paper and topic network", relation: null, degreeHelp: "Papers assigned to this topic." },
};

/** Small positive values keep their size instead of rounding to a row of zeros. */
const decimals = (v: number, places: number) => (v === 0 ? "0" : v < 10 ** -places ? v.toExponential(1) : v.toFixed(places));

export function metricTiles(detail: NodeDetailResponse): Array<{ name: string; value: string; help: string }> {
  const m = detail.node.full_metrics;
  const p = m && PROJECTIONS[m.projection || ""];
  if (!m || !p) return [];
  const tiles: Array<{ name: string; value: string; help: string }> = [];
  const degree = p.relation ? detail.relation_counts[p.relation] || 0 : m.degree_strength;
  if (degree != null) tiles.push({ name: "Degree", value: degree.toLocaleString("en"), help: p.degreeHelp });
  if (p.relation && m.degree_strength != null)
    tiles.push({ name: "Weighted degree", value: m.degree_strength.toFixed(3), help: "Total weight of those links. Each paper splits a weight of 1 across the pairs on it." });
  if (m.pagerank != null) tiles.push({ name: "PageRank", value: decimals(m.pagerank, 6), help: "Higher when cited by papers that are themselves well cited." });
  if (m.betweenness != null)
    tiles.push({ name: "Betweenness", value: decimals(m.betweenness, 5), help: "How often it lies on the shortest routes between others, 0 to 1. Estimated from a sample of 256 starting points." });
  return tiles;
}

const CommunityCluster: React.FC<{ nodeId: string }> = ({ nodeId }) => {
  const q = useQuery({ queryKey: ["node-cluster", nodeId], queryFn: ({ signal }) => navigatorApi.getNodeCluster(nodeId, signal), staleTime: 600_000, retry: false });
  const cluster = q.data?.cluster;
  if (!cluster) return null;
  return (
    <div className="pt-2 border-t border-border text-xs space-y-0.5" data-testid="inspector-cluster">
      <div className="text-muted">Cluster in the Communities tab</div>
      <button type="button" title={cluster.community_id} onClick={() => navigate(pathFor("communities", cluster.community_id))} className="text-left text-ink underline underline-offset-2 hover:text-accent">
        {clusterTitle(cluster)}
      </button>
      {cluster.ai_generated_label && <div className="text-faint">{cluster.ai_generated_label}.</div>}
    </div>
  );
};

export const NodeMetrics: React.FC<{
  detail: NodeDetailResponse;
  /** The graph the card is read from, in words, with its version code for the tooltip. */
  graph: { name: string; code: string };
  /** The Communities tab describes the enriched graph. */
  enriched: boolean;
  visibleDegree: number;
  visibleStrength: number;
  onShowReleaseCommunity: (communityId: string) => void;
}> = ({ detail, graph, enriched, visibleDegree, visibleStrength, onShowReleaseCommunity }) => {
  const { node } = detail;
  const metrics = node.full_metrics;
  const tiles = metricTiles(detail);
  const projection = tiles.length ? PROJECTIONS[metrics!.projection!] : null;
  return (
    <section className="p-3.5 rounded-[8px] bg-ground border border-border space-y-2.5" data-testid="inspector-metrics">
      <div className="text-xs">
        <div className="font-medium text-ink">{projection ? projection.title : "Links"}</div>
        <div className="text-faint" data-testid="inspector-graph-version" title={projection ? `${metrics!.projection} · ${graph.code}` : graph.code}>
          {projection ? "From the release v4 analysis" : `In the ${graph.name}`}
        </div>
      </div>

      <dl className="grid grid-cols-2 gap-2 text-xs">
        {(projection ? tiles : [{ name: "Degree", value: detail.total_degree.toLocaleString("en"), help: "All links of any type." }]).map((t) => (
          <div key={t.name} className="p-2.5 rounded-[6px] bg-surface border border-border">
            <dt className="text-muted">{t.name}</dt>
            <dd className="mt-0.5 text-sm font-semibold text-ink tabular-nums">{t.value}</dd>
            <dd className="mt-1 text-faint leading-snug">{t.help}</dd>
          </div>
        ))}
      </dl>

      <div className="pt-2 border-t border-border flex items-center justify-between gap-2 text-xs">
        <span className="text-muted">Links shown on this canvas</span>
        <span data-testid="inspector-displayed-degree" className="font-medium text-ink tabular-nums">
          {visibleDegree} (weight {visibleStrength.toFixed(2)})
        </span>
      </div>

      {enriched && (node.label === "Researcher" || node.label === "Organization") && <CommunityCluster nodeId={node.id} />}

      {metrics?.community_id && (
        <div className="pt-2 border-t border-border text-xs space-y-0.5">
          <div className="text-muted">Community in the release v4 analysis</div>
          <button
            type="button"
            title={metrics.community_id}
            data-testid="inspector-release-community"
            onClick={() => onShowReleaseCommunity(metrics.community_id!)}
            className="text-left text-ink underline underline-offset-2 hover:text-accent"
          >
            Show its {metrics.community_size?.toLocaleString("en")} members on the graph
          </button>
        </div>
      )}
    </section>
  );
};
