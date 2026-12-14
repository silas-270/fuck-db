// Streckenverlauf über Transitous (MOTIS 2, offen, CORS erlaubt).
// Je Strecke einmal abrufen und im Browser speichern: der Verlauf ändert sich praktisch nie.

const BASE = "https://api.transitous.org/api";
const CACHE_PREFIX = "tracker.shape.v1:";

export type LatLon = [number, number];
export type Shape = { points: LatLon[]; lines: string[] };

async function getJson<T>(path: string, query: Record<string, string>): Promise<T> {
  const res = await fetch(`${BASE}${path}?${new URLSearchParams(query)}`);
  if (!res.ok) throw new Error(`Transitous ${res.status}`);
  return res.json() as Promise<T>;
}

type GeocodeHit = { name: string; lat: number; lon: number; country?: string };

async function locate(name: string): Promise<LatLon> {
  const hits = await getJson<GeocodeHit[]>("/v1/geocode", { text: name, type: "STOP" });
  const hit = hits.find((h) => h.country === "DE") ?? hits[0];
  if (!hit) throw new Error(`Bahnhof nicht gefunden: ${name}`);
  return [hit.lat, hit.lon];
}

type PlanLeg = {
  mode: string;
  routeShortName?: string;
  legGeometry: { points: string; precision?: number };
};
type Plan = { itineraries: { transfers: number; legs: PlanLeg[] }[] };

/** Google-Polyline dekodieren (MOTIS liefert die Genauigkeit mit). */
export function decodePolyline(s: string, precision = 6): LatLon[] {
  const f = 10 ** precision;
  const out: LatLon[] = [];
  let i = 0;
  let lat = 0;
  let lon = 0;
  while (i < s.length) {
    for (let k = 0; k < 2; k++) {
      let shift = 0;
      let res = 0;
      let b: number;
      do {
        b = s.charCodeAt(i++) - 63;
        res |= (b & 0x1f) << shift;
        shift += 5;
      } while (b >= 0x20);
      const d = res & 1 ? ~(res >> 1) : res >> 1;
      if (k === 0) lat += d;
      else lon += d;
    }
    out.push([lat / f, lon / f]);
  }
  return out;
}

/** Nächster Werktag, 9 Uhr: dann fährt auch auf Nebenstrecken etwas. */
function sampleTime(): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  while (d.getDay() === 0 || d.getDay() === 6) d.setDate(d.getDate() + 1);
  d.setHours(9, 0, 0, 0);
  return d.toISOString();
}

async function plan(from: LatLon, to: LatLon, modes: string): Promise<Shape | null> {
  const p = await getJson<Plan>("/v5/plan", {
    fromPlace: from.join(","),
    toPlace: to.join(","),
    time: sampleTime(),
    transitModes: modes,
  });
  const its = p.itineraries
    .map((it) => ({ ...it, legs: it.legs.filter((l) => l.mode !== "WALK") }))
    .filter((it) => it.legs.length > 0)
    .sort((a, b) => a.transfers - b.transfers);
  const best = its[0];
  if (!best) return null;
  return {
    points: best.legs.flatMap((l) => decodePolyline(l.legGeometry.points, l.legGeometry.precision ?? 6)),
    lines: best.legs.map((l) => l.routeShortName ?? l.mode),
  };
}

export async function fetchShape(fromName: string, toName: string): Promise<Shape | null> {
  const key = `${CACHE_PREFIX}${fromName}|${toName}`;
  const cached = localStorage.getItem(key);
  if (cached) return JSON.parse(cached) as Shape;

  const [from, to] = await Promise.all([locate(fromName), locate(toName)]);
  const shape =
    (await plan(from, to, "REGIONAL_FAST_RAIL,REGIONAL_RAIL,SUBURBAN")) ?? (await plan(from, to, "RAIL"));
  if (shape) localStorage.setItem(key, JSON.stringify(shape));
  return shape;
}
