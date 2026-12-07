// Farbe mit Bedeutung: Schwere einer Verspätung, feste Farbe je Linie (wie auf einem Netzplan)

export function severity(min: number): { cls: string; label: string } {
  if (min >= 60) return { cls: "bg-sev-3 text-white border-sev-3", label: "über eine Stunde" };
  if (min >= 40) return { cls: "bg-sev-2/10 text-sev-2 border-sev-2", label: "über 40 Minuten" };
  return { cls: "bg-sev-1/10 text-sev-1 border-sev-1", label: "über 20 Minuten" };
}

// Gedämpfte, gut unterscheidbare Töne; dieselbe Linie hat immer dieselbe Farbe
const HUES = [255, 160, 305, 195, 345, 230, 145, 280];

export function lineColor(name: string): string {
  const key = name.replace(/\s+/g, "").toUpperCase();
  let h = 0;
  for (const ch of key) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return `oklch(0.5 0.13 ${HUES[h % HUES.length]})`;
}
