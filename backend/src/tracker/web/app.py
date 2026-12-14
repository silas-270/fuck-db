"""Web: reine JSON-API. Das Dashboard ist ein eigenes, statisches Frontend (../frontend, Next.js)."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from tracker import claim, euform, repo
from tracker.clock import Clock, to_berlin
from tracker.config import Settings
from tracker.db import Database, dt
from tracker.engine.claims import month_claim
from tracker.model import Kind, coupled_through, norm_line
from tracker.smart.chains import smart_review
from tracker.source.base import Source, SourceError
from tracker.web import auth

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


_basic = HTTPBasic(auto_error=False)


def require_user(request: Request, creds: Annotated[HTTPBasicCredentials | None, Depends(_basic)]) -> str:
    settings: Settings = request.app.state.settings
    if not settings.dashboard_password_hash:
        return "demo"  # nur im Demo-Modus erlaubt, siehe Settings.check
    if creds and auth.check(
        creds.username, creds.password, settings.dashboard_user, settings.dashboard_password_hash
    ):
        return creds.username
    # Bewusst ohne WWW-Authenticate: Das Frontend hat ein eigenes Login, kein Browser-Popup.
    raise HTTPException(401, "Login erforderlich")


User = Annotated[str, Depends(require_user)]


Direction = Literal["fwd", "back", "both"]


class PriceIn(BaseModel):
    price_cents: int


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
    app.add_middleware(  # Frontend liegt auf einer anderen Origin (GitHub Pages)
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        max_age=600,
    )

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
        """Zustand für den Kopf des Dashboards; `now` ist die Uhr des Trackers (Demo: Zeitraffer)."""
        with db.connect() as conn:
            st = repo.status(conn)
        return {**st, "now": to_berlin(clock.now()).isoformat(), "demo": settings.demo}

    @app.get("/api/profile")
    def api_profile(_: User) -> dict:
        return settings.profile.public()

    @app.get("/api/review")
    def api_review(_: User) -> list[dict]:
        with db.connect() as conn:
            return repo.list_review(conn)

    @app.get("/api/review/routes")
    def api_review_routes(_: User) -> list[dict]:
        """Smarter Modus: offene Fälle als Ketten über ganze Routen (mit Umstiegen)."""
        with db.connect() as conn:
            return smart_review(conn)

    @app.post("/api/review/{case_id}/accept")
    def api_accept(_: User, case_id: int) -> dict:
        try:
            with db.connect() as conn:
                cid = repo.accept_case(conn, case_id, clock.now())
        except repo.DuplicateCase as e:
            raise HTTPException(409, str(e)) from e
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

    def claim_summary(conn, month: str) -> dict:
        c = month_claim(conn, month)
        row = repo.get_claim(conn, month)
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
            "receipt": repo.receipt_info(conn, month),
            "sendable_from": c.sendable_from.isoformat(),
            "expires": c.expires.isoformat(),
            "prepared": None if row is None else {"reason": row["reason"], "at": row["prepared_at"]},
            "sent_at": row["sent_at"] if row else None,
        }

    @app.get("/api/claim")
    def api_claim(_: User, month: str | None = None) -> dict:
        """Anspruch eines Monats: Fortschritt zur Auszahlungsgrenze (über 4 €) und zur Obergrenze (25 %)."""
        month = check_month(month)
        with db.connect() as conn:
            return claim_summary(conn, month)

    @app.get("/api/claim/draft")
    def api_claim_draft(_: User, month: str | None = None) -> dict:
        """Text des Antrags (IBAN maskiert). Gibt es erst, wenn der Antrag vorbereitet ist."""
        month = check_month(month)
        with db.connect() as conn:
            if repo.get_claim(conn, month) is None:
                raise HTTPException(404, "Für diesen Monat ist noch kein Antrag vorbereitet")
            c = month_claim(conn, month)
            receipt = repo.receipt_info(conn, month)
        return claim.render(c, settings.profile, receipt["filename"] if receipt else None)

    def prepared_claim(month: str) -> claim.Claim:
        with db.connect() as conn:
            if repo.get_claim(conn, month) is None:
                raise HTTPException(404, "Für diesen Monat ist noch kein Antrag vorbereitet")
            return month_claim(conn, month)

    def inline(data: bytes, media_type: str, filename: str) -> Response:
        return Response(
            data, media_type=media_type, headers={"Content-Disposition": f'inline; filename="{filename}"'}
        )

    @app.get("/api/claim/form")
    def api_claim_form(_: User, month: str | None = None) -> Response:
        """Ausgefülltes EU-Antragsformular (Vorschau: IBAN maskiert, Datum heute)."""
        month = check_month(month)
        c = prepared_claim(month)
        names = claim.attachment_names(month, None)
        pdf = euform.fill(c, settings.profile, to_berlin(clock.now()).date(), names["appendix"])
        return inline(pdf, "application/pdf", names["form"])

    @app.get("/api/claim/appendix")
    def api_claim_appendix(_: User, month: str | None = None) -> Response:
        """Anlage: Aufstellung aller Fahrten als Text."""
        month = check_month(month)
        c = prepared_claim(month)
        text = euform.appendix(c, settings.profile).encode("utf-8")
        return inline(text, "text/plain; charset=utf-8", claim.attachment_names(month, None)["appendix"])

    @app.put("/api/receipts/{month}", status_code=201)
    async def api_put_receipt(
        _: User, request: Request, month: str, filename: str, price_cents: int | None = None
    ) -> dict:
        """Rechnung hochladen: Datei als Body (Content-Type = Dateityp), gezahlter Preis in Cent.

        Ohne Preis gilt der bisherige: der Preis der letzten Rechnung, sonst der reguläre Preis."""
        month = check_month(month)
        if price_cents is None:
            with db.connect() as conn:
                price_cents = claim.price_for(month, repo.receipt_prices(conn)).cents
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
            repo.save_receipt(conn, month, price_cents, name[:120], ctype, data, clock.now())
            return repo.receipt_info(conn, month)

    @app.post("/api/receipts/{month}/price")
    def api_receipt_price(_: User, month: str, p: PriceIn) -> dict:
        month = check_month(month)
        if not 100 <= p.price_cents <= 20_000:
            raise HTTPException(422, "Preis zwischen 1 € und 200 € angeben")
        with db.connect() as conn:
            if not repo.set_receipt_price(conn, month, p.price_cents):
                raise HTTPException(404, "Für diesen Monat ist keine Rechnung hochgeladen")
            return repo.receipt_info(conn, month)

    @app.get("/api/receipts/{month}/file")
    def api_receipt_file(_: User, month: str) -> Response:
        month = check_month(month)
        with db.connect() as conn:
            r = repo.receipt_file(conn, month)
        if r is None:
            raise HTTPException(404, "Keine Rechnung für diesen Monat")
        return Response(
            r["data"],
            media_type=r["content_type"],
            headers={"Content-Disposition": f'inline; filename="{r["filename"]}"'},
        )

    @app.delete("/api/receipts/{month}", status_code=204)
    def api_delete_receipt(_: User, month: str) -> None:
        month = check_month(month)
        with db.connect() as conn:
            if not repo.delete_receipt(conn, month):
                raise HTTPException(404, "Keine Rechnung für diesen Monat")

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

    return app
