-- Schema v12. Zeiten immer als ISO-8601 in UTC.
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
    user_id INTEGER REFERENCES users(id),        -- wem die Strecke gehört; Fahrten und Fälle hängen daran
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

-- Route: was der Nutzer anlegt, von Start bis Ziel mit Umstiegen. Jeder Abschnitt ist die aktive Strecke
-- (watches) desselben Nutzers mit gleichem from_eva/to_eva; zwei Routen können sich eine Strecke teilen.
CREATE TABLE IF NOT EXISTS routes (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    both INTEGER NOT NULL DEFAULT 1,             -- hin und zurück
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS routes_user ON routes(user_id);

CREATE TABLE IF NOT EXISTS route_stops (
    route_id INTEGER NOT NULL REFERENCES routes(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL,                        -- 0 = Start, letzter = Ziel
    eva TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (route_id, pos)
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
    operator TEXT,                               -- Bahnunternehmen laut Tafel, z. B. "SWEG Bahn Stuttgart"
    from_eva TEXT NOT NULL,
    from_name TEXT NOT NULL,
    to_eva TEXT NOT NULL,
    to_name TEXT NOT NULL,
    service_date TEXT,
    planned_start TEXT,                          -- Soll-Abfahrt an A
    planned_end TEXT,                            -- Soll-Ankunft an B
    state TEXT NOT NULL DEFAULT 'open',          -- open | closed
    end_delay_min INTEGER,                       -- Ankunft an B: maßgeblich für den Fall
    end_type TEXT,                               -- REAL = echte Ankunft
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
CREATE INDEX IF NOT EXISTS runs_start ON runs(watch_id, planned_start);  -- Anschlusssuche (smart/)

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
CREATE INDEX IF NOT EXISTS stop_obs_fetched ON stop_obs(fetched_at);

-- Prüfliste: verspätete Reisen über ganze Routen (smart/journeys.py). Ein Schnappschuss ohne Verweise auf
-- runs, damit eine offene Reise das Aufräumen der Zugdaten übersteht. key = Strecken der Route + erster Zug.
CREATE TABLE IF NOT EXISTS journeys (
    user_id INTEGER NOT NULL REFERENCES users(id),
    key TEXT NOT NULL,
    planned_dep TEXT NOT NULL,
    data TEXT NOT NULL,                          -- JSON, siehe journeys.snapshot
    rejected INTEGER NOT NULL DEFAULT 0,         -- ✗: gemerkt, damit sie nicht wiederkommt
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

-- Eingecheckte Fahrten (smart/checkins.py). route = Strecken der Route, planned = geplante Fahrten je Abschnitt
-- (null: steht noch nicht auf der Tafel), stations = Start und Ziel, shown = letzter Stand für die Anzeige
CREATE TABLE IF NOT EXISTS checkins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    route TEXT NOT NULL,
    first_run INTEGER NOT NULL,                  -- bewusst ohne Verweis: überlebt das Aufräumen
    planned TEXT NOT NULL,
    planned_dep TEXT NOT NULL,
    stations TEXT NOT NULL,
    shown TEXT NOT NULL,
    state TEXT NOT NULL,                         -- active | ask (Frage am Ziel) | done (eingetragen, noch nicht gemeldet)
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS checkins_user ON checkins(user_id, state);

-- Monatsspeicher: bestätigte Fälle als vollständiger Schnappschuss (keine Verweise auf runs)
CREATE TABLE IF NOT EXISTS confirmed_cases (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    month TEXT NOT NULL,                         -- YYYY-MM (Ortszeit, Soll-Abfahrt an A)
    confirmed_at TEXT NOT NULL,
    line TEXT NOT NULL,
    train_number TEXT NOT NULL,
    journey_id TEXT,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    operator TEXT,
    from_eva TEXT NOT NULL,
    from_name TEXT NOT NULL,
    to_eva TEXT NOT NULL,
    to_name TEXT NOT NULL,
    planned_dep TEXT NOT NULL,
    actual_dep TEXT,
    planned_arr TEXT NOT NULL,
    actual_arr TEXT,
    arr_delay_min INTEGER,                       -- echte Ankunft am Ziel; zählt ab 20 min (claim.py)
    cause_codes TEXT NOT NULL DEFAULT '[]',
    stops TEXT NOT NULL DEFAULT '[]',            -- JSON: Halte der Teilstrecke mit Soll/Ist
    coupled TEXT NOT NULL DEFAULT '[]',          -- JSON: angekuppelte Zugteile (Flügelzug)
    claim_id INTEGER,
    legs TEXT,                                   -- JSON: genutzte Züge der Reise; NULL = einzelner Zug von früher
    planned TEXT NOT NULL DEFAULT '[]'           -- JSON: geplante Züge der Reise
);
CREATE INDEX IF NOT EXISTS confirmed_month ON confirmed_cases(user_id, month);

-- Antrag je Geltungsmonat (Deutschland-Ticket = Kalendermonat). Eine Zeile entsteht, sobald der Text
-- fertig ist: Obergrenze erreicht (reason 'cap') oder Monat vorbei mit Anspruch über 4 € ('month_end').
-- Der Text selbst wird aus den bestätigten Fällen und dem Profil (Env) erzeugt, die IBAN liegt nie in der DB.
CREATE TABLE IF NOT EXISTS claims (
    user_id INTEGER REFERENCES users(id),
    month TEXT NOT NULL,                         -- YYYY-MM
    reason TEXT NOT NULL,                        -- cap | month_end
    prepared_at TEXT NOT NULL,
    sent_at TEXT,
    PRIMARY KEY (user_id, month)
);

CREATE TABLE IF NOT EXISTS heartbeat (
    job TEXT PRIMARY KEY,
    last_ok_at TEXT,
    last_error TEXT,
    last_error_at TEXT
);

-- Rechnung des Deutschland-Tickets je Monat: Beleg über den gezahlten Preis (Teil C Nr. 8.2), geht als
-- Anhang mit dem Antrag raus. Der Preis wird von Hand eingetragen; er bestimmt die Obergrenze (25 %).
CREATE TABLE IF NOT EXISTS receipts (
    user_id INTEGER REFERENCES users(id),
    month TEXT NOT NULL,                         -- YYYY-MM
    price_cents INTEGER NOT NULL,
    filename TEXT NOT NULL,
    content_type TEXT NOT NULL,
    data BLOB NOT NULL,
    uploaded_at TEXT NOT NULL,
    PRIMARY KEY (user_id, month)
);

-- Konten (ACCOUNTS.md): Login nur per Passkey, Registrierung nur mit Einladung.
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    handle BLOB NOT NULL UNIQUE,                 -- WebAuthn user.id: zufällig, ohne Bezug zum Namen
    name TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- Passkeys: nur der öffentliche Schlüssel
CREATE TABLE IF NOT EXISTS credentials (
    id BLOB PRIMARY KEY,                         -- Credential-ID
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    public_key BLOB NOT NULL,                    -- COSE
    sign_count INTEGER NOT NULL DEFAULT 0,
    transports TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS credentials_user ON credentials(user_id);

-- Offene Einladungen; beim Einlösen wird die Zeile gelöscht. Gespeichert ist nur der Hash des Tokens.
CREATE TABLE IF NOT EXISTS invites (
    id INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    note TEXT NOT NULL DEFAULT '',               -- für wen (Vorschlag für den Namen)
    is_admin INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

-- Anmeldungen (Bearer-Token, nur der Hash liegt hier); verfallen nach langer Nichtnutzung
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);

CREATE INDEX IF NOT EXISTS watches_user ON watches(user_id, active);

-- Profil (Name, Adresse, IBAN, Vertragsnummer, E-Mail): nur Chiffretext, verschlüsselt im Browser.
-- Der Server kennt keinen Schlüssel. Der Profilschlüssel liegt verpackt vor: je Passkey (PRF) und
-- einmal mit dem Recovery-Code. recovery_hash = SHA-256 eines aus dem Code abgeleiteten Werts (Login).
CREATE TABLE IF NOT EXISTS profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    ciphertext TEXT NOT NULL,
    recovery_wrap TEXT NOT NULL,
    recovery_hash TEXT NOT NULL UNIQUE,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profile_keys (
    credential_id BLOB PRIMARY KEY REFERENCES credentials(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    wrap TEXT NOT NULL
);
