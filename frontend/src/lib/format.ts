// Zeiten kommen vom Backend als ISO mit Offset (Europe/Berlin); angezeigt wird die Ortszeit dort.

const TZ = "Europe/Berlin";

const hmFmt = new Intl.DateTimeFormat("de-DE", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: TZ,
});
const dateFmt = new Intl.DateTimeFormat("de-DE", {
  weekday: "short",
  day: "2-digit",
  month: "2-digit",
  timeZone: TZ,
});
const dtFmt = new Intl.DateTimeFormat("de-DE", {
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: TZ,
});
const monthFmt = new Intl.DateTimeFormat("de-DE", {
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});

export const hm = (s?: string | null) => (s ? hmFmt.format(new Date(s)) : "–");
export const dateTime = (s?: string | null) =>
  s ? dtFmt.format(new Date(s)) : "–";

/** "2026-12-07" -> "Mo 07.12." */
export const serviceDate = (d: string) =>
  dateFmt.format(new Date(`${d}T12:00:00Z`)).replace("., ", " ");

/** Heute in Berlin als "2026-12-07" */
export const today = () =>
  new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(new Date());

export function shiftDay(d: string, by: number): string {
  const x = new Date(`${d}T12:00:00Z`);
  x.setUTCDate(x.getUTCDate() + by);
  return x.toISOString().slice(0, 10);
}

/** "Heute", "Gestern", sonst wie serviceDate */
export const dayLabel = (d: string, now: string) =>
  d === now ? "Heute" : d === shiftDay(now, -1) ? "Gestern" : serviceDate(d);

/** "2026-12" -> "Dezember 2026" */
export const monthLabel = (m: string) =>
  monthFmt.format(new Date(`${m}-01T00:00:00Z`));

export function shiftMonth(m: string, by: number): string {
  const [y, mo] = m.split("-").map(Number);
  const d = new Date(Date.UTC(y, mo - 1 + by, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

export function currentMonth(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    timeZone: TZ,
  }).format(new Date());
  return parts.slice(0, 7);
}

/** Minuten seit `iso`, relativ zu `now` (Tracker-Uhr) */
export function minutesSince(
  iso: string | null | undefined,
  now: string,
): number | null {
  if (!iso) return null;
  return Math.round(
    (new Date(now).getTime() - new Date(iso).getTime()) / 60000,
  );
}

const euroFmt = new Intl.NumberFormat("de-DE", {
  style: "currency",
  currency: "EUR",
});

/** 1575 -> "15,75 €" */
export const euro = (cents: number) => euroFmt.format(cents / 100);

/** "2027-01-01" -> "1. Januar" */
export const dayMonth = (d: string) =>
  new Intl.DateTimeFormat("de-DE", {
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  }).format(new Date(`${d}T12:00:00Z`));

/** 75 -> "1 h 15 min", 40 -> "40 min" */
export function duration(min: number): string {
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (!h) return `${m} min`;
  return m ? `${h} h ${m} min` : `${h} h`;
}
