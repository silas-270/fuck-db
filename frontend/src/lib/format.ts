// Zeiten kommen vom Backend als ISO mit Offset (Europe/Berlin); angezeigt wird die Ortszeit dort.

const TZ = "Europe/Berlin";

const hmFmt = new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: TZ });
const dateFmt = new Intl.DateTimeFormat("de-DE", {
  weekday: "short",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  timeZone: TZ,
});
const dtFmt = new Intl.DateTimeFormat("de-DE", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: TZ,
});
const monthFmt = new Intl.DateTimeFormat("de-DE", { month: "long", year: "numeric", timeZone: "UTC" });

export const hm = (s?: string | null) => (s ? hmFmt.format(new Date(s)) : "–");
export const dateTime = (s?: string | null) => (s ? dtFmt.format(new Date(s)) : "–");

/** "2026-12-07" -> "Mo., 07.12.2026" */
export const serviceDate = (d: string) => dateFmt.format(new Date(`${d}T12:00:00Z`));

/** "2026-12" -> "Dezember 2026" */
export const monthLabel = (m: string) => monthFmt.format(new Date(`${m}-01T00:00:00Z`));

export function shiftMonth(m: string, by: number): string {
  const [y, mo] = m.split("-").map(Number);
  const d = new Date(Date.UTC(y, mo - 1 + by, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

export function currentMonth(): string {
  const parts = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", timeZone: TZ }).format(
    new Date(),
  );
  return parts.slice(0, 7);
}

/** Minuten seit `iso`, relativ zu `now` (Tracker-Uhr) */
export function minutesSince(iso: string | null | undefined, now: string): number | null {
  if (!iso) return null;
  return Math.round((new Date(now).getTime() - new Date(iso).getTime()) / 60000);
}
