import { GraphNode, NodeLabel, RelationType, ViewMode } from "../types/explorer";

/** Entity colours for the WebGL canvas, which cannot read CSS variables. Mirrors styles/tokens.css. */
export const ENTITY_HEX: Record<"light" | "dark", Record<NodeLabel, string>> = {
  light: {
    Researcher: "#4F6E22", Paper: "#5F6B77", Organization: "#4A586C", Topic: "#A94355",
    Venue: "#8A5A24", Method: "#5546C8", Task: "#10766A", Dataset: "#983580",
  },
  dark: {
    Researcher: "#A9C76E", Paper: "#95A2B0", Organization: "#A9BAD3", Topic: "#EC93A1",
    Venue: "#D7A56A", Method: "#ABA2F5", Task: "#52C9B6", Dataset: "#E08CCB",
  },
};

/** Entity colours for DOM swatches: they follow the theme through the tokens. */
export const LABEL_COLORS: Record<NodeLabel, string> = {
  Researcher: "var(--researcher)",
  Paper: "var(--paper-node)",
  Organization: "var(--org)",
  Topic: "var(--topic)",
  Venue: "var(--venue)",
  Method: "var(--method)",
  Task: "var(--task)",
  Dataset: "var(--dataset)",
};

export interface ThemeTokens {
  ground: string;
  surface: string;
  raised: string;
  active: string;
  border: string;
  rule: string;
  control: string;
  text: string;
  muted: string;
  faint: string;
  accent: string;
  positive: string;
  warning: string;
  negative: string;
  chart1: string;
  chart2: string;
  chart3: string;
  chart4: string;
  chartGrid: string;
  chartAxis: string;
  chartPrimarySeries: string;
  chartInkSeries: string;
  chartSecondarySeries: string;
  heatmapScale: string[];
  contextEdge: string;
  dimmedEdge: string;
  focusedEdge: string;
  dimmedNode: string;
  labelPillBg: string;
  labelInk: string;
  hoverBg: string;
  hoverStroke: string;
  hoverInk: string;
  focusRing: string;
}

export function getThemeTokens(darkMode: boolean): ThemeTokens {
  if (darkMode) {
    return {
      ground: "#0e1217",
      surface: "#161b22",
      raised: "#1f2630",
      active: "#2a323e",
      border: "#2a323e",
      rule: "#2a323e",
      control: "#465261",
      text: "#e9edf2",
      muted: "#a6b1bf",
      faint: "#a6b1bf",
      accent: "#e9edf2",
      positive: "#3fc07a",
      warning: "#e5a93b",
      negative: "#e5566f",
      chart1: "#e9edf2",
      chart2: "#9f9f9f",
      chart3: "#7fa6cc",
      chart4: "#3fc07a",
      chartGrid: "#2a323e",
      chartAxis: "#a6b1bf",
      chartPrimarySeries: "#7fa6cc",
      chartInkSeries: "#cecece",
      chartSecondarySeries: "#9f9f9f",
      heatmapScale: ["#16202b", "#243d54", "#2e5d8a", "#7fa6cc"],
      contextEdge: "#626a73",
      dimmedEdge: "#222a34",
      focusedEdge: "#e9edf2",
      dimmedNode: "#2e3845",
      labelPillBg: "rgba(14, 18, 23, 0.88)",
      labelInk: "#e9edf2",
      hoverBg: "#161b22",
      hoverStroke: "#465261",
      hoverInk: "#e9edf2",
      focusRing: "#e9edf2",
    };
  }
  return {
    ground: "#f6f7f9",
    surface: "#ffffff",
    raised: "#edeff3",
    active: "#e0e4ea",
    border: "#e0e4ea",
    rule: "#e0e4ea",
    control: "#bcc4cf",
    text: "#141a22",
    muted: "#4c5766",
    faint: "#4c5766",
    accent: "#141a22",
    positive: "#247b50",
    warning: "#92400e",
    negative: "#c4242a",
    chart1: "#141a22",
    chart2: "#767570",
    chart3: "#1d5fbf",
    chart4: "#247b50",
    chartGrid: "#e0e4ea",
    chartAxis: "#4c5766",
    chartPrimarySeries: "#1d5fbf",
    chartInkSeries: "#141414",
    chartSecondarySeries: "#767570",
    heatmapScale: ["#eef1f4", "#b8cde6", "#3d73b5", "#1d5fbf"],
    contextEdge: "#8f969e",
    dimmedEdge: "#e4e7ec",
    focusedEdge: "#141a22",
    dimmedNode: "#d3d8df",
    labelPillBg: "rgba(246, 247, 249, 0.88)",
    labelInk: "#141a22",
    hoverBg: "#ffffff",
    hoverStroke: "#bcc4cf",
    hoverInk: "#141a22",
    focusRing: "#141a22",
  };
}

export const SECTOR_COLORS: Record<string, string> = {
  academia: "#2b6cb0",     // Cobalt slate
  industry: "#1f7a5c",     // Mineral teal
  government: "#b86b1b",   // Ochre amber
  nonprofit: "#a34857",    // Terracotta rose
  unknown: "#6e7681",      // Neutral slate
};

export const YEAR_COLORS: Record<number, string> = {
  2021: "#5c768d",         // Cool slate
  2022: "#3b7a8c",         // Deep verdigris
  2023: "#287d67",         // Mineral green
  2024: "#8f7526",         // Warm brass
  2025: "#c2593f",         // Vermilion clay
};

export const COMMUNITY_PALETTE: string[] = [
  "#2b6cb0", // Cobalt slate
  "#1f7a5c", // Mineral teal
  "#b86b1b", // Ochre amber
  "#a34857", // Terracotta rose
  "#3b7a8c", // Deep verdigris
  "#7a6f28", // Olive brass
  "#4d6b53", // Sage pine
  "#9c5338", // Sienna clay
  "#3d5a80", // Deep marine
  "#287d67", // Sea mineral
  "#8a5a44", // Umber
  "#5c768d", // Steel blue
];

export const PREDICATE_R_CODE: Record<RelationType, string> = {
  AUTHORED: "R1",
  AFFILIATED_WITH: "R2",
  PUBLISHED_IN: "R3",
  CITES: "R4",
  HAS_TOPIC: "R5",
  SUBTOPIC_OF: "R6",
  COAUTHORED_WITH: "R7",
  COLLABORATED_WITH: "R8",
  RESEARCHES_TOPIC: "R9",
  CONTRIBUTES_TO_TOPIC: "R10",
  USES_METHOD: "E1",
  ADDRESSES_TASK: "E2",
  USES_DATASET: "E3",
  APPLIED_TO: "E4",
  EVALUATED_ON: "E5",
  PART_OF: "E6",
  MEMBER_OF: "E7",
  RELATED_TO: "E8",
  COOCCURS_IN_PAPERS: "Ask",
  ASK_WALK: "Ask",
};

export function hashString(str: string): number {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

export function getCommunityColor(communityId: string | null | undefined): string {
  if (!communityId || communityId === "unassigned") {
    return "#6e7681";
  }
  // Extract trailing digits if formatted like community:00000 for deterministic cycling
  const match = communityId.match(/(\d+)$/);
  if (match) {
    const idx = parseInt(match[1], 10);
    return COMMUNITY_PALETTE[idx % COMMUNITY_PALETTE.length];
  }
  const idx = hashString(communityId) % COMMUNITY_PALETTE.length;
  return COMMUNITY_PALETTE[idx];
}

export function getNodeColor(node: GraphNode, mode: ViewMode, dark: boolean): string {
  if (mode === "researchers" && node.label === "Researcher") {
    return getCommunityColor(node.group);
  }
  if (mode === "organizations" && node.label === "Organization") {
    const sec = (node.sector || node.group || "unknown").toLowerCase();
    return SECTOR_COLORS[sec] || SECTOR_COLORS.unknown;
  }
  if (mode === "citations" && node.label === "Paper") {
    const yr = node.year || Number(node.group);
    return YEAR_COLORS[yr] || "#b86b1b";
  }
  return ENTITY_HEX[dark ? "dark" : "light"][node.label] || "#6e7681";
}

export function truncateCanvasLabel(label: string, maxChars = 36): string {
  if (!label) return "";
  const clean = label.trim();
  if (clean.length <= maxChars) return clean;
  return `${clean.slice(0, maxChars - 1).trimEnd()}…`;
}
