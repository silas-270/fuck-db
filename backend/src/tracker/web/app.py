"""Web: reine JSON-API. Das Dashboard ist ein eigenes, statisches Frontend (../frontend, Next.js)."""

from __future__ import annotations

import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from itertools import zip_longest
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from tracker import claim, euform, package, repo
from tracker.accounts import Account
from tracker.clock import Clock, to_berlin
from tracker.config import Settings
from tracker.db import Database, dt
from tracker.engine.claims import month_claim
from tracker.mail import GmailMailer, Mailer, OutboxMailer
from tracker.model import Kind, coupled_through, norm_line
from tracker.smart import checkins, journeys, live, manual, recommend
from tracker.smart.suggest import MAX_STOPS, suggest_routes
from tracker.source.base import Source, SourceError
from tracker.web import auth, profile, send
from tracker.web.auth import User

log = logging.getLogger(__name__)

MONTH = re.compile(r"^\d{4}-\d{2}$")

# Rechnung: Dateitypen, die das Servicecenter per Mail verarbeitet (bahn.de, EU-Formular), höchstens 5 MB
RECEIPT_TYPES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/tiff": ".tif",
}
RECEIPT_MAX_BYTES = 5 * 1024 * 1024


Direction = Literal["fwd", "back", "both"]


class PriceIn(BaseModel):
    price_cents: int


class JourneysIn(BaseModel):
    ids: list[str] = Field(min_length=1)


class JourneyIn(BaseModel):
    """Reise aus der Prüfliste. planned/actual: gewählte Züge je Abschnitt, end: Abschnitt des Ausstiegs;
    ohne Angaben so, wie sie in der Liste steht."""

    id: str
    planned: list[int | None] | None = None
    actual: list[int | None] | None = None
    end: int | None = None
    start: int = 0  # erst am so vielten Umstieg eingestiegen

    @property
    def changed(self) -> bool:
        return self.planned is not None or self.actual is not None or self.end is not None or self.start > 0


class CheckinIn(BaseModel):
    """Fahrt aus /api/live mit den Antworten auf ihre Fragen (Frage-id -> Antwort-id)"""

    trip: str
    answers: dict[str, str] = {}


class ArrivalIn(BaseModel):
    arrival: int


class StepIn(BaseModel):
    """Ein Zug: Linie, Zeiten laut Fahrplan (Ortszeit), Ausstieg (EVA), Verspätung bei der Ankunft"""

    line: str = Field(min_length=1, max_length=20, pattern=r"\w")
    dep: time
    to: str
    arr: time
    delay_min: int | None = Field(default=None, ge=0, le=24 * 60)


class ManualIn(BaseModel):
    day: date
    start: str  # EVA
    steps: list[StepIn] = Field(min_length=1, max_length=10)
    planned_arr: time | None = None  # nur, wenn man anders fuhr als geplant
    checkin: int | None = None  # ersetzt diese eingecheckte Fahrt


class CorrectionIn(BaseModel):
    id: str
    accept: bool


class RouteIn(BaseModel):
    """Bahnhöfe (EVA) von Start bis Ziel, dazwischen die Umstiege"""

    stops: list[str] = Field(min_length=2, max_length=MAX_STOPS)
    both: bool = True

    @field_validator("stops")
    @classmethod
    def distinct(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("Jeder Bahnhof darf nur einmal vorkommen")
        return v


SAMPLE_HOUR = 12  # Liste: Züge von 12 bis 20 Uhr (eine Anfrage, mittags fährt praktisch jede Linie)
SAMPLE_MIN = 8 * 60  # OpenBoards: timeEnd höchstens timeStart + 8 h


def merge_stops(seqs: list[list[tuple[str, str]]]) -> list[tuple[str, str]]:
    """Vereinigt die Halte mehrerer Laufwege A..B in Fahrtrichtung (ein RE hält seltener als eine RB).

    Jeder Laufweg beginnt mit A und endet mit B; ein fehlender Halt wird direkt hinter seinem
    Vorgänger im jeweiligen Laufweg eingefügt.
    """
    if not seqs:
        return []
    out = list(max(seqs, key=len))
    for seq in seqs:
        for prev, stop in zip(seq, seq[1:], strict=False):
            if stop[0] not in {e for e, _ in out}:
                out.insert([e for e, _ in out].index(prev[0]) + 1, stop)
    return out


def create_app(
    settings: Settings, db: Database, source: Source, clock: Clock, mailer: Mailer | None = None
) -> FastAPI:
    settings.check()

    app = FastAPI(title="Verspätungs-Tracker", docs_url="/api/docs", redoc_url=None)
    app.state.settings = settings
    app.state.db = db
    app.state.clock = clock

    @app.middleware("http")
    async def crash(request: Request, call_next) -> Response:
        """Abstürze innerhalb der CORS-Middleware beantworten: Ohne deren Header meldet der Browser nur einen
        Netzwerkfehler, und es sieht aus, als wäre das Backend nicht erreichbar."""
        try:
            return await call_next(request)
        except Exception:
            log.exception("Fehler bei %s %s", request.method, request.url.path)
            return JSONResponse({"detail": "Interner Fehler"}, 500)

    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=5)  # Prüfliste: mehrere MB
    app.add_middleware(  # Frontend liegt auf einer anderen Origin (GitHub Pages)
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        max_age=600,
    )
    app.include_router(auth.router(settings, db, clock))
    app.include_router(profile.router(settings, db, clock))
    if mailer is None and settings.mail_outbox:
        mailer = OutboxMailer(settings.mail_outbox)
    elif mailer is None and settings.gmail_refresh_token:
        mailer = GmailMailer(
            settings.gmail_client_id, settings.gmail_client_secret, settings.gmail_refresh_token
        )
    app.include_router(send.router(settings, db, clock, mailer))

    def current_month() -> str:
        return to_berlin(clock.now()).strftime("%Y-%m")

    def check_month(month: str | None) -> str:
        month = month or current_month()
        if not MONTH.match(month):
            raise HTTPException(422, "month muss YYYY-MM sein")
        return month

    def sample_start() -> datetime:
        """Nächster Mittag (Ortszeit): heute 12 Uhr, falls noch nicht vorbei, sonst morgen."""
        local = to_berlin(clock.now())
        noon = local.replace(hour=SAMPLE_HOUR, minute=0, second=0, microsecond=0)
        return noon if local < noon else noon + timedelta(days=1)

    def departures(eva: str, start: datetime) -> list:
        """Abfahrten an `eva` von 12 bis 20 Uhr: genau ein Fenster von 8 h."""
        try:
            return source.board(eva, start, SAMPLE_MIN, kinds=(Kind.DEP,))
        except SourceError as e:
            raise HTTPException(502, f"Datenquelle nicht erreichbar: {e}") from e

    def leg(conn, a: str, b: str, start: datetime, board: list) -> dict:
        """Alle Züge, die A und danach B bedienen (logisches Und), zusammengefasst je Linie.

        Grundlage ist die Abfahrtstafel von A: Ein Zug zählt nur, wenn B in seinem weiteren
        Laufweg (Via, in Fahrtrichtung) oder als Ziel vorkommt. Fernverkehr wird nur benannt.
        Flügelzüge (bis B gekuppelte Zugteile) sind ein Zug: Der zweite Teil erscheint nur als Hinweis.
        """
        name_a = repo.station_name(conn, a) or a
        name_b = repo.station_name(conn, b) or b
        lines: dict[str, dict] = {}
        excluded: dict[str, str] = {}
        seqs: list[list[tuple[str, str]]] = []
        seen_trips: dict[tuple, dict] = {}  # Fahrt -> Liniengruppe
        for ev in sorted(board, key=lambda e: e.planned):
            if ev.kind is not Kind.DEP or ev.cancelled or ev.eva != a:
                continue
            ahead = [*ev.via, ev.destination]
            cut = next((i for i, r in enumerate(ahead) if r.eva == b), None)
            if cut is None:
                continue  # hält in A, aber nicht in B
            label = ev.line_name or f"{ev.category} {ev.train_number}".strip()
            if not ev.is_regional:
                excluded.setdefault(ev.category.upper(), ev.category or label)  # je Gattung einmal
                continue
            trip = (ev.journey_id or ev.train_number, ev.planned)
            if trip in seen_trips:
                continue
            parts = coupled_through(ev, {a, *(r.eva for r in ahead[:cut] if r.eva)})
            twin = next(
                (
                    seen_trips[k]
                    for c in parts
                    if (k := (c.journey_id or c.train_number, ev.planned)) in seen_trips
                ),
                None,
            )
            if twin is not None:  # Flügel eines schon gezählten Zugs: kein eigener Zug
                seen_trips[trip] = twin
                sep = next((c.separation_eva for c in parts if c.separation_eva), None)
                split = f", getrennt in {repo.station_name(conn, sep) or sep}" if sep else ""
                twin["coupled"].append(
                    f"{to_berlin(ev.planned):%H:%M} mit Flügel {label} → {ev.destination.name}{split}"
                )
                continue
            if name_a == a and ev.station_name and ev.station_name != a:
                name_a = ev.station_name  # nicht im Verzeichnis: Name aus der Tafel
            if name_b == b and ahead[cut].name and ahead[cut].name != b:
                name_b = ahead[cut].name
            seq = [(a, name_a)]
            for r in ahead[: cut + 1]:
                if r.eva and r.eva not in {e for e, _ in seq}:
                    nm = r.name if r.name and r.name != r.eva else repo.station_name(conn, r.eva) or r.eva
                    seq.append((r.eva, name_b if r.eva == b else nm))
            seqs.append(seq)
            g = lines.setdefault(
                norm_line(label),
                {"line_name": label, "towards": [], "times": [], "trains": 0, "coupled": []},
            )
            seen_trips[trip] = g
            g["trains"] += 1
            if ev.destination.name not in g["towards"]:
                g["towards"].append(ev.destination.name)
            if len(g["times"]) < 4:
                g["times"].append(to_berlin(ev.planned).strftime("%H:%M"))
        return {
            "from_eva": a,
            "from_name": name_a,
            "to_eva": b,
            "to_name": name_b,
            "lines": sorted(lines.values(), key=lambda g: norm_line(g["line_name"])),
            "excluded": sorted(excluded.values()),
            "stops": [{"eva": e, "name": n} for e, n in merge_stops(seqs)],
            "sample": to_berlin(start).strftime("%d.%m."),
        }

    def connections(from_eva: str, to_eva: str, direction: Direction = "both") -> dict:
        if from_eva == to_eva:
            raise HTTPException(422, "Start und Ziel müssen verschieden sein")
        start = sample_start()
        legs = {"fwd": (from_eva, to_eva), "back": (to_eva, from_eva)}
        wanted = [k for k in ("fwd", "back") if direction in (k, "both")]
        with ThreadPoolExecutor(max_workers=len(wanted)) as pool:  # beide Tafeln gleichzeitig
            boards = dict(zip(wanted, pool.map(lambda k: departures(legs[k][0], start), wanted), strict=True))
        with db.connect() as conn:
            return {k: leg(conn, *legs[k], start, boards[k]) for k in wanted}

    def add_route(user: Account, r: RouteIn) -> int:
        """Route anlegen. Neue Abschnitte werden live geprüft (Halte und Linien aus den Tafeln, je Bahnhof
        eine); fährt auf einem kein Nahverkehrszug, wird nichts angelegt."""
        legs = repo.route_legs(r.stops, r.both)
        with db.connect() as conn:
            watched = repo.watched_legs(conn, user.id)
        missing = [lg for lg in legs if lg not in watched]
        names = {}
        for w in watched.values():
            names |= {w["from_eva"]: w["from_name"], w["to_eva"]: w["to_name"]}
        found: dict[repo.Leg, tuple[list[repo.Stop], str]] = {}
        if missing:
            start = sample_start()
            evas = list(dict.fromkeys(a for a, _ in missing))
            with ThreadPoolExecutor(max_workers=len(evas)) as pool:
                boards = dict(zip(evas, pool.map(lambda e: departures(e, start), evas), strict=True))
            with db.connect() as conn:
                for a, b in missing:
                    lg = leg(conn, a, b, start, boards[a])
                    if not lg["lines"]:
                        raise HTTPException(
                            422, f"Keine Nahverkehrszüge von {lg['from_name']} nach {lg['to_name']} gefunden"
                        )
                    names |= {a: lg["from_name"], b: lg["to_name"]}
                    found[a, b] = (
                        [(s["eva"], s["name"]) for s in lg["stops"]],
                        ", ".join(g["line_name"] for g in lg["lines"]),
                    )
        with db.connect() as conn:
            return repo.add_route(conn, user.id, [(e, names[e]) for e in r.stops], r.both, found, clock.now())

    # ------------------------------------------------------------------ JSON-API
    @app.get("/health")
    def health() -> dict:
        with db.connect() as conn:
            st = repo.status(conn)
        tick = st["heartbeat"].get("tick", {}).get("last_ok_at")
        stale = tick is None or clock.now() - dt(tick) > timedelta(minutes=5)
        return {"ok": True, "last_tick": tick, "tick_stale": stale}

    @app.get("/api/status")
    def api_status(user: User) -> dict:
        """Zustand für den Kopf des Dashboards; `now` ist die Uhr des Trackers (Demo: Zeitraffer)."""
        with db.connect() as conn:
            st = repo.status(conn, user.id)
            pending = pending_claims(conn, user.id)
        return {
            **st,
            "pending_claims": pending,
            "now": to_berlin(clock.now()).isoformat(),
            "demo": settings.demo,
        }

    def pending_claims(conn, uid: int) -> list[dict]:
        """Vergangene Monate, deren Antrag auf den Nutzer wartet (Rechnung fehlt/bereit), älteste zuerst."""
        today = to_berlin(clock.now()).date()
        rows = conn.execute(
            "SELECT month FROM claims WHERE user_id = ? AND sent_at IS NULL AND month < ? ORDER BY month",
            (uid, today.strftime("%Y-%m")),
        ).fetchall()
        out = []
        for (m,) in rows:
            phase = month_claim(conn, uid, m).phase(today)
            if phase in ("beleg_fehlt", "bereit"):
                out.append({"month": m, "phase": phase})
        return out

    @app.get("/api/review")
    def api_review(user: User) -> list[dict]:
        """Verspätete Reisen zum Prüfen. Alle Listen für die Oberfläche: neueste zuerst."""
        with db.connect() as conn:
            return repo.list_review(conn, user.id)[::-1]

    @app.get("/api/review/recommend")
    def api_recommend(user: User, month: str | None = None) -> list[dict]:
        """KI-Knopf: Auswahl aus der Prüfliste eines Monats, gestützt auf die Bestätigungen dieses Monats."""
        month = check_month(month)
        with db.connect() as conn:
            confirmed = repo.list_confirmed(conn, user.id, month)
            proposed = [j for j in repo.list_review(conn, user.id) if j["planned_dep"].startswith(month)]
            target = math.ceil(month_claim(conn, user.id, month).min_for_cap * 1.07)
        day = to_berlin(clock.now()).day
        return recommend.run(confirmed, proposed, day=day, target=target)

    @app.post("/api/review/accept-many", status_code=204)
    def api_accept_many(user: User, body: JourneysIn) -> None:
        """Mehrere Reisen auf einmal bestätigen: alle oder keine."""
        with db.connect() as conn:
            found = {j["id"]: j for j in repo.list_review(conn, user.id)}
            if any(i not in found for i in body.ids):
                raise HTTPException(409, "Die Liste hat sich geändert, bitte noch einmal vorschlagen lassen")
            for i in body.ids:
                confirm(conn, user.id, found[i])

    def open_journey(conn, uid: int, key: str) -> dict:
        j = next((j for j in repo.list_review(conn, uid) if j["id"] == key), None)
        if j is None:
            raise HTTPException(404, "Diese Reise ist schon erledigt")
        return j

    def edited(conn, uid: int, body: JourneyIn) -> dict:
        e = journeys.edit(conn, uid, body.id, body.planned, body.actual, body.end, body.start)
        if e is None:
            raise HTTPException(410, "Die Zugdaten dieser Reise sind nicht mehr gespeichert")
        return e

    @app.post("/api/review/edit")
    def api_edit(user: User, body: JourneyIn) -> dict:
        """Reise mit anderen Zügen oder anderem Ausstieg durchrechnen, ohne etwas zu speichern."""
        with db.connect() as conn:
            open_journey(conn, user.id, body.id)
            return edited(conn, user.id, body)

    @app.post("/api/review/accept")
    def api_accept(user: User, body: JourneyIn) -> dict:
        """✓: Die Reise wird ein Fall im Monat, mit der Verspätung am Ziel."""
        with db.connect() as conn:
            j = open_journey(conn, user.id, body.id)
            if body.changed:
                e = edited(conn, user.id, body)
                same = all(
                    want is None or want == got
                    for wanted, used in ((body.planned, e["planned"]), (body.actual, e["actual"]))
                    for want, got in zip_longest(wanted or [], used if wanted else [])
                )
                if not same or (body.end is not None and body.end != e["end"]):
                    raise HTTPException(409, "Diese Züge passen nicht zusammen")
                j = e["journey"]
                if j["arr_delay_min"] < claim.MIN_CASE_MIN:
                    raise HTTPException(422, f"Am Ziel unter {claim.MIN_CASE_MIN} min zu spät")
            return {"confirmed_id": confirm(conn, user.id, j), "month": j["planned_dep"][:7]}

    def confirm(conn, uid: int, j: dict, replaces: list[int] | None = None) -> int:
        try:
            return repo.replace_confirmed(conn, uid, replaces or [], j, clock.now())
        except (repo.DuplicateCase, repo.ClaimSent) as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/api/review/reject", status_code=204)
    def api_reject(user: User, body: JourneyIn) -> None:
        with db.connect() as conn:
            if not repo.reject_journey(conn, user.id, body.id):
                raise HTTPException(404, "Diese Reise ist schon erledigt")

    # --- Einchecken ---
    def live_group(conn, uid: int, trip_id: str) -> live.Group:
        g = live.find(conn, uid, trip_id, clock.now())
        if g is None:
            raise HTTPException(404, "Diese Fahrt gibt es nicht mehr")
        return g

    @app.get("/api/live")
    def api_live(user: User, a: Annotated[str, Query(alias="from")], b: Annotated[str, Query(alias="to")]):
        """Verbindungen von Start bis Ziel (EVA), die gerade unterwegs sind, früheste Abfahrt zuerst.
        Ohne die, für deren Zeit schon eine Fahrt im Monat steht."""
        now = clock.now()
        with db.connect() as conn:
            rows = [live.row(g, now) for g in live.groups(conn, user.id, a, b, now)]
            done = [claim.span(c) for c in repo.list_confirmed(conn, user.id)]
        times = datetime.fromisoformat
        return [
            r
            for r in rows
            if not any(times(r["planned_dep"]) < hi and lo < times(r["planned_arr"]) for lo, hi in done)
        ]

    @app.get("/api/live/trip")
    def api_live_trip(user: User, id: str) -> dict:
        """Eine Verbindung mit den Fragen, die vor dem Einchecken noch offen sind"""
        with db.connect() as conn:
            g = live_group(conn, user.id, id)
        first, last = g.trips[0].route.edges[0], g.trips[0].route.edges[-1]
        return {
            "trip": live.row(g, clock.now()),
            "from": {"eva": first.from_eva, "name": first.from_name},
            "to": {"eva": last.to_eva, "name": last.to_name},
            "questions": live.questions(g.trips),
        }

    @app.get("/api/checkins")
    def api_checkins(user: User) -> list[dict]:
        with db.connect() as conn:
            return checkins.listing(conn, user.id, clock.now())

    @app.post("/api/checkins")
    def api_check_in(user: User, body: CheckinIn) -> dict:
        now = clock.now()
        with db.connect() as conn:
            trip = live.choose(live_group(conn, user.id, body.trip).trips, body.answers)
            if trip is None:
                raise HTTPException(422, "Da ist noch eine Frage offen")
            try:
                new = checkins.check_in(conn, user.id, trip, now)
                result = checkins.settle(conn, user.id, new, now)
            except (checkins.Overlap, repo.DuplicateCase, repo.ClaimSent) as e:
                raise HTTPException(409, str(e)) from e
            if result:
                return {"checkin": None, "result": result}
            c = next(c for c in checkins.listing(conn, user.id, now) if c["id"] == new)
            return {"checkin": c, "result": None}

    @app.get("/api/past")
    def api_past(
        user: User, a: Annotated[str, Query(alias="from")], b: Annotated[str, Query(alias="to")], day: date
    ) -> list[dict]:
        """Suche: verspätete Verbindungen eines Tages, die noch nicht im Monat stehen"""
        now = clock.now()
        with db.connect() as conn:
            check_open(conn, user.id, day)
            return checkins.past(conn, user.id, a, b, day, now)

    def check_open(conn, uid: int, day: date) -> None:
        if f"{day:%Y-%m}" in repo.sent_months(conn, uid):
            raise HTTPException(409, "Der Antrag für diesen Monat ist schon verschickt")

    @app.post("/api/manual")
    def api_manual(user: User, body: ManualIn) -> dict:
        """Fahrt von Hand eintragen, Zug für Zug"""
        now = clock.now()
        with db.connect() as conn:
            check_open(conn, user.id, body.day)

            def station(eva: str) -> tuple[str, str]:
                name = repo.station_name(conn, eva)
                if name is None:
                    raise HTTPException(422, "Diesen Bahnhof gibt es nicht")
                return eva, name

            steps = [manual.Step(s.line, s.dep, station(s.to), s.arr, s.delay_min) for s in body.steps]
            try:
                j = manual.journey(body.day, station(body.start), steps, body.planned_arr, now)
            except manual.Invalid as e:
                raise HTTPException(422, str(e)) from e
            confirm(conn, user.id, j)
            if body.checkin is not None:
                checkins.remove(conn, user.id, body.checkin)
            return {"delay_min": j["arr_delay_min"], "month": j["planned_dep"][:7]}

    @app.delete("/api/checkins/{checkin_id}", status_code=204)
    def api_check_out(user: User, checkin_id: int) -> None:
        """Doch nicht gefahren, oder die Meldung über den Eintrag ist gelesen"""
        with db.connect() as conn:
            if not checkins.remove(conn, user.id, checkin_id):
                raise HTTPException(404, "Diese Fahrt ist schon erledigt")

    @app.post("/api/checkins/{checkin_id}/arrival")
    def api_arrival(user: User, checkin_id: int, body: ArrivalIn) -> dict:
        with db.connect() as conn:
            r = checkins.answer(conn, user.id, checkin_id, body.arrival, clock.now())
            if r is None:
                raise HTTPException(404, "Diese Fahrt ist schon erledigt")
            return r

    @app.get("/api/corrections")
    def api_corrections(user: User) -> list[dict]:
        """Früher einzeln bestätigte Züge, die zu einer Reise mit Umstieg gehören: alt und neu."""
        with db.connect() as conn:
            return journeys.corrections(conn, user.id, clock.now())

    @app.post("/api/corrections", status_code=204)
    def api_correct(user: User, body: CorrectionIn) -> None:
        with db.connect() as conn:
            found = journeys.corrections(conn, user.id, clock.now())
            c = next((c for c in found if c["journey"]["id"] == body.id), None)
            if c is None:
                raise HTTPException(404, "Schon erledigt")
            ids = [r["id"] for r in c["replaces"]]
            if body.accept:
                confirm(conn, user.id, c["journey"], ids)
            else:
                repo.keep_confirmed(conn, user.id, ids)

    @app.get("/api/delays")
    def api_delays(user: User, month: str | None = None) -> dict:
        """Bestätigte Fälle eines Monats (Grundlage für den Antrag)."""
        month = check_month(month)
        with db.connect() as conn:
            return {"month": month, "cases": repo.list_confirmed(conn, user.id, month)[::-1]}

    @app.delete("/api/delays/{confirmed_id}", status_code=204)
    def api_delete_delay(user: User, confirmed_id: int) -> None:
        with db.connect() as conn:
            try:
                found = repo.delete_confirmed(conn, user.id, confirmed_id)
            except repo.ClaimSent as e:
                raise HTTPException(409, str(e)) from e
            if not found:
                raise HTTPException(404, "Fahrt nicht gefunden")

    def claim_summary(conn, uid: int, month: str) -> dict:
        c = month_claim(conn, uid, month)
        row = repo.get_claim(conn, uid, month)
        today = to_berlin(clock.now()).date()
        return {
            "month": month,
            "phase": c.phase(today, sent=bool(row and row["sent_at"])),
            "cases": len(c.cases),
            "skipped": [{"id": s.id, "reason": s.reason} for s in c.skipped],
            "total_min": c.total_min,
            "units": c.units,
            "unit_min": claim.UNIT_MIN,
            "rate_cents": claim.RATE_CENTS,
            "raw_cents": c.raw_cents,
            "payable_cents": c.payable_cents,
            "cap_cents": c.cap_cents,
            "bagatelle_cents": claim.BAGATELLE_CENTS,
            "due": c.due,
            "cap_reached": c.cap_reached,
            "min_for_due": c.min_for_due,
            "min_for_cap": c.min_for_cap,
            "price": {"cents": c.price.cents, "source": c.price.source, "from_month": c.price.from_month},
            "receipt": repo.receipt_info(conn, uid, month),
            "sendable_from": c.sendable_from.isoformat(),
            "expires": c.expires.isoformat(),
            "prepared": None if row is None else {"reason": row["reason"], "at": row["prepared_at"]},
            "sent_at": row["sent_at"] if row else None,
        }

    @app.get("/api/claim")
    def api_claim(user: User, month: str | None = None) -> dict:
        """Anspruch eines Monats: Fortschritt zur Auszahlungsgrenze (über 4 €) und zur Obergrenze (25 %)."""
        month = check_month(month)
        with db.connect() as conn:
            return claim_summary(conn, user.id, month)

    def prepared_claim(user: Account, month: str) -> claim.Claim:
        with db.connect() as conn:
            if repo.get_claim(conn, user.id, month) is None:
                raise HTTPException(404, "Für diesen Monat ist noch kein Antrag vorbereitet")
            return month_claim(conn, user.id, month)

    @app.get("/api/claim/package")
    def api_claim_package(user: User, month: str | None = None) -> dict:
        """Antrag mit Platzhaltern statt Profil; der Browser setzt das Profil ein und füllt aus."""
        month = check_month(month)
        c = prepared_claim(user, month)
        with db.connect() as conn:
            info = repo.receipt_info(conn, user.id, month)
            file = repo.receipt_file(conn, user.id, month)
        receipt = None if info is None else {**info, "sha256": package.sha256(file["data"])}
        return package.build(c, to_berlin(clock.now()).date(), receipt, settings.claim_to)

    @app.get("/api/claim/template")
    def api_claim_template(_: User) -> Response:
        """Leeres EU-Antragsformular (Vorlage zum Ausfüllen im Browser)."""
        return Response(euform.template(), media_type="application/pdf")

    @app.put("/api/receipts/{month}", status_code=201)
    async def api_put_receipt(
        user: User, request: Request, month: str, filename: str, price_cents: int | None = None
    ) -> dict:
        """Rechnung hochladen: Datei als Body (Content-Type = Dateityp), gezahlter Preis in Cent.

        Ohne Preis gilt der bisherige: der Preis der letzten Rechnung, sonst der reguläre Preis."""
        month = check_month(month)
        if price_cents is None:
            with db.connect() as conn:
                price_cents = claim.price_for(month, repo.receipt_prices(conn, user.id)).cents
        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype not in RECEIPT_TYPES:
            raise HTTPException(415, "Nur PDF, JPG, PNG, GIF oder TIF")
        if not 100 <= price_cents <= 20_000:
            raise HTTPException(422, "Preis zwischen 1 € und 200 € angeben")
        data = await request.body()
        if not data:
            raise HTTPException(422, "Leere Datei")
        if len(data) > RECEIPT_MAX_BYTES:
            raise HTTPException(413, "Datei größer als 5 MB")
        name = re.sub(r"[^\w.\- ]", "_", filename).strip() or f"Rechnung-{month}{RECEIPT_TYPES[ctype]}"
        with db.connect() as conn:
            repo.save_receipt(conn, user.id, month, price_cents, name[:120], ctype, data, clock.now())
            return repo.receipt_info(conn, user.id, month)

    @app.post("/api/receipts/{month}/price")
    def api_receipt_price(user: User, month: str, p: PriceIn) -> dict:
        month = check_month(month)
        if not 100 <= p.price_cents <= 20_000:
            raise HTTPException(422, "Preis zwischen 1 € und 200 € angeben")
        with db.connect() as conn:
            if not repo.set_receipt_price(conn, user.id, month, p.price_cents):
                raise HTTPException(404, "Für diesen Monat ist keine Rechnung hochgeladen")
            return repo.receipt_info(conn, user.id, month)

    @app.get("/api/receipts/{month}/file")
    def api_receipt_file(user: User, month: str) -> Response:
        month = check_month(month)
        with db.connect() as conn:
            r = repo.receipt_file(conn, user.id, month)
        if r is None:
            raise HTTPException(404, "Keine Rechnung für diesen Monat")
        return Response(
            r["data"],
            media_type=r["content_type"],
            headers={"Content-Disposition": f'inline; filename="{r["filename"]}"'},
        )

    @app.delete("/api/receipts/{month}", status_code=204)
    def api_delete_receipt(user: User, month: str) -> None:
        month = check_month(month)
        with db.connect() as conn:
            if not repo.delete_receipt(conn, user.id, month):
                raise HTTPException(404, "Keine Rechnung für diesen Monat")

    @app.get("/api/watches")
    def api_watches(user: User) -> list[dict]:
        with db.connect() as conn:
            return repo.list_watches(conn, user.id)

    @app.get("/api/routes")
    def api_routes(user: User) -> dict:
        """Routen des Nutzers; `suggestions` nur, solange es Strecken ohne Route gibt (von früher)."""
        with db.connect() as conn:
            return {"routes": repo.list_routes(conn, user.id), "suggestions": suggest_routes(conn, user.id)}

    @app.post("/api/routes", status_code=201)
    def api_add_route(user: User, r: RouteIn) -> dict:
        return {"id": add_route(user, r)}

    @app.delete("/api/routes/{route_id}", status_code=204)
    def api_delete_route(user: User, route_id: int) -> None:
        with db.connect() as conn:
            if not repo.remove_route(conn, user.id, route_id):
                raise HTTPException(404, "Route nicht gefunden")

    @app.post("/api/routes/dismiss", status_code=204)
    def api_dismiss_suggestion(user: User, r: RouteIn) -> None:
        """Vorschlag verwerfen: seine Strecken beenden, soweit sie zu keiner Route gehören."""
        with db.connect() as conn:
            repo.end_unneeded(conn, user.id, repo.route_legs(r.stops, r.both))

    @app.get("/api/stations")
    def api_stations(_: User, q: Annotated[str, Query(min_length=2)]) -> list[dict]:
        with db.connect() as conn:
            return [dict(r) for r in repo.search_stations(conn, q)]

    @app.get("/api/connections")
    def api_connections(_: User, from_eva: str, to_eva: str, direction: Direction = "both") -> dict:
        """Nahverkehrszüge zwischen A und B je Richtung (fwd: A->B, back: B->A), je Linie zusammengefasst."""
        return connections(from_eva, to_eva, direction)

    return app
