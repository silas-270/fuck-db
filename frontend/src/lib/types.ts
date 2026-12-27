// Formen der Backend-API (backend/src/tracker/repo.py, web/app.py)

export type CoupledPart = {
  line: string;
  train_number: string;
  destination?: string | null;
};

/** Bestätigte Reise im Monat */
export type DelayCase = {
  id: number;
  service_date: string;
  line: string;
  train_number: string;
  origin: string;
  destination: string;
  from_eva: string;
  from_name: string;
  to_eva: string;
  to_name: string;
  planned_dep: string | null;
  actual_dep: string | null;
  planned_arr: string | null;
  actual_arr: string | null;
  /** echte Ankunft am Ziel, Minuten zu spät: maßgeblich für den Antrag */
  arr_delay_min: number | null;
  cause_codes: string[];
  /** gemeldete Ursachen, für die die Bahn meist nicht zahlt (Teil A Nr. 8.2.6) */
  exclusion_hints: string[];
  coupled: CoupledPart[];
  /** genutzte Züge der Reise; null oder leer: einzelner Zug von früher */
  legs: JourneyLeg[] | null;
};

export type Heartbeat = {
  job: string;
  last_ok_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
};

export type Status = {
  now: string;
  demo: boolean;
  watches: number;
  open_runs: number;
  review: number;
  confirmed: number;
  /** vergangene Monate, deren Antrag auf den Nutzer wartet (Rechnung fehlt oder bereit), älteste zuerst */
  pending_claims: { month: string; phase: "beleg_fehlt" | "bereit" }[];
  heartbeat: Record<string, Heartbeat>;
};

export type Watch = {
  id: number;
  lines: string[];
  from_name: string;
  to_name: string;
  from_eva: string;
  to_eva: string;
  both: boolean;
  stops: number;
  open_runs: number;
  created_at: string;
};

/** Start, Umstiege, Ziel; `lines` je Abschnitt. Ein Vorschlag (aus früheren Strecken) hat noch keine id. */
export type RouteIdea = { stops: Station[]; both: boolean; lines: string[][] };
export type SavedRoute = RouteIdea & { id: number };
export type Routes = { routes: SavedRoute[]; suggestions: RouteIdea[] };

export type Station = { eva: string; name: string };

/** Eine Verbindung vom Start bis zum Ziel, die gerade unterwegs ist */
export type LiveTrip = {
  id: string;
  planned_dep: string;
  /** Sind noch mehrere Wege möglich: die früheste */
  planned_arr: string;
  /** Zug, in dem man auf dieser Verbindung gerade sitzt; am Umstieg der davor und der danach */
  trains: { line: string; cancelled: boolean }[];
  /** voraussichtliche Verspätung am Ziel; null = noch nicht bekannt */
  delay_min: number | null;
  /** wie weit die Verbindung ist, 0 bis 1 */
  progress: number;
  /** alle Züge der Verbindung, `until`: wo sie auf dem Weg enden (0 bis 1). Sind noch mehrere Wege möglich:
      die des frühesten. Fehlt bei Fahrten, die vor dieser Angabe gespeichert wurden. */
  segments?: { line: string; cancelled: boolean; until: number }[];
  /** Vor dem Einchecken ist noch etwas offen (LiveTripDetail.questions) */
  ask: boolean;
  /** Schon abgefahren, aber ein späterer Zug war genauso früh da: steht hinten */
  minor: boolean;
};

/** Vergangene Verbindung, die 20 min oder mehr zu spät gewesen sein kann */
export type PastTrip = Pick<
  LiveTrip,
  "id" | "planned_dep" | "planned_arr" | "trains" | "delay_min" | "minor"
>;

/** Antwort aufs Einchecken. Ist die Fahrt schon vorbei und alles klar, gleich das Ergebnis. */
export type CheckedIn = {
  checkin: Checkin | null;
  result: { delay_min: number; counts: boolean } | null;
};

/** Eingecheckte Fahrt: unterwegs, am Ziel mit offener Frage, oder eingetragen und noch nicht gesehen.
    Unter 20 min am Ziel verschwindet sie von selbst. */
export type Checkin = {
  id: number;
  from: Station;
  to: Station;
  trip: LiveTrip;
  state: "active" | "ask" | "done";
  /** bei "ask": womit man angekommen sein kann, je die ganze Zugkette (so steht sie dann im Antrag) */
  arrivals: { id: string; lines: string[]; actual_arr: string }[];
};

/** Was die App nicht selbst wissen kann. Eine Antwort kann weitere Fragen eröffnen; ids sind je Fahrt eindeutig. */
export type Question = {
  id: string;
  text: string;
  /** kleine Zeile unter der Frage */
  note?: string;
  options: {
    id: string;
    label: string;
    lines: string[];
    /** Ankunft am Ziel, wenn sie von der Antwort abhängt */
    planned_arr?: string;
    next?: Question[];
  }[];
};

export type LiveTripDetail = {
  trip: LiveTrip;
  from: Station;
  to: Station;
  questions: Question[];
};

export type LineGroup = {
  line_name: string;
  towards: string[];
  times: string[];
  trains: number;
  coupled: string[];
};

export type Leg = {
  from_eva: string;
  from_name: string;
  to_eva: string;
  to_name: string;
  lines: LineGroup[];
  excluded: string[];
  stops: Station[];
  sample: string;
};

export type Direction = "both" | "fwd" | "back";
export type Connections = Partial<Record<"fwd" | "back", Leg>>;

export type Profile = {
  first_name: string;
  last_name: string;
  street: string;
  zip: string;
  city: string;
  email: string;
  contract_number: string;
  iban: string;
  account_holder: string;
};

export type MonthDelays = { month: string; cases: DelayCase[] };

export type Receipt = {
  month: string;
  price_cents: number;
  filename: string;
  content_type: string;
  size: number;
  uploaded_at: string;
};

export type ClaimPhase =
  | "sammeln"
  | "obergrenze"
  | "beleg_fehlt"
  | "bereit"
  | "verfallen"
  | "verjaehrt"
  | "gesendet";

/** Anspruch eines Monats (backend/src/tracker/claim.py) */
export type Claim = {
  month: string;
  phase: ClaimPhase;
  cases: number;
  skipped: { id: number; reason: string }[];
  total_min: number;
  units: number;
  unit_min: number;
  rate_cents: number;
  raw_cents: number;
  payable_cents: number;
  cap_cents: number;
  bagatelle_cents: number;
  due: boolean;
  cap_reached: boolean;
  min_for_due: number | null;
  min_for_cap: number;
  /** beleg = laut Rechnung; sonst Prognose aus der letzten Rechnung (vormonat) oder dem regulären Preis */
  price: {
    cents: number;
    source: "beleg" | "vormonat" | "regulaer";
    from_month: string | null;
  };
  receipt: Receipt | null;
  sendable_from: string;
  expires: string;
  prepared: { reason: "cap" | "month_end"; at: string } | null;
  sent_at: string | null;
};

type Train = {
  run_id: number;
  line: string;
  train_number: string;
  from_name: string;
  to_name: string;
  planned_dep: string;
  planned_arr: string;
};
export type PlannedLeg = Train & { cancelled: boolean };
/** Genutzter Zug einer Reise (backend/src/tracker/smart/journeys.py) */
export type JourneyLeg = Train & {
  actual_dep: string | null;
  actual_arr: string | null;
  arr_delay_min: number | null;
  /** derselbe Zug wie der Abschnitt davor: sitzen bleiben */
  through: boolean;
};

/** Verspätete Reise über eine ganze Route: ein Fall, gezählt am Ziel */
export type Journey = {
  id: string;
  from_name: string;
  to_name: string;
  /** Ziel der Route; weicht von to_name ab, wenn die Reise vorher endete */
  goal: string;
  planned_dep: string;
  planned_arr: string;
  actual_arr: string;
  /** echte Ankunft am Ziel gegenüber der geplanten Verbindung */
  arr_delay_min: number;
  planned: PlannedLeg[];
  legs: JourneyLeg[];
  /** Nicht die wahrscheinlichste Reise dieser Abfahrt, aber möglich: was dafür passiert sein muss */
  hint: JourneyHint | null;
  /** gewählte Züge dieser Reise, Ausgangspunkt fürs Ändern */
  choice: {
    planned: (number | null)[];
    actual: (number | null)[];
    end: number | null;
  };
};

export type JourneyHint =
  | "missed"
  | "waited"
  | "later"
  | "cancelled"
  | "part"
  | "feeder"
  | "single";

export type TrainOption = {
  run_id: number;
  line: string;
  train_number: string;
  planned_dep: string;
  planned_arr: string;
  arr_delay_min?: number | null;
};

/** Reise mit geänderten Zügen; planned/actual: gewählte Fahrt je Abschnitt, end: Abschnitt des Ausstiegs */
export type JourneyEdit = {
  journey: Journey;
  start: number;
  starts: { start: number; name: string }[];
  end: number;
  ends: { end: number; name: string; arr_delay_min: number }[];
  planned: number[];
  actual: number[];
  legs: {
    from_name: string;
    to_name: string;
    planned: TrainOption[];
    actual: TrainOption[];
  }[];
};

/** Früher einzeln bestätigte Züge, die zu einer Reise mit Umstieg gehören */
export type Correction = { journey: Journey; replaces: DelayCase[] };

export type Me = { id: number; name: string; is_admin: boolean };

export type Invite = {
  id: number;
  note: string;
  created_at: string;
  expires_at: string;
};
export type NewInvite = Invite & { url: string };
