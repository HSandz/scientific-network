/** Sorting and CSV export of an answer's result tables. */
import type { StepTable, TableColumn } from "./askModel";
import { formatCell } from "./askModel";

export type SortState = { key: string; dir: "ascending" | "descending" } | null;

const numberOf = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : typeof v === "string" ? parseFloat(v) : NaN;
  return Number.isFinite(n) ? n : null;
};

/** Row positions in display order. Empty cells stay last in either direction. */
export function sortedOrder(table: StepTable, sort: SortState): number[] {
  const order = table.rows.map((_, i) => i);
  const column = sort && table.columns.find((c) => c.key === sort.key);
  if (!sort || !column) return order;
  const sign = sort.dir === "ascending" ? 1 : -1;
  const valueOf = (i: number): number | string | null => {
    const raw = table.rows[i][column.key];
    if (raw == null || raw === "") return null;
    return column.numeric ? numberOf(raw) : formatCell(raw, "text");
  };
  return order.sort((a, b) => {
    const x = valueOf(a);
    const y = valueOf(b);
    if (x == null || y == null) return x == null && y == null ? a - b : x == null ? 1 : -1;
    const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
    return c ? c * sign : a - b;
  });
}

/** A spreadsheet must not run a cell as a formula, whatever a title begins with. */
function csvCell(v: unknown): string {
  let s = v == null ? "" : String(v);
  if (typeof v === "string" && /^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

const asFraction = (c: TableColumn) => c.format === "pct" || c.format === "pp";

/** Numbers are exported unrounded; shares and changes in share as fractions, as the header says. */
export function tableCsv(table: StepTable, order: number[]): string {
  const context = table.rows.some((r) => r._context);
  const header = [...table.columns.map((c) => (asFraction(c) ? `${c.label} (fraction)` : c.label)), ...(context ? ["Part of the answer"] : [])];
  const lines = order.map((i) => {
    const row = table.rows[i];
    const cells = table.columns.map((c) => (typeof row[c.key] === "number" ? row[c.key] : row[c.key] == null ? "" : formatCell(row[c.key], c.format)));
    return [...cells, ...(context ? [row._context ? "no" : "yes"] : [])].map(csvCell).join(",");
  });
  return [header.map(csvCell).join(","), ...lines].join("\r\n") + "\r\n";
}
