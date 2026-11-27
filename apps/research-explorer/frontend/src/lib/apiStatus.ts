/** Whether the API matches this checkout, and which graph versions it serves. */
import { apiBuild as FRONTEND_API_BUILD } from "virtual:api-build";
import type { GraphSummaryResponse, HealthResponse } from "../types/explorer";

export function isStaleApi(health: HealthResponse | undefined): boolean {
  // A server older than this guard sends no api_build at all.
  return Boolean(FRONTEND_API_BUILD && health && health.api_build !== FRONTEND_API_BUILD);
}

export interface GraphSupport {
  /** null while unknown: keep the current graph version. */
  supportsEnriched: boolean | null;
  /** Set when /health and the summary do not agree. */
  conflict: string | null;
}

const CONFLICT_TAIL = "The graph version was not switched. Restart the API server.";

export function resolveGraphSupport(
  health: HealthResponse | undefined,
  summary: GraphSummaryResponse | undefined,
): GraphSupport {
  const fromHealth = health?.graph_mode
    ? health.graph_mode === "enriched"
    : (health?.supports_enriched ?? null);
  const fromSummary = summary?.supports_enriched ?? null;
  if (fromHealth === true) {
    const conflict =
      summary && fromSummary !== true
        ? `The API health check reports the enriched graph, but its summary does not. ${CONFLICT_TAIL}`
        : null;
    return { supportsEnriched: true, conflict };
  }
  if (fromSummary === true) {
    const conflict =
      fromHealth === false
        ? `The API summary reports the enriched graph, but its health check does not. ${CONFLICT_TAIL}`
        : null;
    return { supportsEnriched: true, conflict };
  }
  // Only a database that says it is v4 may lock the canvas to v4.
  if (fromHealth === false) return { supportsEnriched: false, conflict: null };
  return { supportsEnriched: null, conflict: null };
}
