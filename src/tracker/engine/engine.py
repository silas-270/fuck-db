"""Ein Takt der Überwachung. Alle Fälligkeiten stehen in der DB, daher neustartfest.

tick():
  1. Abfragen  – fällige Strecken (festes Intervall): alle Halte der Teilstrecke A..B
  2. Ingest    – passende Tafeleinträge (Linie + Fahrtrichtung) in runs/run_stops schreiben
  3. Bewerten  – laufendes Maximum aus *echten* Werten fortschreiben (sinkt nie)
  4. Abschluss – Fahrt endet mit echter Ankunft an B; Maximum >= Grenzwert -> Fall in die Prüfliste
  5. Aufräumen – alte geschlossene Fahrten ohne offenen Fall löschen
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from tracker import repo
from tracker.clock import Clock, to_berlin
from tracker.config import Settings
from tracker.db import Database, dt, ts
from tracker.model import Kind, StopEvent, TimeType, Watch, coupled_through
from tracker.source.base import AuthError, Source, SourceError

log = logging.getLogger(__name__)


@dataclass
class TickReport:
    now: datetime
    queried: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    auth_error: bool = False
    events: int = 0
    new_runs: int = 0
    closed: int = 0
    cases: int = 0
    purged: int = 0


class Engine:
    def __init__(self, db: Database, source: Source, clock: Clock, settings: Settings) -> None:
        self.db = db
        self.source = source
        self.clock = clock
        self.s = settings

    # ------------------------------------------------------------------ tick
    def tick(self) -> TickReport:
        now = self.clock.now()
        rep = TickReport(now)
        with self.db.connect() as conn:
            watches = repo.active_watches(conn)
        due = [w for w, nxt in watches if nxt <= now]
        stations = sorted({eva for w in due for eva in w.evas})

        events = self._fetch(stations, now, rep)

        with self.db.connect() as conn:
            touched = self._ingest(conn, due, events, now, rep)
            for w in due:
                repo.set_next_collect(conn, w.id, self.next_slot(w, now))
            for run_id in touched:
                self._evaluate(conn, run_id)
            self._finalize(conn, now, rep)
            rep.purged = repo.purge(conn, now - self.s.purge_after)
            if rep.failed or rep.auth_error:
                repo.heartbeat_error(
                    conn, "source", "; ".join(f"{k}: {v}" for k, v in sorted(rep.failed.items())), now
                )
            if stations and len(rep.failed) < len(stations):
                repo.heartbeat_ok(conn, "source", now)
            repo.heartbeat_ok(conn, "tick", now)
        return rep

    def next_slot(self, w: Watch, now: datetime) -> datetime:
        """Nächster Abfragezeitpunkt nach `now` im festen Raster der Strecke.

        Jede Strecke (Paar aus Hin- und Rückrichtung) hat einen festen Versatz im Intervall, so
        verteilen sich die Anfragen über die 5 Minuten, statt alle im selben Takt rauszugehen.
        Hin- und Rückrichtung teilen den Versatz, weil sie dieselben Halte abfragen.
        """
        period = int(self.s.collect_interval.total_seconds())
        phase = ((w.pair_id or w.id) * 97) % period
        t = int(now.timestamp())
        wait = (phase - t) % period or period
        return now + timedelta(seconds=wait - (now.timestamp() - t))

    # ------------------------------------------------------------------ fetch
    def _fetch(self, stations: list[str], now: datetime, rep: TickReport) -> list[StopEvent]:
        start = now - self.s.board_lookback
        out: list[StopEvent] = []
        for eva in stations:
            if rep.auth_error:
                rep.failed[eva] = "auth"
                continue
            rep.queried.append(eva)
            try:
                out.extend(self.source.board(eva, start, self.s.board_window_min))
            except AuthError as e:
                log.error("Zugangsdaten ungültig: %s", e)
                rep.auth_error = True
                rep.failed[eva] = str(e) or "auth"
            except SourceError as e:
                log.warning("Tafel %s nicht abrufbar: %s", eva, e)
                rep.failed[eva] = str(e) or "error"
        rep.events = len(out)
        return out

    # ------------------------------------------------------------------ ingest
    def _ingest(
        self,
        conn: sqlite3.Connection,
        watches: list[Watch],
        events: list[StopEvent],
        now: datetime,
        rep: TickReport,
    ) -> set[int]:
        touched: set[int] = set()
        for w in watches:
            for ev in events:
                if not w.matches(ev):
                    continue
                # Flügelzug: Zugteile, die bis B gekuppelt sind, sind eine einzige Fahrt (ein Fall)
                parts = coupled_through(ev, w.evas[:-1])
                partners = [c.journey_id for c in parts if c.journey_id]
                run_id = repo.find_run(conn, w.id, ev, self.s.match_window, partners)
                if run_id is None:
                    # Nur eine Abfahrt belegt, dass B noch kommt; eine Ankunft verrät nur die Herkunft.
                    # Ankünfte hängen sich daher nur an bekannte Fahrten (sonst Fahrten, die B nie erreichen).
                    if ev.kind is not Kind.DEP:
                        continue
                    run_id = repo.create_run(conn, w, ev, now)
                    rep.new_runs += 1
                elif repo.get_run(conn, run_id).state == "closed":
                    continue  # abgeschlossen: nichts mehr ändern (Rückblick sieht die Fahrt noch)
                repo.upsert_stop(conn, run_id, ev, now)
                if parts:
                    repo.add_coupled(conn, run_id, ev, parts)
                touched.add(run_id)
        return touched

    # ------------------------------------------------------------------ evaluate
    def _evaluate(self, conn: sqlite3.Connection, run_id: int) -> None:
        run = repo.get_run(conn, run_id)
        rows: dict[str, dict[str, sqlite3.Row]] = {}
        for s in repo.run_stops(conn, run_id):
            rows.setdefault(s["eva"], {})[s["kind"]] = s
        dep_a = rows.get(run.from_eva, {}).get("dep")
        arr_b = rows.get(run.to_eva, {}).get("arr")

        # Wert je Halt: an A die Abfahrt, an B die Ankunft, dazwischen Ankunft (sonst Abfahrt)
        per_station: list[sqlite3.Row] = []
        for eva, ev in rows.items():
            if eva == run.from_eva:
                cands = [ev.get("dep")]
            elif eva == run.to_eva:
                cands = [ev.get("arr")]
            else:
                cands = [ev.get("arr"), ev.get("dep")]
            usable = [r for r in cands if r is not None and not r["cancelled"]]
            if usable:
                per_station.append(usable[0])

        planned = [dt(r["planned"]) for ev in rows.values() for r in ev.values()]
        start = dt(dep_a["planned"]) if dep_a else min(planned)
        end = dt(arr_b["planned"]) if arr_b else max(planned)
        fields: dict = {
            "planned_start": start,
            "planned_end": end,
            "service_date": to_berlin(start).date().isoformat(),
        }

        # Nur tatsächlich gemeldete Zeiten zählen; das Maximum sinkt nie
        real = [
            r for r in per_station if r["time_type"] == TimeType.REAL.value and r["delay_min"] is not None
        ]
        best = max(real, key=lambda r: (r["delay_min"], r["planned"]), default=None)
        if best is not None and (run.max_delay_eva is None or best["delay_min"] > run.max_delay_min):
            fields |= {
                "max_delay_min": best["delay_min"],
                "max_delay_eva": best["eva"],
                "max_delay_station": best["station_name"],
                "max_delay_planned": best["planned"],
            }
        if arr_b is not None:
            fields["end_delay_min"] = None if arr_b["cancelled"] else arr_b["delay_min"]
            fields["end_type"] = "CANCELLED" if arr_b["cancelled"] else arr_b["time_type"]
        repo.update_run(conn, run_id, **fields)

    # ------------------------------------------------------------------ finalize
    def _finalize(self, conn: sqlite3.Connection, now: datetime, rep: TickReport) -> None:
        for run in repo.open_runs(conn):
            reason = self._close_reason(run, now)
            if reason is None:
                continue
            repo.update_run(conn, run.id, state="closed", closed_at=now, close_reason=reason)
            rep.closed += 1
            if reason == "arrived" and self._is_case(conn, run):
                repo.create_case(conn, run.id, now)
                rep.cases += 1

    def _close_reason(self, run: repo.RunRow, now: datetime) -> str | None:
        if run.planned_end is None:
            return None
        if run.end_type == TimeType.REAL.value:
            return "arrived"
        if run.end_type == "CANCELLED" and now >= run.planned_end:
            return "cancelled"
        if now >= run.planned_end + self.s.close_timeout:
            return "timeout"  # nie echt angekommen: unsicher, daher kein Fall
        return None

    def _is_case(self, conn: sqlite3.Connection, run: repo.RunRow) -> bool:
        """Fall nur, wenn der Zug A wirklich bedient hat und das echte Maximum den Grenzwert erreicht."""
        dep_a = conn.execute(
            "SELECT cancelled FROM run_stops WHERE run_id = ? AND eva = ? AND kind = 'dep'",
            (run.id, run.from_eva),
        ).fetchone()
        return dep_a is not None and not dep_a["cancelled"] and run.max_delay_min >= self.s.case_threshold_min


__all__ = ["Engine", "TickReport", "ts"]
