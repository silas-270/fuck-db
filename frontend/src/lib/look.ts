// Farbe mit Bedeutung: Schwere einer Verspätung, feste Farbe je Linie (wie auf einem Netzplan)

export function severity(min: number): {
  cls: string;
  text: string;
  label: string;
} {
  if (min >= 60)
    return {
      cls: "bg-sev-3 text-sev-foreground",
      text: "text-sev-3",
      label: "über eine Stunde",
    };
  if (min >= 40)
    return {
      cls: "bg-sev-2 text-sev-foreground",
      text: "text-sev-2",
      label: "über 40 Minuten",
    };
  return {
    cls: "bg-sev-1 text-sev-foreground",
    text: "text-sev-1",
    label: "über 20 Minuten",
  };
}

// Gut unterscheidbare Töne; dieselbe Linie hat immer dieselbe Farbe
const HUES = [255, 160, 305, 195, 345, 230, 145, 280];

// Linien, die auf einer Verbindung zusammen vorkommen: von Hand verteilt, sonst träfe der Zufall denselben Ton.
// Kein Rot, Orange, Gelb: Die gehören der Verspätung.
const FIXED: Record<string, number> = {
  MEX12: 262,
  MEX18: 305,
  RE200: 190,
  RE9: 145,
  RE75: 350,
  RE96: 230,
};

export function lineColor(name: string): string {
  const key = name.replace(/\s+/g, "").toUpperCase();
  if (key in FIXED) return `oklch(0.52 0.14 ${FIXED[key]})`;
  let h = 0;
  for (const ch of key) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return `oklch(0.52 0.14 ${HUES[h % HUES.length]})`;
}
