// Farbe mit Bedeutung: Schwere einer Verspätung, feste Farbe je Linie (wie auf einem Netzplan)

export function severity(min: number): { text: string; bg: string; label: string } {
  if (min >= 60) return { text: "text-sev-3", bg: "bg-sev-3/12", label: "über eine Stunde" };
  if (min >= 40) return { text: "text-sev-2", bg: "bg-sev-2/12", label: "über 40 Minuten" };
  return { text: "text-sev-1", bg: "bg-sev-1/15", label: "über 20 Minuten" };
}

// Gedämpfte, gut unterscheidbare Töne; dieselbe Linie hat immer dieselbe Farbe
const HUES = [255, 160, 305, 195, 345, 230, 145, 280];

export function lineColor(name: string): string {
  const key = name.replace(/\s+/g, "").toUpperCase();
  let h = 0;
  for (const ch of key) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return `oklch(0.55 0.13 ${HUES[h % HUES.length]})`;
}
