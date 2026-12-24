# Verspätungs-Tracker

## Rechtsgrundlage des Antrags
Tarifbedingungen für das Deutschland-Ticket Nr. 1.6 → **Deutschlandtarif Teil C Nr. 8.1/8.2** (Zeitkarten) und
Teil A Nr. 8 ([deutschlandtarifverbund.de/tarif](https://www.deutschlandtarifverbund.de/tarif)), umgesetzt in
`backend/src/tracker/claim.py`:
- Ein Fall ist eine **Reise**, nicht ein Zug: Es zählt die Ankunft am Ziel gegenüber der geplanten Verbindung,
  auch bei verpasstem Anschluss (Auskunft DB Regio Baden-Württemberg vom 23.12.2026, Nr. 02697378; die
  Entscheidung trifft das Servicecenter Fahrgastrechte).
- Fälle ab 20 min Ankunftsverspätung werden je Kalendermonat zusammengerechnet, **je volle 60 min 1,50 €**.
- Höchstens **25 % des gezahlten Preises**; ausgezahlt wird erst, wenn der Anspruch **4 € übersteigt**.
- Eingereicht wird gesammelt **nach Monatsende**, mit Beleg über den gezahlten Preis (das Ticket hat keinen
  Preisaufdruck). Verjährung ein Jahr nach Monatsende.
- Kein Anspruch bei außergewöhnlichen Umständen oder Verhalten Dritter (Personen im Gleis, Polizei …):
  die Prüfliste weist auf solche gemeldeten Ursachen hin.
- Reisen zur selben Zeit zählen nur einmal.

Monorepo:
- `backend/`: Python (FastAPI), Takt-Schleife, SQLite, reine JSON-API. Läuft auf Railway.
- `frontend/`: Next.js + shadcn/ui, statisch exportiert, läuft auf GitHub Pages.

Dashboard, drei Seiten:
- **Tafel** (`/`): einchecken, während man fährt. Verbindung antippen, dann den Zug, in dem man sitzt; gefragt wird nur,
  wenn mehrere Wege offen sind (`smart/live.py`). Darunter stehen die laufenden Fahrten mit erwarteter Verspätung.
  Am Ziel (`smart/checkins.py`): ab 20 min automatisch in den Monat, darunter gelöscht. Fiel ein Zug aus oder ist ein
  Anschluss verpasst oder knapp, fragt die Tafel, womit man angekommen ist, aber nur, wenn die Antwort 20 min bringen
  kann. Was noch nicht auf der Tafel der Bahn steht (über eine Stunde voraus), nimmt die App vom letzten Tag derselben
  Art (Werktag, Samstag, Sonn-/Feiertag) an; eine neue Route mit Umstieg braucht dafür einen Tag Vorlauf.
- **Fahrt vergessen?** (`/suche`): Verbindung und Tag wählen, die Fahrt antippen; sie wird nachträglich eingecheckt und
  gleich ausgewertet. Zugdaten gibt es 40 Tage zurück.
- **Selbst eintragen** (`/eintragen`, `smart/manual.py`): für alles, was die App nicht kennt. Je Zug Linie, Ausstieg, Zeiten
  laut Fahrplan und Verspätung; fuhr man anders als geplant, dazu die geplante Ankunft. Zugnummer und Unternehmen
  bleiben im Antrag leer. Auch hinter „Anders“ bei der Frage am Ziel.
- **Prüfliste** (nur noch im Backend, `/api/review`, für den KI-Knopf im Monat): Reisen, die am Ziel mindestens 20 min zu spät waren; ✓ legt sie in den Monatsspeicher, ✗ verwirft
  sie, der Stift ändert geplante und genutzte Züge, Ein- oder Ausstieg. Eine Liste, neueste zuerst; was nur vielleicht
  so war (knappen Anschluss verpasst, auf den Zug gewartet …), kommt ganz am Ende hinter „Fahrt nicht dabei?“.
  Der KI-Knopf schlägt eine Auswahl daraus vor (`smart/recommend.py`).
  Gespeichert werden nur Reisen mit echter Ankunft am Ziel der Route; was unterwegs endet (kein Anschluss mehr,
  keine gemeldete Ankunft), kommt nicht in die Liste. Ebenso Reisen mit über 120 min Warten an einem Umstieg oder
  über 180 min Verspätung am Ziel.
- **Routen** (`/strecken`): **+** → *Von* und *Nach* eingeben; fährt nichts direkt, fragt der Dialog nach dem
  Umstieg. Hin und zurück oder nur hin. Das Backend leitet daraus die Strecken (Abschnitte) ab, die es überwacht;
  zwei Routen teilen sich gemeinsame Strecken. Strecken von früher ohne Route erscheinen als Vorschlag.
  Überwacht werden automatisch **alle Nahverkehrszüge** je Abschnitt (linienunabhängig);
  Fernverkehr (ICE/IC/EC) zählt nicht, weil das Deutschlandticket dort nicht gilt.
- **Monat** (`/monat`): bestätigte Verspätungen mit allen Details und Profil des Antragstellers.
- **Entschädigung** (oben auf der Tafel): Betrag des Monats, Leiste in 1,50-€-Feldern mit Auszahlungsgrenze und
  Obergrenze. Dort wird die **Rechnung** des Monats hochgeladen und der gezahlte Preis eingetragen; ohne Rechnung
  rechnet die Leiste mit dem Preis der letzten Rechnung (sonst dem regulären Preis) als Prognose. Wer beim
  Hochladen keinen Preis einträgt, behält den bisherigen.
  Sobald die Obergrenze erreicht oder der Monat vorbei ist (Anspruch über 4 €), steht der Antrag bereit: Mail an
  EUAntragFGR@deutschebahn.com mit dem ausgefüllten **EU-Antragsformular** (Abschnitt 4 „wiederholte Verspätungen,
  Zeitfahrkarte“, Fahrten in Abschnitt 6), der Aufstellung aller Fahrten als Text und der Rechnung.

`GET /api/delays?month=YYYY-MM` liefert die bestätigten Fälle, `GET /api/claim` den Anspruch, `GET /api/claim/package`
den Antrag mit Platzhaltern statt Profil (Browser füllt aus), `GET /api/claim/template` das leere EU-Formular,
`POST /api/claim/send/options` und `POST /api/claim/send` den passkey-signierten Versand per Gmail,
die ganze API ist unter `/api/docs` beschrieben.

## Lokal starten
```bash
# Terminal 1: Backend
cd backend && uv sync
TRACKER_SOURCE=sim uv run python -m tracker.main     # Demo ohne API-Key, simulierte Daten im Zeitraffer
# → API auf http://localhost:8000 (Demo legt eine Beispielstrecke an, Profil ist ein Demo-Profil)

# Terminal 2: Frontend
cd frontend && npm install && npm run dev
# → http://localhost:3000

# Terminal 3: erstes Konto (Admin), Link im Browser öffnen und Passkey anlegen
cd backend && TRACKER_SOURCE=sim uv run python -m tracker.accounts invite --admin
```
Das Frontend spricht `NEXT_PUBLIC_API_URL` an (Default `http://localhost:8000`, siehe `frontend/.env.example`).
Das Backend erlaubt nur die Origins aus `CORS_ORIGINS` (Default `http://localhost:3000`).

## Betrieb
- **Backend (Railway)**: Projekt `fuck-db`, Service `backend`, Volume auf `/data`, Dockerfile-Build, Healthcheck `/health`,
  Neustart immer (in den Service-Einstellungen, `railway.json` liest Railway nicht mehr). Railway baut bei jedem
  Push auf `main` von selbst, wenn sich unter `backend/` etwas ändert (Quelle: dieses Repo, Root `/backend`). Variablen aus `backend/.env.example`.
  `CORS_ORIGINS=https://silas-270.github.io` setzen. `FRONTEND_URL=https://silas-270.github.io/fuck-db` setzen (Einladungslinks).
- **Frontend (GitHub Pages)**: `.github/workflows/pages.yml` baut bei jedem Push auf `main`
  (`frontend/**`) und veröffentlicht `frontend/out`. Einmalig: Settings → Pages → Source „GitHub Actions“
  und die Repository-Variable `API_URL` (öffentliche Backend-URL) setzen.
- **Login**: nur per Passkey, Konten nur per Einladungslink (Plan: `ACCOUNTS.md`). Das Sitzungs-Token liegt
  im localStorage des Browsers, in der DB nur sein Hash; nach 90 Tagen ohne Nutzung verfällt es.
  Admins laden auf der Seite **Konto** ein. Die erste Einladung (Admin) kommt von der Kommandozeile:
  `railway ssh --service backend -- sh -c 'cd /app && uv run --no-sync python -m tracker.accounts invite --admin'`.
  Passkeys gelten je Origin: Ein auf localhost angelegter Passkey funktioniert nicht auf GitHub Pages.
  Jeder Nutzer hat eigene Strecken, Fälle, Anträge und Rechnungen. Was vor den Konten da war, übernimmt der
  erste Admin. **Konto löschen** entfernt alles.
- **Profil** (Name, Adresse, IBAN, Vertragsnummer, E-Mail): auf der Konto-Seite, im Browser verschlüsselt; der
  Server speichert nur Chiffretext. Entsperrt wird per Passkey oder Recovery-Code. Das alte Profil aus den
  `USER_*`-Variablen bietet die Konto-Seite dem ersten Admin einmalig zur Übernahme an; danach die Variablen
  löschen.

## Tests
```bash
cd backend
uv run pytest            # alles, inkl. ganzer simulierter Tage
uv run pytest --cov      # mit Coverage
uv run ruff check src tests scripts
```
Alle Tests laufen gegen **eine** Simulation (`backend/src/tracker/sim/`): Linien, Züge und Verspätungsverläufe
auf einer virtuellen Uhr. Neuer Test = Szenario beschreiben, Zeit laufen lassen, Ergebnis prüfen:
```python
def test_x(h, line):
    h.world.train(line, "101", at(6, 0), delays=[0, 12, 35, 30, 20, 15, 12])
    h.watch(line, "Bergheim", "Eschental")   # Teilstrecke, Default: ganze Linie
    h.run_until(at(9, 0))
    assert h.cases() == []                   # am Ziel nur 12 min
```

## Aufbau (backend/src/tracker)
- `engine/engine.py`: ein Takt (alle 30 s): fällige Strecken (alle 5 min) → Tafeln aller Halte A..B
  abfragen → passende Züge (Nahverkehr, Fahrtrichtung A → B) zuordnen → Abschluss bei echter
  Ankunft in B → Reisen über die Routen durchrechnen → ab 20 min am Ziel in die Prüfliste.
  Flügelzüge (z. B. MEX18 + RB10a, je mit eigener journeyId) sind bis zur Trennung **eine** Fahrt,
  der zweite Zugteil steht als Hinweis dabei.
  Ohne echte Ankunft wird nach 4 h geschlossen. Alte Fahrten werden nach 40 Tagen gelöscht.
  Alle Fälligkeiten liegen in SQLite, daher übersteht der Prozess Neustarts.
- `repo.py`: Prüfliste (`journeys`) und Monatsspeicher (`confirmed_cases`, vollständiger Schnappschuss).
- `smart/`: `journeys.py` rechnet je Abfahrt die Soll- und die Ist-Verbindung über die ganze Route durch, das ist die
  Grundlage des Antrags; `suggest.py` schlägt Routen für Strecken von früher vor.
- `source/openboards.py`: DB OpenBoards API, Parser gegen echte Antworten geprüft
  (`tests/fixtures/openboards/real_*`). Neue Aufnahmen: `scripts/record_openboards.py <EVA>`.
  Große Bahnhöfe: Die API kürzt auf die ersten 50 Einträge je Verkehrsart; nachgeholt werden nur
  gekürzte Nahverkehrsarten (Filter `transportTypes`), ab dem letzten Eintrag, parallel.
- `web/`: FastAPI-JSON-API mit CORS, HTTP-Basic-Login.

## Aufbau (frontend/src)
- `app/`: die drei Seiten (`page.tsx` Prüfen, `strecken/`, `monat/`), alles Client-seitig (statischer Export).
- `components/ui/`: shadcn/ui-Komponenten; `components/`: Login, App-Rahmen, Bahnhofssuche, Routen-Dialog.
- `lib/api.ts`: Fetch + Login; `lib/types.ts`: Formen der API-Antworten.

## Daten
Bahnhofsliste `backend/src/tracker/data/stations_de.csv` aus [trainline-eu/stations](https://github.com/trainline-eu/stations)
(ODbL 1.0). Neu erzeugen: `backend/scripts/build_stations.py`.
