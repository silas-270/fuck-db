// Mock-Modus: statische Daten, kein Backend. Einschalten mit ?mock=1, ausschalten mit ?mock=0.
// Die Daten sind so gewählt, dass jeder Zustand jeder Komponente einmal sichtbar wird:
// alle drei Verspätungsstufen, mehrere Linien, beantragt/offen, leerer Monat, Strecken hin/zurück und
// einfach, Linienliste mit und ohne Treffer. Was sich gegenseitig ausschließt (Störung, leer, Fehler,
// langsam, Demo), schaltet das Mock-Feld unten links um.

import type { Connections, DelayCase, LineGroup, Profile, Station, Status, Watch } from "@/lib/types";
import { ApiError } from "@/lib/api";

const MOCK_KEY = "tracker.mock";
const SCENARIO_KEY = "tracker.mock.scenario";

export type Scenario = {
  stoerung: "aus" | "tracker" | "schnittstelle";
  leer: boolean;
  fehler: boolean;
  langsam: boolean;
  demo: boolean;
};

const DEFAULT: Scenario = { stoerung: "aus", leer: false, fehler: false, langsam: false, demo: false };

// ?mock=1 / ?mock=0 merkt sich der Browser
if (typeof window !== "undefined") {
  const p = new URLSearchParams(window.location.search).get("mock");
  if (p === "1") window.localStorage.setItem(MOCK_KEY, "1");
  if (p === "0") window.localStorage.removeItem(MOCK_KEY);
}

export function isMock(): boolean {
  return typeof window !== "undefined" && window.localStorage.getItem(MOCK_KEY) === "1";
}

export function getScenario(): Scenario {
  try {
    return { ...DEFAULT, ...JSON.parse(window.localStorage.getItem(SCENARIO_KEY) ?? "{}") };
  } catch {
    return DEFAULT;
  }
}

export function setScenario(s: Scenario) {
  window.localStorage.setItem(SCENARIO_KEY, JSON.stringify(s));
}

// ---------- Stammdaten ----------

const ST: Record<string, Station> = Object.fromEntries(
  (
    [
      ["8000096", "Stuttgart Hbf"],
      ["8000157", "Heilbronn Hbf"],
      ["8000295", "Osterburken"],
      ["8000141", "Tübingen Hbf"],
      ["8000314", "Reutlingen Hbf"],
      ["8000302", "Plochingen"],
      ["8000085", "Esslingen (Neckar)"],
      ["8000038", "Bietigheim-Bissingen"],
      ["8000235", "Ludwigsburg"],
      ["8004128", "Neckarsulm"],
      ["8003935", "Metzingen (Württ)"],
      ["8006024", "Murrhardt"],
      ["8000207", "Waiblingen"],
      ["8098096", "Stuttgart-Bad Cannstatt"],
    ] as const
  ).map(([eva, name]) => [eva, { eva, name }]),
);

// Wer mit wem direkt verbunden ist (beide Richtungen), und mit welchen Linien
const NET: { a: string; b: string; lines: string[]; oneWay?: boolean }[] = [
  { a: "8000096", b: "8000295", lines: ["MEX18", "RE8"] },
  { a: "8000096", b: "8000157", lines: ["MEX18", "RE8", "MEX12"] },
  { a: "8000096", b: "8000141", lines: ["MEX12", "RB12"] },
  { a: "8000096", b: "8000314", lines: ["MEX12"] },
  { a: "8000096", b: "8000235", lines: ["S4", "S5", "MEX18", "RE8"] },
  { a: "8000096", b: "8000085", lines: ["S1", "MEX16"] },
  { a: "8000157", b: "8004128", lines: ["S41", "RE8"] },
  // nur Richtung a -> b: zeigt beim Anlegen „kein direkter Nahverkehrszug“ für die Gegenrichtung
  { a: "8000096", b: "8006024", lines: ["MEX19"], oneWay: true },
];

const PROFILE: Profile = {
  first_name: "Erika",
  last_name: "Mustermann",
  street: "Musterstraße 1",
  zip: "70173",
  city: "Stuttgart",
  email: "erika@example.org",
  contract_number: "DT-0000-1234",
  iban: "DE02 •••• •••• •••• 1234",
  account_holder: "Erika Mustermann",
};

// ---------- Fälle relativ zu heute, damit „dieser Monat“ immer passt ----------

function dayOffset(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function monthOffset(months: number, day: number): string {
  const d = new Date();
  const t = new Date(d.getFullYear(), d.getMonth() + months, day, 12);
  return t.toISOString().slice(0, 10);
}

function iso(date: string, hm: string, plusMin = 0): string {
  const d = new Date(`${date}T${hm}:00+01:00`);
  d.setMinutes(d.getMinutes() + plusMin);
  return d.toISOString();
}

let nextId = 100;

function mkCase(date: string, dep: string, from: string, to: string, line: string, delay: number, claimed?: boolean): DelayCase {
  const travel = 55;
  return {
    id: nextId++,
    service_date: date,
    line,
    train_number: String(19000 + nextId),
    origin: ST[from].name,
    destination: ST[to].name,
    from_eva: from,
    from_name: ST[from].name,
    to_eva: to,
    to_name: ST[to].name,
    planned_dep: iso(date, dep),
    actual_dep: iso(date, dep, Math.round(delay / 2)),
    planned_arr: iso(date, dep, travel),
    actual_arr: iso(date, dep, travel + delay),
    max_delay_min: delay,
    max_delay_station: ST[to].name,
    arr_delay_min: delay,
    cause_codes: [],
    coupled: [],
    stops: [],
    claimed,
  };
}

const S = "8000096";
const O = "8000295";
const T = "8000141";
const H = "8000157";

// Zu prüfen: alle drei Schweregrade, verschiedene Linien, Hin- und Rückweg
let review: DelayCase[] = [
  mkCase(dayOffset(0), "07:12", S, O, "MEX18", 24),
  mkCase(dayOffset(-1), "17:48", O, S, "RE8", 47),
  mkCase(dayOffset(-1), "06:42", S, T, "MEX12", 83),
  mkCase(dayOffset(-3), "18:05", T, S, "RB12", 21),
];

// Bestätigt: dieser Monat offen, Vormonat schon beantragt, der Monat davor leer
const confirmed: DelayCase[] = [
  mkCase(monthOffset(0, 2), "07:12", S, O, "MEX18", 31),
  mkCase(monthOffset(0, 3), "17:48", O, S, "MEX18", 62),
  mkCase(monthOffset(0, 1), "06:42", S, H, "RE8", 44),
  mkCase(monthOffset(-1, 27), "07:12", S, O, "MEX18", 22, true),
  mkCase(monthOffset(-1, 14), "18:05", T, S, "MEX12", 105, true),
  mkCase(monthOffset(-1, 8), "06:42", S, T, "RB12", 39, true),
].filter((c) => c.service_date <= dayOffset(0));

let watches: Watch[] = [
  mkWatch(1, S, O, true, ["MEX18", "RE8"]),
  mkWatch(2, S, T, true, ["MEX12", "RB12"]),
  mkWatch(3, H, "8004128", false, ["S41", "RE8"]),
];

function mkWatch(id: number, from: string, to: string, both: boolean, lines: string[]): Watch {
  return {
    id,
    lines,
    from_name: ST[from].name,
    to_name: ST[to].name,
    from_eva: from,
    to_eva: to,
    both,
    stops: 6,
    open_runs: 2,
    created_at: dayOffset(-40),
  };
}

// ---------- „Server“ ----------

function linesBetween(from: string, to: string): string[] | null {
  for (const n of NET) {
    if (n.a === from && n.b === to) return n.lines;
    if (!n.oneWay && n.a === to && n.b === from) return n.lines;
  }
  return null;
}

function leg(from: string, to: string) {
  const lines = linesBetween(from, to) ?? [];
  const groups: LineGroup[] = lines.map((l) => ({ line_name: l, towards: [ST[to].name], times: [], trains: 4, coupled: [] }));
  return {
    from_eva: from,
    from_name: ST[from].name,
    to_eva: to,
    to_name: ST[to].name,
    lines: groups,
    excluded: [],
    stops: [],
    sample: "",
  };
}

function status(sc: Scenario): Status {
  const now = new Date();
  const ago = (min: number) => new Date(now.getTime() - min * 60_000).toISOString();
  const hb = (job: string, ok: string | null, err: string | null = null) => ({
    job,
    last_ok_at: ok,
    last_error: err ? "Zeitüberschreitung" : null,
    last_error_at: err,
  });
  return {
    now: now.toISOString(),
    demo: sc.demo,
    watches: sc.leer ? 0 : watches.length,
    open_runs: 3,
    review: sc.leer ? 0 : review.length,
    confirmed: confirmed.length,
    heartbeat: {
      tick: hb("tick", sc.stoerung === "tracker" ? ago(47) : ago(1)),
      source: sc.stoerung === "schnittstelle" ? hb("source", ago(23), ago(1)) : hb("source", ago(1)),
    },
  };
}

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function mockApi<T>(path: string, init: RequestInit, token: string | null): Promise<T> {
  const sc = getScenario();
  await wait(sc.langsam ? 1800 : 250);

  const url = new URL(path, "http://mock");
  const method = (init.method ?? "GET").toUpperCase();
  const route = `${method} ${url.pathname}`;

  // Login: jedes Passwort außer „falsch“
  if (!token) throw new ApiError(401, "Nicht angemeldet");
  try {
    if (atob(token).endsWith(":falsch")) throw new ApiError(401, "Benutzer oder Passwort falsch");
  } catch (e) {
    if (e instanceof ApiError) throw e;
  }

  const failing = sc.fehler && method === "GET" && url.pathname !== "/api/status" && url.pathname !== "/api/profile";
  if (failing) throw new ApiError(503, "Backend nicht erreichbar (Mock: Fehler eingeschaltet)");

  let m: RegExpMatchArray | null;

  if (route === "GET /api/status") return status(sc) as T;
  if (route === "GET /api/profile") return PROFILE as T;
  if (route === "GET /api/review") return (sc.leer ? [] : review) as T;

  if ((m = route.match(/^POST \/api\/review\/(\d+)\/(accept|reject)$/))) {
    const id = Number(m[1]);
    const c = review.find((x) => x.id === id);
    if (!c) throw new ApiError(404, "Fall nicht gefunden");
    review = review.filter((x) => x.id !== id);
    if (m[2] === "accept") confirmed.unshift({ ...c, claimed: false });
    return (m[2] === "accept" ? c : undefined) as T;
  }

  if (route === "GET /api/delays") {
    const month = url.searchParams.get("month") ?? dayOffset(0).slice(0, 7);
    const cases = sc.leer ? [] : confirmed.filter((c) => c.service_date.startsWith(month));
    cases.sort((a, b) => b.service_date.localeCompare(a.service_date));
    return { month, cases } as T;
  }

  if (route === "GET /api/watches") return (sc.leer ? [] : watches) as T;

  if (route === "POST /api/watches") {
    const b = JSON.parse(String(init.body)) as { from_eva: string; to_eva: string; direction: "both" | "fwd" | "back" };
    const [from, to] = b.direction === "back" ? [b.to_eva, b.from_eva] : [b.from_eva, b.to_eva];
    const lines = [...new Set([...(linesBetween(from, to) ?? []), ...(b.direction === "both" ? linesBetween(to, from) ?? [] : [])])];
    const id = Math.max(0, ...watches.map((w) => w.id)) + 1;
    watches = [...watches, mkWatch(id, from, to, b.direction === "both", lines)];
    return { id, watch_ids: [id] } as T;
  }

  if ((m = route.match(/^DELETE \/api\/watches\/(\d+)$/))) {
    watches = watches.filter((w) => w.id !== Number(m![1]));
    return undefined as T;
  }

  if (route === "GET /api/stations") {
    const q = (url.searchParams.get("q") ?? "").toLowerCase();
    return Object.values(ST).filter((s) => s.name.toLowerCase().includes(q)) as T;
  }

  if (route === "GET /api/connections") {
    const from = url.searchParams.get("from_eva")!;
    const to = url.searchParams.get("to_eva")!;
    const res: Connections = { fwd: leg(from, to), back: leg(to, from) };
    return res as T;
  }

  throw new ApiError(404, `Mock kennt ${route} nicht`);
}
