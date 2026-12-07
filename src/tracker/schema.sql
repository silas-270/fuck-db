-- Schema v3. Zeiten immer als ISO-8601 in UTC.
CREATE TABLE IF NOT EXISTS stations (
    eva TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_norm TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS stations_name ON stations(name_norm);

-- Überwachte Strecke von Einstieg A nach Ausstieg B: alle Nahverkehrszüge, die beide bedienen.
-- Hin- und Rückrichtung teilen pair_id. `lines` ist nur Info (beim Anlegen gefundene Linien).
CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY,
    pair_id INTEGER,
    lines TEXT NOT NULL DEFAULT '',
    from_eva TEXT NOT NULL,
    from_name TEXT NOT NULL,
    to_eva TEXT NOT NULL,
    to_name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    next_collect_at TEXT NOT NULL
);

-- Halte zwischen A und B in Fahrtrichtung (pos 0 = A, letzter = B), vereinigt über alle Linien
CREATE TABLE IF NOT EXISTS watch_stops (
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    pos INTEGER NOT NULL,
    eva TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (watch_id, pos)
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    run_key TEXT NOT NULL,
    journey_id TEXT,
    line_name TEXT NOT NULL,
    train_number TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    from_eva TEXT NOT NULL,
    from_name TEXT NOT NULL,
    to_eva TEXT NOT NULL,
    to_name TEXT NOT NULL,
    service_date TEXT,
    planned_start TEXT,                          -- Soll-Abfahrt an A
    planned_end TEXT,                            -- Soll-Ankunft an B
    state TEXT NOT NULL DEFAULT 'open',          -- open | closed
    max_delay_min INTEGER NOT NULL DEFAULT 0,    -- laufendes Maximum, nur echte Werte, sinkt nie
    max_delay_eva TEXT,
    max_delay_station TEXT,
    max_delay_planned TEXT,
    end_delay_min INTEGER,                       -- Ankunft an B
    end_type TEXT,
    cause_codes TEXT NOT NULL DEFAULT '[]',
    coupled TEXT NOT NULL DEFAULT '[]',          -- JSON: angekuppelte Zugteile (Flügelzug), siehe repo.add_coupled
    close_reason TEXT,                           -- arrived | cancelled | timeout | removed
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    closed_at TEXT,
    UNIQUE (watch_id, run_key)
);
CREATE INDEX IF NOT EXISTS runs_state ON runs(state);
CREATE INDEX IF NOT EXISTS runs_train ON runs(watch_id, train_number);

CREATE TABLE IF NOT EXISTS run_stops (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    eva TEXT NOT NULL,
    station_name TEXT NOT NULL,
    kind TEXT NOT NULL,                          -- arr | dep
    planned TEXT NOT NULL,
    actual TEXT,
    time_type TEXT NOT NULL,
    cancelled INTEGER NOT NULL DEFAULT 0,
    delay_min INTEGER,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, eva, kind)
);

-- Verlauf: nur wenn sich ein Wert ändert
CREATE TABLE IF NOT EXISTS stop_obs (
    run_id INTEGER NOT NULL,
    eva TEXT NOT NULL,
    kind TEXT NOT NULL,
    actual TEXT,
    time_type TEXT NOT NULL,
    cancelled INTEGER NOT NULL,
    fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS stop_obs_run ON stop_obs(run_id);

-- Prüfliste: jede Zeile ist ein offener Fall, der auf ✓/✗ wartet
CREATE TABLE IF NOT EXISTS delay_cases (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL UNIQUE REFERENCES runs(id),
    created_at TEXT NOT NULL
);

-- Monatsspeicher: bestätigte Fälle als vollständiger Schnappschuss (keine Verweise auf runs)
CREATE TABLE IF NOT EXISTS confirmed_cases (
    id INTEGER PRIMARY KEY,
    month TEXT NOT NULL,                         -- YYYY-MM (Ortszeit, Soll-Abfahrt an A)
    confirmed_at TEXT NOT NULL,
    line TEXT NOT NULL,
    train_number TEXT NOT NULL,
    journey_id TEXT,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    from_eva TEXT NOT NULL,
    from_name TEXT NOT NULL,
    to_eva TEXT NOT NULL,
    to_name TEXT NOT NULL,
    planned_dep TEXT NOT NULL,
    actual_dep TEXT,
    planned_arr TEXT NOT NULL,
    actual_arr TEXT,
    max_delay_min INTEGER NOT NULL,
    max_delay_station TEXT,
    max_delay_planned TEXT,
    arr_delay_min INTEGER,
    cause_codes TEXT NOT NULL DEFAULT '[]',
    stops TEXT NOT NULL DEFAULT '[]',            -- JSON: Halte der Teilstrecke mit Soll/Ist
    coupled TEXT NOT NULL DEFAULT '[]',          -- JSON: angekuppelte Zugteile (Flügelzug)
    claim_id INTEGER
);
CREATE INDEX IF NOT EXISTS confirmed_month ON confirmed_cases(month);

CREATE TABLE IF NOT EXISTS heartbeat (
    job TEXT PRIMARY KEY,
    last_ok_at TEXT,
    last_error TEXT,
    last_error_at TEXT
);
