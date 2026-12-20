// Formen der Backend-API (backend/src/tracker/repo.py, web/app.py)

export type StopTime = {
  planned: string;
  actual: string | null;
  delay_min: number | null;
  type: "REAL" | "FORECAST" | "SCHEDULE" | string;
  cancelled: boolean;
} | null;

export type StopDetail = {
  eva: string;
  name: string;
  arr: StopTime;
  dep: StopTime;
};

export type CoupledPart = {
  line: string;
  train_number: string;
  destination?: string | null;
};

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
  /** echte Ankunft in B, Minuten zu spät: maßgeblich für den Antrag */
  arr_delay_min: number | null;
  cause_codes: string[];
  /** gemeldete Ursachen, für die die Bahn meist nicht zahlt (Teil A Nr. 8.2.6) */
  exclusion_hints: string[];
  coupled: CoupledPart[];
  stops: StopDetail[];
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

/** Smarter Modus: Abschnitt einer Kette (backend/src/tracker/smart/chains.py) */
export type ChainLeg = {
  run_id: number;
  case_id: number | null;
  line: string;
  train_number: string;
  from_name: string;
  to_name: string;
  planned_dep: string;
  actual_dep: string | null;
  planned_arr: string;
  actual_arr: string | null;
  arr_delay_min: number | null;
  arrived: boolean;
  cancelled: boolean;
  /** derselbe Zug wie der Abschnitt davor: sitzen bleiben */
  through: boolean;
  /** laut Fahrplan wäre es dieser Zug gewesen (Anschluss verpasst oder ausgefallen) */
  planned_instead: string | null;
};

/** Smarter Modus: Fahrt über eine ganze Route (nur vollständige), ausgehend von offenen Fällen */
export type Chain = {
  id: string;
  route: string[];
  from_name: string;
  to_name: string;
  status: "done" | "open" | "uncertain";
  planned_dep: string;
  /** null: Soll-Verbindung bis ans Ziel nicht bekannt */
  planned_arr: string | null;
  actual_arr: string | null;
  /** Verspätung am Ziel der Kette gegenüber der Soll-Verbindung */
  delay_min: number | null;
  case_ids: number[];
  legs: ChainLeg[];
};

export type Me = { id: number; name: string; is_admin: boolean };

export type Invite = { id: number; note: string; created_at: string; expires_at: string };
export type NewInvite = Invite & { url: string };
