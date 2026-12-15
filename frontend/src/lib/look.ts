// Farbe mit Bedeutung: Schwere einer Verspätung, feste Farbe je Linie (wie auf einem Netzplan)

export function severity(min: number): {
  cls: string;
  text: string;
  label: string;
} {
  if (min >= 60)
    return {
      cls: "bg-sev-3 text-white",
      text: "text-sev-3",
      label: "über eine Stunde",
    };
  if (min >= 40)
    return {
      cls: "bg-sev-2/12 text-sev-2",
      text: "text-sev-2",
      label: "über 40 Minuten",
    };
  return {
    cls: "bg-sev-1/12 text-sev-1",
    text: "text-sev-1",
    label: "über 20 Minuten",
  };
}

// Gut unterscheidbare Töne; dieselbe Linie hat immer dieselbe Farbe
const HUES = [255, 160, 305, 195, 345, 230, 145, 280];

export function lineColor(name: string): string {
  const key = name.replace(/\s+/g, "").toUpperCase();
  let h = 0;
  for (const ch of key) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return `oklch(0.52 0.14 ${HUES[h % HUES.length]})`;
}
