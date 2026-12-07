"""Web: JSON-API + Dashboard mit drei Seiten (Prüfen, Strecken, Monat). Jinja + HTMX, kein Build-Schritt."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from importlib import resources
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from tracker import repo
from tracker.clock import Clock, to_berlin
from tracker.config import Settings
from tracker.db import Database, dt
from tracker.model import Kind, coupled_through, norm_line
from tracker.source.base import Source, SourceError
from tracker.web import auth

MONTH = re.compile(r"^\d{4}-\d{2}$")


_basic = HTTPBasic(auto_error=False)


def require_user(request: Request, creds: Annotated[HTTPBasicCredentials | None, Depends(_basic)]) -> str:
    settings: Settings = request.app.state.settings
    if not settings.dashboard_password_hash:
        return "demo"  # nur im Demo-Modus erlaubt, siehe Settings.check
    if creds and auth.check(
        creds.username, creds.password, settings.dashboard_user, settings.dashboard_password_hash
    ):
        return creds.username
    raise HTTPException(401, "Login erforderlich", headers={"WWW-Authenticate": "Basic"})


User = Annotated[str, Depends(require_user)]


Direction = Literal["fwd", "back", "both"]


class WatchIn(BaseModel):
    from_eva: str
    to_eva: str
    direction: Direction = "both"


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


def create_app(settings: Settings, db: Database, source: Source, clock: Clock) -> FastAPI:
    settings.check()

    app = FastAPI(title="Verspätungs-Tracker", docs_url="/api/docs", redoc_url=None)
    app.state.settings = settings
    templates = Jinja2Templates(directory=str(resources.files("tracker").joinpath("web/templates")))
    templates.env.filters["local"] = lambda s: to_berlin(dt(s)).strftime("%d.%m. %H:%M") if s else ""
    templates.env.filters["hm"] = lambda s: s[11:16] if s else "–"
    templates.env.filters["date"] = lambda s: f"{s[8:10]}.{s[5:7]}.{s[0:4]}" if s else ""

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

    def add_watch(w: WatchIn) -> list[int]:
        """Strecke(n) anlegen. Die Halte kommen live aus den Tafeln; ohne Nahverkehrszug kein Anlegen."""
        legs = connections(w.from_eva, w.to_eva, w.direction)
        for lg in legs.values():
            if not lg["lines"]:
                raise HTTPException(
                    422, f"Keine Nahverkehrszüge von {lg['from_name']} nach {lg['to_name']} gefunden"
                )
        with db.connect() as conn:
            return repo.add_watches(
                conn,
                [
                    (
                        [(s["eva"], s["name"]) for s in lg["stops"]],
                        ", ".join(g["line_name"] for g in lg["lines"]),
                    )
                    for lg in legs.values()
                ],
                clock.now(),
            )

    # ------------------------------------------------------------------ JSON-API
    @app.get("/health")
    def health() -> dict:
        with db.connect() as conn:
            st = repo.status(conn)
        tick = st["heartbeat"].get("tick", {}).get("last_ok_at")
        stale = tick is None or clock.now() - dt(tick) > timedelta(minutes=5)
        return {"ok": True, "last_tick": tick, "tick_stale": stale}

    @app.get("/api/status")
    def api_status(_: User) -> dict:
        with db.connect() as conn:
            return repo.status(conn)

    @app.get("/api/profile")
    def api_profile(_: User) -> dict:
        return settings.profile.public()

    @app.get("/api/review")
    def api_review(_: User) -> list[dict]:
        with db.connect() as conn:
            return repo.list_review(conn)

    @app.post("/api/review/{case_id}/accept")
    def api_accept(_: User, case_id: int) -> dict:
        with db.connect() as conn:
            cid = repo.accept_case(conn, case_id, clock.now())
        if cid is None:
            raise HTTPException(404, "Fall nicht gefunden")
        return {"confirmed_id": cid}

    @app.post("/api/review/{case_id}/reject", status_code=204)
    def api_reject(_: User, case_id: int) -> None:
        with db.connect() as conn:
            if not repo.reject_case(conn, case_id):
                raise HTTPException(404, "Fall nicht gefunden")

    @app.get("/api/delays")
    def api_delays(_: User, month: str | None = None) -> dict:
        """Bestätigte Fälle eines Monats (Grundlage für den Antrag)."""
        month = check_month(month)
        with db.connect() as conn:
            return {"month": month, "cases": repo.list_confirmed(conn, month)}

    @app.get("/api/watches")
    def api_watches(_: User) -> list[dict]:
        with db.connect() as conn:
            return repo.list_watches(conn)

    @app.post("/api/watches", status_code=201)
    def api_add_watch(_: User, w: WatchIn) -> dict:
        ids = add_watch(w)
        with db.connect() as conn:
            pid = conn.execute("SELECT pair_id FROM watches WHERE id = ?", (ids[0],)).fetchone()[0]
        return {"id": pid, "watch_ids": ids}

    @app.delete("/api/watches/{pair_id}", status_code=204)
    def api_delete_watch(_: User, pair_id: int) -> None:
        with db.connect() as conn:
            if not repo.remove_pair(conn, pair_id, clock.now()):
                raise HTTPException(404, "Strecke nicht gefunden")

    @app.get("/api/stations")
    def api_stations(_: User, q: Annotated[str, Query(min_length=2)]) -> list[dict]:
        with db.connect() as conn:
            return [dict(r) for r in repo.search_stations(conn, q)]

    @app.get("/api/connections")
    def api_connections(_: User, from_eva: str, to_eva: str, direction: Direction = "both") -> dict:
        """Nahverkehrszüge zwischen A und B je Richtung (fwd: A->B, back: B->A), je Linie zusammengefasst."""
        return connections(from_eva, to_eva, direction)

    # ------------------------------------------------------------------ Dashboard
    def page(request: Request, name: str, **ctx) -> HTMLResponse:
        with db.connect() as conn:
            n_review = repo.review_count(conn)
        return templates.TemplateResponse(request, name, {"demo": settings.demo, "n_review": n_review, **ctx})

    @app.get("/", response_class=HTMLResponse)
    def review_page(request: Request, _: User) -> HTMLResponse:
        with db.connect() as conn:
            cases = repo.list_review(conn)
            st = repo.status(conn)
        return page(
            request,
            "index.html",
            nav="review",
            cases=cases,
            status=st,
            now=to_berlin(clock.now()).strftime("%d.%m.%Y %H:%M"),
        )

    @app.get("/strecken", response_class=HTMLResponse)
    def watches_page(request: Request, _: User) -> HTMLResponse:
        with db.connect() as conn:
            watches = repo.list_watches(conn)
        return page(request, "watches.html", nav="watches", watches=watches)

    @app.get("/monat", response_class=HTMLResponse)
    def month_page(request: Request, _: User, month: str | None = None) -> HTMLResponse:
        month = check_month(month)
        with db.connect() as conn:
            cases = repo.list_confirmed(conn, month)
        return page(request, "month.html", nav="month", month=month, cases=cases, profile=settings.profile)

    @app.post("/ui/review/{case_id}/{action}", response_class=HTMLResponse)
    def ui_review(request: Request, _: User, case_id: int, action: Literal["accept", "reject"]) -> Response:
        with db.connect() as conn:
            ok = (
                repo.accept_case(conn, case_id, clock.now()) is not None
                if action == "accept"
                else repo.reject_case(conn, case_id)
            )
            n = repo.review_count(conn)
        if not ok:
            raise HTTPException(404, "Fall nicht gefunden")
        # Karte verschwindet (leerer Inhalt), Zähler in der Navigation wird per OOB aktualisiert
        return templates.TemplateResponse(request, "_review_count.html", {"n_review": n, "oob": True})

    @app.get("/ui/stations", response_class=HTMLResponse)
    def ui_stations(
        request: Request, _: User, q: str = "", field: Literal["from", "to"] = "from"
    ) -> HTMLResponse:
        rows = []
        if len(q.strip()) >= 2:
            with db.connect() as conn:
                rows = repo.search_stations(conn, q, limit=8)
        return templates.TemplateResponse(request, "_stations.html", {"stations": rows, "field": field})

    @app.get("/ui/connections", response_class=HTMLResponse)
    def ui_connections(request: Request, _: User, from_eva: str, to_eva: str) -> HTMLResponse:
        try:
            legs, error = connections(from_eva, to_eva), None
        except HTTPException as e:
            legs, error = {}, e.detail
        return templates.TemplateResponse(
            request,
            "_connections.html",
            {"legs": legs, "error": error, "from_eva": from_eva, "to_eva": to_eva, "demo": settings.demo},
        )

    @app.post("/ui/watches")
    def ui_add_watch(
        _: User,
        from_eva: Annotated[str, Form()],
        to_eva: Annotated[str, Form()],
        direction: Annotated[Direction, Form()] = "both",
    ) -> RedirectResponse:
        add_watch(WatchIn(from_eva=from_eva, to_eva=to_eva, direction=direction))
        return RedirectResponse("/strecken", status_code=303)

    @app.post("/ui/watches/{pair_id}/delete")
    def ui_delete_watch(_: User, pair_id: int) -> RedirectResponse:
        with db.connect() as conn:
            repo.remove_pair(conn, pair_id, clock.now())
        return RedirectResponse("/strecken", status_code=303)

    return app
