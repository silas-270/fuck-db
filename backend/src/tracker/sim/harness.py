"""Test-/Demo-Harness: Engine + Simulation + DB auf einer virtuellen Uhr."""

from __future__ import annotations

from datetime import datetime, timedelta

from tracker import accounts, repo
from tracker.clock import FakeClock
from tracker.config import Settings
from tracker.db import Database
from tracker.engine.engine import Engine, TickReport
from tracker.sim.world import SimLine, SimSource, World


class Harness:
    def __init__(self, db: Database, clock: FakeClock, world: World, settings: Settings) -> None:
        self.db = db
        self.clock = clock
        self.world = world
        self.settings = settings
        self.source = SimSource(world)
        self.engine = Engine(db, self.source, clock, settings)
        self.reports: list[TickReport] = []
        with db.connect() as conn:  # alle Strecken des Harness gehören diesem Nutzer (erster Admin)
            self.user_id = accounts.create_user(conn, "Test", clock.now(), is_admin=True).id

    # --- Aufbau ---------------------------------------------------------------
    def register_stations(self) -> None:
        with self.db.connect() as conn:
            repo.upsert_stations(conn, [(s.eva, s.name) for s in self.world.stations])

    def watch(
        self, line: SimLine, frm: str | None = None, to: str | None = None, direction: str = "fwd"
    ) -> int:
        """Strecke `frm` -> `to` mit den Halten dieser Linie (Default: ganze Linie). Die Strecke selbst
        ist linienunabhängig: Jeder Nahverkehrszug, der beide Bahnhöfe bedient, zählt. Gibt pair_id zurück."""
        self.register_stations()
        names = [s.name for s in line.stations]
        i = names.index(frm) if frm else 0
        j = names.index(to) if to else len(names) - 1
        if i >= j:
            raise ValueError("frm muss in Fahrtrichtung vor to liegen")
        stops = [(s.eva, s.name) for s in line.stations[i : j + 1]]
        legs = {"fwd": [stops], "back": [stops[::-1]], "both": [stops, stops[::-1]]}[direction]
        with self.db.connect() as conn:
            ids = repo.add_watches(conn, self.user_id, [(leg, line.name) for leg in legs], self.clock.now())
            return conn.execute("SELECT pair_id FROM watches WHERE id = ?", (ids[0],)).fetchone()[0]

    def unwatch(self, pair_id: int) -> None:
        with self.db.connect() as conn:
            repo.remove_pair(conn, self.user_id, pair_id, self.clock.now())

    def restart(self) -> None:
        """Simuliert einen Prozess-Neustart: neue Engine, gleiche DB."""
        self.engine = Engine(self.db, self.source, self.clock, self.settings)

    # --- Zeit -----------------------------------------------------------------
    def tick(self) -> TickReport:
        rep = self.engine.tick()
        self.reports.append(rep)
        return rep

    def run_until(self, when: datetime, step: timedelta = timedelta(seconds=30)) -> None:
        while self.clock.now() < when:
            self.tick()
            self.clock.advance(step)
        self.tick()

    def run_for(self, delta: timedelta, step: timedelta = timedelta(seconds=30)) -> None:
        self.run_until(self.clock.now() + delta, step)

    # --- Auswertung -------------------------------------------------------------
    def cases(self) -> list[dict]:
        """Offene Reisen (Prüfliste), dazu die Angaben ihres ersten Zugs."""
        with self.db.connect() as conn:
            return [
                {**j["legs"][0], **j, "month": j["planned_dep"][:7], "service_date": j["planned_dep"][:10]}
                for j in repo.list_review(conn, self.user_id)
            ]

    def case(self, train_number: str) -> dict:
        found = [c for c in self.cases() if c["train_number"] == train_number]
        assert len(found) == 1, f"erwartet genau einen Fall für {train_number}, gefunden {found}"
        return found[0]

    def accept(self, train_number: str) -> None:
        with self.db.connect() as conn:
            assert repo.confirm_journey(conn, self.user_id, self.case(train_number), self.clock.now())

    def reject(self, train_number: str) -> None:
        with self.db.connect() as conn:
            assert repo.reject_journey(conn, self.user_id, self.case(train_number)["id"])

    def confirmed(self, month: str | None = None) -> list[dict]:
        with self.db.connect() as conn:
            return repo.list_confirmed(conn, self.user_id, month)

    def runs(self) -> list[dict]:
        with self.db.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY planned_start")]

    def run(self, train_number: str) -> dict:
        found = [r for r in self.runs() if r["train_number"] == train_number]
        assert len(found) == 1, f"erwartet genau eine Fahrt {train_number}, gefunden {len(found)}"
        return found[0]

    def calls_between(self, start: datetime, end: datetime) -> int:
        return sum(1 for t, _ in self.world.calls if start <= t < end)
