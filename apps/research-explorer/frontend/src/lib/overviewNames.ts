/** Greedy names for a small picture: no name covers another name or a dot. */
export interface NameSubject {
  id: string;
  name: string;
  label: string;
  papers: number;
  x: number;
  y: number;
  r: number;
}
export interface PlacedName {
  text: string;
  left: number;
  top: number;
  width: number;
}
export const NAME_HEIGHT = 17;
const LENGTHS = [28, 18, 12];

const cut = (text: string, limit: number) => (text.length > limit ? `${text.slice(0, limit - 1).trimEnd()}…` : text);

export function placeNames(
  subjects: NameSubject[],
  width: number,
  height: number,
  measure: (text: string, strong: boolean) => number,
): Map<string, PlacedName> {
  type Box = [number, number, number, number];
  const taken: Box[] = subjects.map((s) => [s.x - s.r, s.y - s.r, s.x + s.r, s.y + s.r]);
  const free = (b: Box) =>
    b[0] >= 2 && b[2] <= width - 2 && b[1] >= 0 && b[3] <= height &&
    !taken.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
  const placed = new Map<string, PlacedName>();
  // Methods first, then by paper count, so the most used subjects are always named.
  const order = [...subjects].sort(
    (a, b) => Number(b.label === "Method") - Number(a.label === "Method") || b.papers - a.papers || a.id.localeCompare(b.id),
  );
  for (const s of order) {
    for (const limit of LENGTHS) {
      const text = cut(s.name, limit);
      const w = measure(text, s.label === "Method") + 4;
      const gap = s.r + 4;
      const middle = s.y - NAME_HEIGHT / 2;
      const spots: Array<[number, number]> = [
        [s.x + gap, middle],
        [s.x - gap - w, middle],
        [s.x - w / 2, s.y - gap - NAME_HEIGHT],
        [s.x - w / 2, s.y + gap],
        [s.x + s.r, s.y - s.r - NAME_HEIGHT],
        [s.x - s.r - w, s.y + s.r],
      ];
      const spot = spots.find(([left, top]) => free([left, top, left + w, top + NAME_HEIGHT]));
      if (!spot) continue;
      taken.push([spot[0], spot[1], spot[0] + w, spot[1] + NAME_HEIGHT]);
      placed.set(s.id, { text, left: spot[0], top: spot[1], width: w });
      break;
    }
  }
  return placed;
}
