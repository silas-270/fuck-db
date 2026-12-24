// Fahrt Zug für Zug: Rechnen mit Uhrzeiten, solange noch getippt wird. Geprüft wird im Backend (smart/manual.py).

import type { Station } from "@/lib/types";

export type Step = {
  id: number;
  line: string;
  dep: string;
  to: Station | null;
  arr: string;
  delay: string;
};

export const COUNTS = 20;
const DAY = 24 * 60;

const minutes = (hm: string) => {
  const [h, m] = hm.split(":").map(Number);
  return h * 60 + m;
};

/** Verspätung am Ziel; null, solange noch etwas fehlt. `planned`: ursprünglich geplante Ankunft, falls anders. */
export function totalDelay(steps: Step[], planned: string): number | null {
  const last = steps[steps.length - 1];
  if (!last.arr || last.delay === "") return null;
  if (!planned) return Number(last.delay);
  // über Mitternacht: die nähere der beiden Richtungen
  let gap = minutes(last.arr) - minutes(planned);
  if (gap > DAY / 2) gap -= DAY;
  if (gap < -DAY / 2) gap += DAY;
  return Math.max(0, gap + Number(last.delay));
}

/** Alles ausgefüllt? Unterwegs darf die Verspätung fehlen, am Ziel nicht. */
export const complete = (start: Station | null, steps: Step[]) =>
  !!start &&
  steps.every((s) => s.line.trim() && s.dep && s.to && s.arr) &&
  steps[steps.length - 1].delay !== "";
