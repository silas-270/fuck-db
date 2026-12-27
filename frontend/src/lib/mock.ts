// Mock-Modus: statische Daten, kein Backend. Einschalten mit ?mock=1, ausschalten mit ?mock=0.
// Die Daten sind so gewählt, dass jeder Zustand jeder Komponente einmal sichtbar wird:
// alle drei Verspätungsstufen, mehrere Linien, beantragt/offen, leerer Monat, Strecken hin/zurück und
// einfach, Linienliste mit und ohne Treffer. Was sich gegenseitig ausschließt (Störung, leer, Fehler,
// langsam, Demo), schaltet das Mock-Feld unten links um.

import type {
  Checkin,
  Claim,
  Connections,
  Correction,
  DelayCase,
  Invite,
  Journey,
  JourneyEdit,
  JourneyLeg,
  LineGroup,
  LiveTrip,
  LiveTripDetail,
  PastTrip,
  Question,
  Receipt,
  RouteIdea,
  SavedRoute,
  Station,
  Status,
  Watch,
} from "@/lib/types";
import { ApiError } from "@/lib/api";
import { monthLabel } from "@/lib/format";
import type { TripsContent } from "@/lib/trips-pdf";

const MOCK_KEY = "tracker.mock";
const SCENARIO_KEY = "tracker.mock.scenario";

export type Scenario = {
  stoerung: "aus" | "tracker" | "schnittstelle";
  leer: boolean;
  fehler: boolean;
  langsam: boolean;
  demo: boolean;
};

const DEFAULT: Scenario = {
  stoerung: "aus",
  leer: false,
  fehler: false,
  langsam: false,
  demo: false,
};

// ?mock=1 / ?mock=0 merkt sich der Browser
if (typeof window !== "undefined") {
  const p = new URLSearchParams(window.location.search).get("mock");
  if (p === "1") window.localStorage.setItem(MOCK_KEY, "1");
  if (p === "0") window.localStorage.removeItem(MOCK_KEY);
}

export function isMock(): boolean {
  return (
    typeof window !== "undefined" &&
    window.localStorage.getItem(MOCK_KEY) === "1"
  );
}

export function getScenario(): Scenario {
  try {
    return {
      ...DEFAULT,
      ...JSON.parse(window.localStorage.getItem(SCENARIO_KEY) ?? "{}"),
    };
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
      ["8006331", "Wendlingen (Neckar)"],
      ["8000170", "Ulm Hbf"],
      ["8000249", "Memmingen"],
      ["8000261", "München Hbf"],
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
  { a: "8000141", b: "8000314", lines: ["MEX12", "RB12"] },
  { a: "8000157", b: "8004128", lines: ["S41", "RE8"] },
  { a: "8000314", b: "8006331", lines: ["MEX12", "MEX18"] },
  { a: "8006331", b: "8000170", lines: ["RE200"] },
  { a: "8000170", b: "8000261", lines: ["RE9"] },
  { a: "8000170", b: "8000249", lines: ["RE75"] },
  { a: "8000249", b: "8000261", lines: ["RE96"] },
  // nur Richtung a -> b: zeigt beim Anlegen „kein direkter Nahverkehrszug“ für die Gegenrichtung
  { a: "8000096", b: "8006024", lines: ["MEX19"], oneWay: true },
];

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

function mkCase(
  date: string,
  dep: string,
  from: string,
  to: string,
  line: string,
  delay: number,
  hints: string[] = [],
): DelayCase {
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
    arr_delay_min: delay,
    cause_codes: hints,
    exclusion_hints: hints,
    coupled: [],
    legs: null,
  };
}

const S = "8000096";
const O = "8000295";
const T = "8000141";
const H = "8000157";

/** Reise: je Abschnitt Ziel, Linie, geplante und genutzte Abfahrt; 40 min je Zug */
function mkJourney(
  date: string,
  from: string,
  legs: [to: string, line: string, plan: string, real: string][],
  late: number,
  hint: Journey["hint"] = null,
): Journey {
  const RIDE = 40;
  let at = from;
  const trains = legs.map(([to, line, plan, real], i) => {
    const t = {
      run_id: nextId++,
      line,
      train_number: String(19000 + nextId),
      from_name: ST[at].name,
      to_name: ST[to].name,
    };
    at = to;
    const last = i === legs.length - 1;
    const missed = plan !== real;
    const own = last && !missed ? late : last ? 0 : 12;
    const planned = {
      ...t,
      planned_dep: iso(date, plan),
      planned_arr: iso(date, plan, RIDE),
      cancelled: false,
    };
    const leg: JourneyLeg = {
      ...t,
      planned_dep: iso(date, real),
      planned_arr: iso(date, real, RIDE),
      actual_dep: iso(date, real),
      actual_arr: iso(date, real, RIDE + own),
      arr_delay_min: own,
      through: false,
    };
    return { planned, leg };
  });
  const end = trains[trains.length - 1];
  return {
    id: `1.${nextId++}`,
    from_name: ST[from].name,
    to_name: ST[at].name,
    goal: ST[at].name,
    planned_dep: trains[0].planned.planned_dep,
    planned_arr: end.planned.planned_arr,
    actual_arr: end.leg.actual_arr!,
    arr_delay_min: late,
    planned: trains.map((t) => t.planned),
    legs: trains.map((t) => t.leg),
    hint,
    choice: { planned: [], actual: [], end: null },
  };
}

// Zu prüfen: alle drei Schweregrade, mit und ohne Umstieg, Hin- und Rückweg
let review: Journey[] = [
  mkJourney(dayOffset(0), S, [[H, "RE8", "08:52", "09:52"]], 60, "missed"),
  mkJourney(dayOffset(0), S, [[T, "MEX12", "06:42", "06:42"]], 22, "waited"),
  mkJourney(dayOffset(0), S, [[O, "MEX18", "07:12", "07:12"]], 24),
  mkJourney(dayOffset(-1), O, [[S, "RE8", "17:48", "17:48"]], 47),
  mkJourney(dayOffset(-1), S, [[T, "MEX12", "06:42", "06:42"]], 83),
  mkJourney(
    dayOffset(-3),
    T,
    [
      [S, "RB12", "18:05", "18:05"],
      [H, "RE8", "18:52", "19:52"],
    ],
    60,
  ),
];

/** ✓: die Reise als Eintrag im Monat */
function confirmedFrom(j: Journey): DelayCase {
  const eva = (name: string) =>
    Object.values(ST).find((s) => s.name === name)!.eva;
  return {
    id: nextId++,
    service_date: j.planned_dep.slice(0, 10),
    line: j.legs[0].line,
    train_number: j.legs[0].train_number,
    origin: j.from_name,
    destination: j.to_name,
    from_eva: eva(j.from_name),
    from_name: j.from_name,
    to_eva: eva(j.to_name),
    to_name: j.to_name,
    planned_dep: j.planned_dep,
    actual_dep: j.legs[0].actual_dep,
    planned_arr: j.planned_arr,
    actual_arr: j.actual_arr,
    arr_delay_min: j.arr_delay_min,
    cause_codes: [],
    exclusion_hints: [],
    coupled: [],
    legs: j.legs,
  };
}

/** Ändern: im Mock gibt es je Abschnitt den geplanten und den genutzten Zug zur Wahl */
function editFor(
  j: Journey,
  choice: { planned?: (number | null)[]; end?: number | null },
): JourneyEdit {
  const legs = j.legs.map((l, i) => {
    const plan = { ...j.planned[i], run_id: l.run_id * 10 };
    const same = plan.planned_dep === l.planned_dep;
    return { l, options: same ? [l] : [plan, l] };
  });
  const planned = legs.map(
    (x, i) => choice.planned?.[i] ?? x.options[0].run_id,
  );
  const ends = legs.map((x, i) => {
    const plan = x.options.find((o) => o.run_id === planned[i]) ?? x.l;
    const ms = Date.parse(x.l.actual_arr!) - Date.parse(plan.planned_arr);
    return {
      end: i,
      name: x.l.to_name,
      arr_delay_min: Math.round(ms / 60_000),
    };
  });
  const end = choice.end ?? legs.length - 1;
  return {
    journey: {
      ...j,
      to_name: ends[end].name,
      arr_delay_min: ends[end].arr_delay_min,
      legs: j.legs.slice(0, end + 1),
    },
    start: 0,
    starts: [{ start: 0, name: j.from_name }],
    end,
    ends,
    planned,
    actual: j.legs.map((l) => l.run_id),
    legs: legs.map((x) => ({
      from_name: x.l.from_name,
      to_name: x.l.to_name,
      planned: x.options.map((o) => ({ ...o, arr_delay_min: null })),
      actual: [x.l],
    })),
  };
}

// Bestätigt: dieser Monat knapp unter der Auszahlungsgrenze (✓ in der Prüfliste schiebt ihn drüber),
// Vormonat mit Anspruch, aber ohne Rechnung; der Monat davor bleibt unter 4 € (verfallen)
let confirmed: DelayCase[] = [
  mkCase(monthOffset(0, 2), "07:12", S, O, "MEX18", 31),
  mkCase(monthOffset(0, 3), "17:48", O, S, "MEX18", 62),
  mkCase(monthOffset(0, 1), "06:42", S, H, "RE8", 44),
  mkCase(monthOffset(-1, 27), "07:12", S, O, "MEX18", 22),
  mkCase(monthOffset(-1, 14), "18:05", T, S, "MEX12", 105),
  mkCase(monthOffset(-1, 8), "06:42", S, T, "RB12", 39),
  mkCase(monthOffset(-1, 9), "06:42", S, T, "RB12", 58),
  mkCase(monthOffset(-1, 10), "17:48", O, S, "RE8", 71),
  mkCase(monthOffset(-2, 5), "07:12", S, O, "MEX18", 47),
].filter((c) => c.service_date <= dayOffset(0));

// Früher einzeln bestätigt, gehört aber zu einer Reise mit Umstieg
let corrections: Correction[] = confirmed.slice(0, 1).map((c) => ({
  replaces: [c],
  journey: mkJourney(
    c.service_date,
    S,
    [
      [O, "MEX18", "07:12", "07:12"],
      [H, "RE8", "08:00", "09:00"],
    ],
    60,
  ),
}));

// ---------- Antrag (Regeln wie backend/src/tracker/claim.py) ----------

const RATE = 150;
const UNIT = 60;
const BAGATELLE = 400;
const REGULAR: [string, number][] = [
  ["2025-01", 5800],
  ["2026-01", 6300],
  ["2027-01", 6680],
];

const receipts = new Map<string, Receipt & { blob: Blob }>();
// Vor-Vormonat hat eine Rechnung: Vormonat und dieser Monat rechnen mit ihrem Preis als Prognose
receipts.set(monthOffset(-2, 1).slice(0, 7), {
  month: monthOffset(-2, 1).slice(0, 7),
  price_cents: 6300,
  filename: "Rechnung-Deutschlandticket.pdf",
  content_type: "application/pdf",
  size: 48_213,
  uploaded_at: new Date().toISOString(),
  blob: new Blob(["%PDF-1.4 Mock-Rechnung"], { type: "application/pdf" }),
});

function receiptInfo(month: string): Receipt | null {
  const r = receipts.get(month);
  if (!r) return null;
  const {
    month: m,
    price_cents,
    filename,
    content_type,
    size,
    uploaded_at,
  } = r;
  return { month: m, price_cents, filename, content_type, size, uploaded_at };
}

function nextMonth(m: string): string {
  const [y, mo] = m.split("-").map(Number);
  return mo === 12 ? `${y + 1}-01` : `${y}-${String(mo + 1).padStart(2, "0")}`;
}

function priceFor(month: string): Claim["price"] {
  const r = receipts.get(month);
  if (r) return { cents: r.price_cents, source: "beleg", from_month: month };
  const earlier = [...receipts.keys()].filter((m) => m < month).sort();
  if (earlier.length) {
    const m = earlier[earlier.length - 1];
    return {
      cents: receipts.get(m)!.price_cents,
      source: "vormonat",
      from_month: m,
    };
  }
  const reg = [...REGULAR].reverse().find(([m]) => m <= month) ?? REGULAR[0];
  return { cents: reg[1], source: "regulaer", from_month: null };
}

const sent = new Map<string, string>(); // Monat -> verschickt am

/** Vergangene Monate, deren Antrag wartet, älteste zuerst */
function pendingClaims(sc: Scenario): Status["pending_claims"] {
  const now = dayOffset(0).slice(0, 7);
  const months = [...new Set(confirmed.map((c) => c.service_date.slice(0, 7)))];
  return months
    .filter((m) => m < now)
    .sort()
    .map((m) => ({ month: m, phase: claimFor(m, sc).claim.phase }))
    .filter(
      (p): p is Status["pending_claims"][number] =>
        p.phase === "beleg_fehlt" || p.phase === "bereit",
    );
}

function claimFor(
  month: string,
  sc: Scenario,
): { claim: Claim; counted: DelayCase[] } {
  const cases = sc.leer
    ? []
    : confirmed.filter((c) => c.service_date.startsWith(month));
  const counted: DelayCase[] = [];
  const skipped: Claim["skipped"] = [];
  for (const c of [...cases].sort((a, b) =>
    (a.planned_dep ?? "").localeCompare(b.planned_dep ?? ""),
  )) {
    if ((c.arr_delay_min ?? 0) < 20)
      skipped.push({
        id: c.id,
        reason: `Ankunft in ${c.to_name} unter 20 min zu spät`,
      });
    else counted.push(c);
  }
  const price = priceFor(month);
  const total = counted.reduce((n, c) => n + (c.arr_delay_min ?? 0), 0);
  const units = Math.floor(total / UNIT);
  const cap = Math.floor((price.cents * 25) / 100);
  const raw = units * RATE;
  const payable = Math.min(raw, cap);
  const due = payable > BAGATELLE;
  const capReached = raw >= cap;
  const sendable = `${nextMonth(month)}-01`;
  const today = dayOffset(0);
  const phase: Claim["phase"] = sent.has(month)
    ? "gesendet"
    : today < sendable
      ? capReached
        ? "obergrenze"
        : "sammeln"
      : !due
        ? "verfallen"
        : price.source !== "beleg"
          ? "beleg_fehlt"
          : "bereit";
  const prepared = (today < sendable ? capReached : due)
    ? {
        reason: today < sendable ? ("cap" as const) : ("month_end" as const),
        at: new Date().toISOString(),
      }
    : null;
  const [y, mo] = sendable.split("-").map(Number);
  return {
    counted,
    claim: {
      month,
      phase,
      cases: counted.length,
      skipped,
      total_min: total,
      units,
      unit_min: UNIT,
      rate_cents: RATE,
      raw_cents: raw,
      payable_cents: payable,
      cap_cents: cap,
      bagatelle_cents: BAGATELLE,
      due,
      cap_reached: capReached,
      min_for_due:
        cap > BAGATELLE ? (Math.floor(BAGATELLE / RATE) + 1) * UNIT : null,
      min_for_cap: Math.ceil(cap / RATE) * UNIT,
      price,
      receipt: receiptInfo(month),
      sendable_from: sendable,
      expires: `${y + 1}-${String(mo).padStart(2, "0")}-01`,
      prepared,
      sent_at: sent.get(month) ?? null,
    },
  };
}

const eur = (c: number) =>
  new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" }).format(
    c / 100,
  );

/** Antrag mit Platzhaltern wie /api/claim/package (Profil setzt der Browser ein) */
function draftFor(month: string, sc: Scenario) {
  const { claim: c, counted } = claimFor(month, sc);
  const p = {
    contract_number: "{{contract_number}}",
    account_holder: "{{holder}}",
    iban: "{{iban}}",
    first_name: "{{first_name}}",
    last_name: "{{last_name}}",
  };
  const hm = (s: string | null) =>
    s
      ? new Date(s).toLocaleTimeString("de-DE", {
          hour: "2-digit",
          minute: "2-digit",
          timeZone: "Europe/Berlin",
        })
      : "–";
  const appendix: TripsContent = {
    title: `Verspätete Fahrten im ${monthLabel(month)}`,
    facts: [
      ["Name", `${p.first_name} ${p.last_name}`],
      ["Ticket", `Deutschland-Ticket, Vertragsnummer ${p.contract_number}`],
    ],
    rows: counted.map((k) => ({
      date: new Date(k.service_date).toLocaleDateString("de-DE", {
        weekday: "short",
        day: "2-digit",
        month: "2-digit",
      }),
      route: `${k.from_name} – ${k.to_name}`,
      planned: hm(k.planned_arr),
      actual: hm(k.actual_arr),
      delay: `${k.arr_delay_min} min`,
      details: [`Zug: ${hm(k.planned_dep)} ${k.line} (${k.train_number})`],
    })),
    total: `${c.total_min} min`,
    sums: [["Beantragte Entschädigung", eur(c.payable_cents)]],
    source: null,
    quote: "Beispieldaten aus dem Mock-Modus",
    quote_source: "",
  };
  const r = receipts.get(month);
  return {
    to: "EUAntragFGR@deutschebahn.com",
    subject: `Fahrgastrechte: EU-Antragsformular – Deutschland-Ticket ${p.contract_number}, ${month}`,
    attachments: [
      { kind: "form", name: `EU-Antragsformular-${month}.pdf` },
      { kind: "appendix", name: `Fahrten-${month}.pdf` },
      { kind: "receipt", name: r?.filename ?? null },
    ],
    appendix,
    body: [
      "Sehr geehrte Damen und Herren,",
      "",
      `im ${monthLabel(month)} bin ich mit meinem Deutschland-Ticket (Vertragsnummer ${p.contract_number}) ${c.cases}-mal mindestens 20 Minuten zu spät am Ziel angekommen, zusammen ${c.total_min} Minuten. Dafür beantrage ich eine Entschädigung von ${eur(c.payable_cents)}.`,
      "",
      "Mit freundlichen Grüßen",
      `${p.first_name} ${p.last_name}`,
    ].join("\n"),
  };
}

/** Dateien im Mock: die Rechnung aus dem Speicher; ein ausgefülltes Formular gibt es nur echt */
export function mockFileUrl(path: string): string {
  let m: RegExpMatchArray | null;
  if ((m = path.match(/^\/api\/receipts\/(\d{4}-\d{2})\/file$/))) {
    const r = receipts.get(m[1]);
    if (!r) throw new ApiError(404, "Keine Rechnung für diesen Monat");
    return URL.createObjectURL(r.blob);
  }
  throw new ApiError(
    404,
    "Im Mock-Modus gibt es das ausgefüllte EU-Formular nicht",
  );
}

let routes: SavedRoute[] = [
  // Reutlingen – München: direkt ab Ulm und über Memmingen
  { id: 4, ...mkRoute(["8000314", "8006331", "8000170", "8000261"], true) },
  {
    id: 5,
    ...mkRoute(["8000314", "8006331", "8000170", "8000249", "8000261"], true),
  },
  { id: 1, ...mkRoute([S, O], true) },
  { id: 2, ...mkRoute([T, S, H], true) },
  { id: 3, ...mkRoute([T, "8000314", S, H], true) },
];
let suggestions: RouteIdea[] = [mkRoute([S, H, "8004128"], false)];

function mkRoute(evas: string[], both: boolean): RouteIdea {
  return {
    stops: evas.map((e) => ST[e]),
    both,
    lines: evas.slice(1).map((b, i) => linesBetween(evas[i], b) ?? []),
  };
}

/** Strecken hinter Routen und Vorschlägen, jede einmal */
function watches(): Watch[] {
  const out = new Map<string, Watch>();
  for (const r of [...routes, ...suggestions])
    r.lines.forEach((lines, i) => {
      const [a, b] = [r.stops[i].eva, r.stops[i + 1].eva];
      const key = [a, b].sort().join();
      if (!out.has(key))
        out.set(key, mkWatch(out.size + 1, a, b, r.both, lines));
    });
  return [...out.values()];
}

function mkWatch(
  id: number,
  from: string,
  to: string,
  both: boolean,
  lines: string[],
): Watch {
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

const MIN = 60_000;

/** Wege von `from` nach `to`, in Fahrtrichtung */
function waysBetween(from: string, to: string) {
  return routes.flatMap((r) => {
    const [a, b] = [r.stops[0].eva, r.stops[r.stops.length - 1].eva];
    if (a === from && b === to) return [{ stops: r.stops, lines: r.lines }];
    if (r.both && a === to && b === from)
      return [{ stops: [...r.stops].reverse(), lines: [...r.lines].reverse() }];
    return [];
  });
}

/** Eine Verbindung mit Abfahrt `dep`. Die Stunde entscheidet, welcher Fall sie zeigt: Umstieg, Ausfall, normal. */
function liveTrip(from: string, to: string, dep: number): LiveTripDetail | null {
  const ways = waysBetween(from, to);
  if (!ways.length) return null;
  const now = Date.now();
  const hour = Math.floor(dep / (60 * MIN));
  const way = ways[hour % ways.length];
  const n = way.lines.length;
  const arrOf = (w: typeof way) =>
    dep + ([0, 85, 130, 220, 206][w.lines.length] ?? 240) * MIN;
  const arr = arrOf(way);
  const progress = Math.min(1, Math.max(0, (now - dep) / (arr - dep)));
  const lineOf = (lines: string[]) => lines[hour % lines.length] ?? "RE";
  const cancelled = hour % 4 === 2;
  const change = hour % 4 === 1 && n > 1 && progress > 0 && progress < 1;
  const k = change // am Umstieg: der Zug danach
    ? Math.min(n - 1, Math.max(1, Math.round(progress * n)))
    : Math.min(n - 1, Math.floor(progress * n));
  const trains = (change ? [k - 1, k] : [k]).map((i) => ({
    line: lineOf(way.lines[i]),
    cancelled,
  }));

  // Solange man noch auf dem gemeinsamen Stück ist, sind beide Wege möglich
  let fork = 0;
  while (ways.every((w) => w.stops[fork + 1]?.eva === way.stops[fork + 1]?.eva) && fork < n) fork++;
  const open = ways.length > 1 && k < fork;
  const questions: Question[] = !open
    ? []
    : [
        {
          id: "weg",
          text: `Wie weiter ab ${way.stops[fork].name.replace(/ Hbf$/, "")}?`,
          options: ways.map((w, i) => {
            const via = w.stops.slice(fork + 1, -1).map((s) => s.name);
            return {
              id: String(i),
              label: via.length ? `über ${via.join(", ")}` : "direkt",
              lines: w.lines.slice(fork).map(lineOf),
              planned_arr: new Date(arrOf(w)).toISOString(),
            };
          }),
        },
      ];
  return {
    from: ST[from],
    to: ST[to],
    questions,
    trip: {
      id: `${from}-${to}-${dep}`,
      planned_dep: new Date(dep).toISOString(),
      planned_arr: new Date(open ? Math.min(...ways.map(arrOf)) : arr).toISOString(),
      trains,
      delay_min: progress > 0 ? [0, 24, 63, 6][hour % 4] : null,
      progress,
      segments: way.lines.map((l, i) => ({
        line: lineOf(l),
        cancelled: cancelled && i === k,
        until: (i + 1) / n,
      })),
      ask: questions.length > 0,
      minor: false,
    },
  };
}

// Eingecheckte Fahrten überstehen im Mock das Neuladen der Seite
const CHECKIN_KEY = "tracker.mock.checkins";
const loadCheckins = (): Checkin[] =>
  JSON.parse(window.localStorage.getItem(CHECKIN_KEY) ?? "[]");
const saveCheckins = (cs: Checkin[]) =>
  window.localStorage.setItem(CHECKIN_KEY, JSON.stringify(cs));

const dayIn = (ms: number) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Berlin" }).format(ms);
const later = (iso: string, min: number) =>
  new Date(Date.parse(iso) + min * MIN).toISOString();

/** Am Ziel: ab 20 min in den Monat, darunter ist die Fahrt vergessen (null) */
function arrive(
  c: Checkin,
  delay: number,
  line: string,
  legs: JourneyLeg[] | null = null,
): Checkin | null {
  if (delay < 20) return null;
  const { planned_dep, planned_arr } = c.trip;
  confirmed = [
    {
      id: nextId++,
      service_date: planned_dep.slice(0, 10),
      line,
      train_number: String(19000 + nextId),
      origin: c.from.name,
      destination: c.to.name,
      from_eva: c.from.eva,
      from_name: c.from.name,
      to_eva: c.to.eva,
      to_name: c.to.name,
      planned_dep,
      actual_dep: planned_dep,
      planned_arr,
      actual_arr: later(planned_arr, delay),
      arr_delay_min: delay,
      cause_codes: [],
      exclusion_hints: [],
      coupled: [],
      legs,
    },
    ...confirmed,
  ];
  return { ...c, state: "done", arrivals: [], trip: { ...c.trip, delay_min: delay } };
}

/** Züge bis zum Ziel, je Abschnitt einer */
const chainOf = (c: Checkin) =>
  waysBetween(c.from.eva, c.to.eva)[0]?.lines.map((l) => l[0] ?? "RE") ?? ["RE"];
const lastLine = (c: Checkin) => chainOf(c).at(-1)!;

/** Anschluss verpasst oder Zug ausgefallen: Die App weiß nicht, womit man angekommen ist */
function askArrival(c: Checkin): Checkin {
  return {
    ...c,
    state: "ask",
    arrivals: [6, 60].map((min) => ({
      id: String(min),
      lines: chainOf(c),
      actual_arr: later(c.trip.planned_arr, min),
    })),
  };
}

/** Mock-Feld: die laufende Fahrt sofort ans Ziel bringen */
export function mockArrival(how: "puenktlich" | "verspaetet" | "unklar") {
  saveCheckins(
    loadCheckins().flatMap((c) =>
      c.state !== "active"
        ? [c]
        : how === "unklar"
          ? [askArrival(c)]
          : (arrive(c, how === "verspaetet" ? 24 : 3, lastLine(c)) ?? []),
    ),
  );
}

function checkins(): Checkin[] {
  const cs = loadCheckins().flatMap((c) => {
    if (c.state !== "active") return [c];
    const now = liveTrip(c.from.eva, c.to.eva, Date.parse(c.trip.planned_dep));
    if (!now) return [];
    const trip = { ...now.trip, planned_arr: c.trip.planned_arr };
    const delay = trip.delay_min ?? 0;
    if (Date.now() < Date.parse(later(trip.planned_arr, delay)))
      return [{ ...c, trip }];
    if (trip.trains.some((x) => x.cancelled)) return [askArrival({ ...c, trip })];
    return arrive({ ...c, trip }, delay, lastLine(c)) ?? [];
  });
  saveCheckins(cs);
  return cs;
}

/** Verbindungen, die gerade unterwegs sind: jede Stunde eine, von 10 min vor Abfahrt bis 30 min nach Ankunft */
function live(from: string, to: string): LiveTrip[] {
  const now = Date.now();
  const out: LiveTrip[] = [];
  for (let back = 6; back >= -1; back--) {
    const d = new Date(now);
    // Hin und zurück fahren nicht zur selben Minute
    d.setHours(d.getHours() - back, from < to ? 20 : 42, 0, 0);
    const trip = liveTrip(from, to, d.getTime())?.trip;
    if (
      trip &&
      Date.parse(trip.planned_dep) <= now + 10 * MIN &&
      Date.parse(trip.planned_arr) >= now - 30 * MIN
    )
      out.push(trip);
  }
  return out;
}

/** Suche: jede dritte Stunde des Tages eine Verspätung, dazwischen etwas, das nur vielleicht so war */
function past(from: string, to: string, day: string): PastTrip[] {
  const taken = confirmed.map((c) => c.planned_dep);
  return waysBetween(from, to).flatMap((way, w) =>
    [6, 9, 12, 15, 18].flatMap((hour, i) => {
      const dep = iso(day, `${String(hour).padStart(2, "0")}:${from < to ? 20 : 42}`);
      const planned_arr = later(dep, 200 + w * 30);
      if (Date.parse(planned_arr) > Date.now() || (i + w) % 2) return [];
      const planned_dep = new Date(dep).toISOString();
      if (taken.includes(planned_dep)) return [];
      return {
        id: `past_${from}_${to}_${Date.parse(dep)}_${w}`,
        planned_dep,
        planned_arr,
        trains: way.lines.map((l, k) => ({
          line: l[0] ?? "RE",
          cancelled: hour === 12 && k === 1,
        })),
        delay_min: hour === 18 ? null : 24 + hour * 3,
        minor: hour === 18,
      };
    }),
  );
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
  const groups: LineGroup[] = lines.map((l) => ({
    line_name: l,
    towards: [ST[to].name],
    times: [],
    trains: 4,
    coupled: [],
  }));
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
  const ago = (min: number) =>
    new Date(now.getTime() - min * 60_000).toISOString();
  const hb = (job: string, ok: string | null, err: string | null = null) => ({
    job,
    last_ok_at: ok,
    last_error: err ? "Zeitüberschreitung" : null,
    last_error_at: err,
  });
  return {
    now: now.toISOString(),
    demo: sc.demo,
    watches: sc.leer ? 0 : watches().length,
    open_runs: 3,
    review: sc.leer ? 0 : review.filter((j) => !j.hint).length,
    confirmed: confirmed.length,
    pending_claims: pendingClaims(sc),
    heartbeat: {
      tick: hb("tick", sc.stoerung === "tracker" ? ago(47) : ago(1)),
      source:
        sc.stoerung === "schnittstelle"
          ? hb("source", ago(23), ago(1))
          : hb("source", ago(1)),
    },
  };
}

let invites: Invite[] = [];
let mockProfile: {
  ciphertext: string;
  recovery_wrap: string;
  keys: { credential_id: string; wrap: string }[];
  updated_at: string;
} | null = null;

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function mockApi<T>(
  path: string,
  init: RequestInit,
  token: string | null,
): Promise<T> {
  const sc = getScenario();
  await wait(sc.langsam ? 1800 : 250);

  const url = new URL(path, "http://mock");
  const method = (init.method ?? "GET").toUpperCase();
  const route = `${method} ${url.pathname}`;
  let m: RegExpMatchArray | null;

  // Login: Im Mock reicht ein Klick auf „Mit Passkey anmelden“
  if (route === "POST /api/auth/invite")
    return { note: "Max", expires_at: dayOffset(7) } as T;
  if (!token) throw new ApiError(401, "Nicht angemeldet");
  if (route === "GET /api/me")
    return { id: 1, name: "Mock-Admin", is_admin: true } as T;
  if (route === "POST /api/auth/logout" || route === "DELETE /api/me")
    return undefined as T;
  if (route === "GET /api/invites") return invites as T;
  // Profil: Im Mock speichert der „Server“ die Chiffretexte im Speicher, die Krypto läuft echt
  if (route === "GET /api/profile")
    return { profile: mockProfile, credentials: ["bW9jaw"] } as T;
  if (route === "GET /api/profile/legacy")
    throw new ApiError(404, "Kein altes Profil");
  if (route === "PUT /api/profile") {
    const b = JSON.parse(String(init.body));
    mockProfile = {
      ciphertext: b.ciphertext,
      recovery_wrap: b.recovery_wrap,
      keys: b.keys,
      updated_at: dayOffset(0),
    };
    return undefined as T;
  }
  if (route === "PUT /api/profile/data" && mockProfile) {
    mockProfile = {
      ...mockProfile,
      ciphertext: JSON.parse(String(init.body)).ciphertext,
    };
    return undefined as T;
  }
  if (route === "DELETE /api/profile") {
    mockProfile = null;
    return undefined as T;
  }
  if (route === "POST /api/invites") {
    const note = JSON.parse(String(init.body ?? "{}")).note ?? "";
    const inv = {
      id: invites.length + 1,
      note,
      created_at: dayOffset(0),
      expires_at: dayOffset(7),
    };
    invites = [inv, ...invites];
    return {
      ...inv,
      url: `${window.location.origin}/einladung/#mock-${inv.id}`,
    } as T;
  }
  if ((m = route.match(/^DELETE \/api\/invites\/(\d+)$/))) {
    invites = invites.filter((i) => i.id !== Number(m![1]));
    return undefined as T;
  }

  const failing =
    sc.fehler &&
    method === "GET" &&
    url.pathname !== "/api/status" &&
    url.pathname !== "/api/profile";
  if (failing)
    throw new ApiError(
      503,
      "Backend nicht erreichbar (Mock: Fehler eingeschaltet)",
    );

  if (route === "GET /api/status") return status(sc) as T;
  if (route === "GET /api/review") return (sc.leer ? [] : review) as T;

  // KI-Knopf: je Klick höchstens drei, bis nichts mehr übrig ist (Leerzustand)
  if (route === "GET /api/review/recommend") {
    const month = url.searchParams.get("month") ?? dayOffset(0).slice(0, 7);
    return review
      .filter((j) => !j.hint && j.planned_dep.startsWith(month))
      .slice(0, 3) as T;
  }

  if (route === "POST /api/review/accept-many") {
    const { ids } = JSON.parse(String(init.body)) as { ids: string[] };
    const chosen = review.filter((j) => ids.includes(j.id));
    review = review.filter((j) => !chosen.includes(j));
    confirmed = [...chosen.map(confirmedFrom), ...confirmed];
    return undefined as T;
  }

  if (route === "GET /api/corrections")
    return (sc.leer ? [] : corrections) as T;

  if (route === "POST /api/corrections") {
    const b = JSON.parse(String(init.body)) as { id: string; accept: boolean };
    const c = corrections.find((x) => x.journey.id === b.id);
    if (!c) throw new ApiError(404, "Schon erledigt");
    corrections = corrections.filter((x) => x !== c);
    if (b.accept)
      confirmed = [
        confirmedFrom(c.journey),
        ...confirmed.filter((x) => !c.replaces.includes(x)),
      ];
    return undefined as T;
  }

  if ((m = route.match(/^POST \/api\/review\/(edit|accept|reject)$/))) {
    const b = JSON.parse(String(init.body)) as {
      id: string;
      planned?: (number | null)[];
      end?: number | null;
    };
    const j = review.find((x) => x.id === b.id);
    if (!j) throw new ApiError(404, "Diese Reise ist schon erledigt");
    if (m[1] === "edit") return editFor(j, b) as T;
    review = review.filter((x) => x !== j);
    if (m[1] === "reject") return undefined as T;
    const done = b.planned ? editFor(j, b).journey : j;
    confirmed.unshift(confirmedFrom(done));
    return { month: j.planned_dep.slice(0, 7) } as T;
  }

  if (route === "GET /api/delays") {
    const month = url.searchParams.get("month") ?? dayOffset(0).slice(0, 7);
    const cases = sc.leer
      ? []
      : confirmed.filter((c) => c.service_date.startsWith(month));
    cases.sort((a, b) => b.service_date.localeCompare(a.service_date));
    return { month, cases } as T;
  }

  if ((m = route.match(/^DELETE \/api\/delays\/(\d+)$/))) {
    confirmed = confirmed.filter((c) => c.id !== Number(m![1]));
    return undefined as T;
  }

  if (route === "GET /api/claim") {
    const month = url.searchParams.get("month") ?? dayOffset(0).slice(0, 7);
    return claimFor(month, sc).claim as T;
  }

  if (route === "GET /api/claim/package") {
    const month = url.searchParams.get("month") ?? dayOffset(0).slice(0, 7);
    if (!claimFor(month, sc).claim.prepared)
      throw new ApiError(
        404,
        "Für diesen Monat ist noch kein Antrag vorbereitet",
      );
    const d = draftFor(month, sc);
    const r = receipts.get(month);
    return {
      month,
      to: d.to,
      subject: d.subject,
      body: d.body,
      form: { name: `EU-Antragsformular-${month}.pdf`, fields: {} },
      appendix: { name: `Fahrten-${month}.pdf`, content: d.appendix },
      receipt: r ? { name: r.filename, sha256: "0".repeat(64) } : null,
      placeholders: [],
    } as T;
  }
  if (route === "POST /api/claim/send") {
    const at = new Date().toISOString();
    sent.set((JSON.parse(init.body as string) as { month: string }).month, at);
    return { sent_at: at } as T;
  }

  if ((m = route.match(/^PUT \/api\/receipts\/(\d{4}-\d{2})$/))) {
    const body = init.body as Blob;
    const r = {
      month: m[1],
      price_cents: Number(url.searchParams.get("price_cents")),
      filename: url.searchParams.get("filename") ?? "Rechnung.pdf",
      content_type: body.type,
      size: body.size,
      uploaded_at: new Date().toISOString(),
      blob: body,
    };
    receipts.set(m[1], r);
    return r as T;
  }

  if ((m = route.match(/^POST \/api\/receipts\/(\d{4}-\d{2})\/price$/))) {
    const r = receipts.get(m[1]);
    if (!r)
      throw new ApiError(
        404,
        "Für diesen Monat ist keine Rechnung hochgeladen",
      );
    r.price_cents = (
      JSON.parse(String(init.body)) as { price_cents: number }
    ).price_cents;
    return r as T;
  }

  if (route === "GET /api/live")
    return live(
      url.searchParams.get("from") ?? "",
      url.searchParams.get("to") ?? "",
    ) as T;

  if (route === "GET /api/past")
    return past(
      url.searchParams.get("from") ?? "",
      url.searchParams.get("to") ?? "",
      url.searchParams.get("day") ?? "",
    ) as T;

  if (route === "POST /api/manual") {
    const b = JSON.parse(String(init.body)) as {
      day: string;
      start: string;
      steps: { line: string; dep: string; to: string; arr: string; delay_min: number | null }[];
      planned_arr: string | null;
      checkin: number | null;
    };
    const last = b.steps[b.steps.length - 1];
    const planned_arr = iso(b.day, b.planned_arr ?? last.arr);
    const at = later(iso(b.day, last.arr), last.delay_min ?? 0);
    const delay = Math.round((Date.parse(at) - Date.parse(planned_arr)) / MIN);
    if (/^IC/i.test(last.line))
      throw new ApiError(
        422,
        `${last.line}: Im Fernverkehr gilt das Deutschlandticket nicht`,
      );
    let here = ST[b.start];
    const legs = b.steps.map((s, i) => {
      const leg: JourneyLeg = {
        run_id: -(i + 1),
        line: s.line,
        train_number: "",
        from_name: here.name,
        to_name: ST[s.to].name,
        planned_dep: iso(b.day, s.dep),
        planned_arr: iso(b.day, s.arr),
        actual_dep: null,
        actual_arr: later(iso(b.day, s.arr), s.delay_min ?? 0),
        arr_delay_min: s.delay_min,
        through: false,
      };
      here = ST[s.to];
      return leg;
    });
    const trip = {
      id: "",
      planned_dep: iso(b.day, b.steps[0].dep),
      planned_arr,
      trains: [],
      delay_min: delay,
      progress: 1,
      ask: false,
      minor: false,
    };
    arrive(
      { id: 0, from: ST[b.start], to: here, trip, state: "active", arrivals: [] },
      delay,
      last.line,
      legs,
    );
    saveCheckins(loadCheckins().filter((c) => c.id !== b.checkin));
    return { delay_min: delay, month: b.day.slice(0, 7) } as T;
  }

  if (route === "GET /api/checkins") return checkins() as T;
  if (route === "POST /api/checkins") {
    const b = JSON.parse(String(init.body)) as {
      trip: string;
      answers: Record<string, string>;
    };
    if (b.trip.startsWith("past_")) {
      const [, a, z, at] = b.trip.split("_");
      const t = past(a, z, dayIn(Number(at))).find((x) => x.id === b.trip);
      if (!t) throw new ApiError(404, "Diese Fahrt gibt es nicht mehr");
      const c: Checkin = {
        id: Date.now(),
        from: ST[a],
        to: ST[z],
        trip: { ...t, progress: 1, ask: false },
        state: "active",
        arrivals: [],
      };
      if (t.delay_min === null || t.trains.some((x) => x.cancelled)) {
        const asked = askArrival(c);
        saveCheckins([...loadCheckins(), asked]);
        return { checkin: asked, result: null } as T;
      }
      arrive(c, t.delay_min, lastLine(c));
      return {
        checkin: null,
        result: { delay_min: t.delay_min, counts: true },
      } as T;
    }
    const [from, to, dep] = b.trip.split("-");
    const d = liveTrip(from, to, Number(dep));
    if (!d) throw new ApiError(404, "Diese Fahrt gibt es nicht mehr");
    const way = d.questions[0]?.options.find((o) => o.id === b.answers.weg);
    const planned_arr = way?.planned_arr ?? d.trip.planned_arr;
    const c: Checkin = {
      id: Date.now(),
      from: d.from,
      to: d.to,
      trip: { ...d.trip, planned_arr },
      state: "active",
      arrivals: [],
    };
    const clash = loadCheckins().some(
      (x) =>
        x.state === "active" &&
        x.trip.planned_dep < c.trip.planned_arr &&
        c.trip.planned_dep < x.trip.planned_arr,
    );
    if (clash) throw new ApiError(409, "Für diese Zeit läuft schon eine Fahrt");
    saveCheckins([...loadCheckins(), c]);
    return { checkin: c, result: null } as T;
  }
  if ((m = route.match(/^DELETE \/api\/checkins\/(\d+)$/))) {
    saveCheckins(loadCheckins().filter((c) => c.id !== Number(m![1])));
    return undefined as T;
  }
  if ((m = route.match(/^POST \/api\/checkins\/(\d+)\/arrival$/))) {
    const id = Number(m[1]);
    const { arrival } = JSON.parse(String(init.body)) as { arrival: string };
    const c = loadCheckins().find((x) => x.id === id);
    const a = c?.arrivals.find((x) => x.id === arrival);
    if (!c || !a) throw new ApiError(404, "Diese Fahrt ist schon erledigt");
    const delay = Math.round(
      (Date.parse(a.actual_arr) - Date.parse(c.trip.planned_arr)) / MIN,
    );
    arrive(c, delay, lastLine(c));
    saveCheckins(loadCheckins().filter((x) => x.id !== id));
    return { delay_min: delay, counts: delay >= 20 } as T;
  }

  if (route === "GET /api/live/trip") {
    const [from, to, dep] = (url.searchParams.get("id") ?? "").split("-");
    const trip = liveTrip(from, to, Number(dep));
    if (!trip) throw new ApiError(404, "Diese Fahrt gibt es nicht mehr");
    return trip as T;
  }

  if (route === "GET /api/watches") return (sc.leer ? [] : watches()) as T;

  if (route === "GET /api/routes")
    return (
      sc.leer ? { routes: [], suggestions: [] } : { routes, suggestions }
    ) as T;

  if (route === "POST /api/routes" || route === "POST /api/routes/dismiss") {
    const b = JSON.parse(String(init.body)) as {
      stops: string[];
      both: boolean;
    };
    suggestions = suggestions.filter(
      (x) => x.stops.map((y) => y.eva).join() !== b.stops.join(),
    );
    if (url.pathname.endsWith("/dismiss")) return undefined as T;
    const id = Math.max(0, ...routes.map((r) => r.id)) + 1;
    routes = [...routes, { id, ...mkRoute(b.stops, b.both) }];
    return { id } as T;
  }

  if ((m = route.match(/^DELETE \/api\/routes\/(\d+)$/))) {
    routes = routes.filter((r) => r.id !== Number(m![1]));
    return undefined as T;
  }

  if (route === "GET /api/stations") {
    const q = (url.searchParams.get("q") ?? "").toLowerCase();
    return Object.values(ST).filter((s) =>
      s.name.toLowerCase().includes(q),
    ) as T;
  }

  if (route === "GET /api/connections") {
    const from = url.searchParams.get("from_eva")!;
    const to = url.searchParams.get("to_eva")!;
    const res: Connections = { fwd: leg(from, to), back: leg(to, from) };
    return res as T;
  }

  throw new ApiError(404, `Mock kennt ${route} nicht`);
}
