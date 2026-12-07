# Verspätungs-Tracker

Überwacht die eigene Strecke (Einstieg A bis Ausstieg B, eine oder beide Richtungen, alle Nahverkehrszüge)
rund um die Uhr. Jede Fahrt merkt sich ihre höchste **tatsächlich gemeldete** Verspätung zwischen A und B.
Ist der Zug echt in B angekommen und lag das Maximum bei **≥ 20 min**, landet die Fahrt in der Prüfliste.

Monorepo:
- `backend/`: Python (FastAPI), Takt-Schleife, SQLite, reine JSON-API. Läuft auf Railway.
- `frontend/`: Next.js + shadcn/ui, statisch exportiert, läuft auf GitHub Pages.

Dashboard, drei Seiten:
- **Prüfen** (`/`): erkannte Verspätungen; ✓ legt sie in den Monatsspeicher, ✗ löscht sie.
- **Strecken** (`/strecken`): überwachte Strecken; **+** → *Von* und *Nach* eingeben → Richtung
  (hin, zurück, beides) → informative Liste der Nahverkehrslinien, die beide Bahnhöfe bedienen → speichern.
  Überwacht werden automatisch **alle Nahverkehrszüge** zwischen A und B (linienunabhängig);
  Fernverkehr (ICE/IC/EC) zählt nicht, weil das Deutschlandticket dort nicht gilt.
- **Monat** (`/monat`): bestätigte Verspätungen mit allen Details und Profil des Antragstellers.

`GET /api/delays?month=YYYY-MM` liefert die bestätigten Fälle (später Grundlage für den Antrag),
die ganze API ist unter `/api/docs` beschrieben.

## Lokal starten
```bash
# Terminal 1: Backend
cd backend && uv sync
TRACKER_SOURCE=sim uv run python -m tracker.main     # Demo ohne API-Key, simulierte Daten im Zeitraffer
# → API auf http://localhost:8000 (Demo legt eine Beispielstrecke an, Profil ist ein Demo-Profil)

# Terminal 2: Frontend
cd frontend && npm install && npm run dev
# → http://localhost:3000  (im Demo-Modus geht jedes Passwort)
```
Das Frontend spricht `NEXT_PUBLIC_API_URL` an (Default `http://localhost:8000`, siehe `frontend/.env.example`).
Das Backend erlaubt nur die Origins aus `CORS_ORIGINS` (Default `http://localhost:3000`).

## Betrieb
- **Backend (Railway)**: Root Directory des Service auf `backend` stellen (dort liegen `Dockerfile` und
  `railway.json`). Variablen aus `backend/.env.example`, Volume auf `/data`.
  `CORS_ORIGINS=https://silas-270.github.io` setzen. Ohne vollständiges Profil (`USER_*`) startet das Backend
  außerhalb des Demo-Modus nicht. Passwort-Hash: `uv run python -m tracker.web.auth 'passwort'`.
- **Frontend (GitHub Pages)**: `.github/workflows/pages.yml` baut bei jedem Push auf `main`
  (`frontend/**`) und veröffentlicht `frontend/out`. Einmalig: Settings → Pages → Source „GitHub Actions“
  und die Repository-Variable `API_URL` (öffentliche Backend-URL) setzen.
- **Login**: Das Frontend fragt Benutzer und Passwort ab und schickt sie per HTTP Basic an die API; sie
  liegen nur im localStorage des Browsers (Abmelden löscht sie).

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
    assert h.case("101")["max_delay_min"] == 35
```

## Aufbau (backend/src/tracker)
- `engine/engine.py`: ein Takt (alle 30 s): fällige Strecken (alle 5 min) → Tafeln aller Halte A..B
  abfragen → passende Züge (Nahverkehr, Fahrtrichtung A → B) zuordnen → laufendes Maximum aus echten Werten
  (sinkt nie, Prognosen zählen nicht) → Abschluss bei echter Ankunft in B → Fall in die Prüfliste.
  Flügelzüge (z. B. MEX18 + RB10a, je mit eigener journeyId) sind bis zur Trennung **eine** Fahrt,
  also ein Fall; der zweite Zugteil steht als Hinweis am Fall.
  Ohne echte Ankunft wird nach 4 h ohne Fall geschlossen. Alte Fahrten werden nach 2 Tagen gelöscht.
  Alle Fälligkeiten liegen in SQLite, daher übersteht der Prozess Neustarts.
- `repo.py`: Prüfliste (`delay_cases`) und Monatsspeicher (`confirmed_cases`, vollständiger Schnappschuss).
- `source/openboards.py`: DB OpenBoards API, Parser gegen echte Antworten geprüft
  (`tests/fixtures/openboards/real_*`). Neue Aufnahmen: `scripts/record_openboards.py <EVA>`.
  Große Bahnhöfe: Die API kürzt auf die ersten 50 Einträge je Verkehrsart; nachgeholt werden nur
  gekürzte Nahverkehrsarten (Filter `transportTypes`), ab dem letzten Eintrag, parallel.
- `web/`: FastAPI-JSON-API mit CORS, HTTP-Basic-Login.

## Aufbau (frontend/src)
- `app/`: die drei Seiten (`page.tsx` Prüfen, `strecken/`, `monat/`), alles Client-seitig (statischer Export).
- `components/ui/`: shadcn/ui-Komponenten; `components/`: Login, App-Rahmen, Bahnhofssuche, Strecken-Dialog.
- `lib/api.ts`: Fetch + Login; `lib/types.ts`: Formen der API-Antworten.

## Daten
Bahnhofsliste `backend/src/tracker/data/stations_de.csv` aus [trainline-eu/stations](https://github.com/trainline-eu/stations)
(ODbL 1.0). Neu erzeugen: `backend/scripts/build_stations.py`.
