// Formen der Backend-API (backend/src/tracker/repo.py, web/app.py)

export type StopTime = {
  planned: string;
  actual: string | null;
  delay_min: number | null;
  type: "REAL" | "FORECAST" | "SCHEDULE" | string;
  cancelled: boolean;
} | null;

export type StopDetail = { eva: string; name: string; arr: StopTime; dep: StopTime };

export type CoupledPart = { line: string; train_number: string; destination?: string | null };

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
  max_delay_min: number;
  max_delay_station: string | null;
  arr_delay_min: number | null;
  cause_codes: string[];
  coupled: CoupledPart[];
  stops: StopDetail[];
  claimed?: boolean;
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
