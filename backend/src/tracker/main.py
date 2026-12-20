"""Startpunkt: Web-Server + Takt-Schleife in einem Prozess.

TRACKER_SOURCE=sim uv run python -m tracker.main      # Demo, ohne API-Key
uv run python -m tracker.main                          # echt (OpenBoards)
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import timedelta

import uvicorn

from tracker.clock import Clock, ScaledClock, SystemClock, to_berlin
from tracker.config import Settings
from tracker.db import Database
from tracker.engine.engine import Engine
from tracker.source.base import Source
from tracker.stations import load_bundled
from tracker.web.app import create_app

log = logging.getLogger("tracker")


def build(settings: Settings) -> tuple[Database, Source, Clock]:
    db = Database(settings.db_path)
    db.migrate()
    load_bundled(db)
    from tracker import accounts

    with db.connect() as conn:
        if n := accounts.adopt_orphans(conn):
            log.info("%d Zeilen ohne Besitzer dem ersten Admin zugeordnet", n)
    if settings.source == "sim":
        from tracker import repo
        from tracker.sim.scenarios import demo_world
        from tracker.sim.world import SimSource, World

        start = SystemClock().now() - timedelta(hours=1)
        local = to_berlin(start)
        if not 6 <= local.hour < 20:  # nachts fährt in der Demo nichts: beim nächsten Morgen beginnen
            morning = local.replace(hour=6, minute=0, second=0, microsecond=0)
            start = morning if local.hour < 6 else morning + timedelta(days=1)
        clock: Clock = ScaledClock(start, settings.sim_speed)
        world = World(clock)
        demo_world(world, start)
        with db.connect() as conn:
            repo.upsert_stations(conn, [(s.eva, s.name) for s in world.stations])
            if not conn.execute("SELECT 1 FROM watches").fetchone():  # Beispielstrecke für die Demo
                stops = ["Bergheim", "Celle-Süd", "Dornstadt", "Eschental", "Feldkirch Hbf"]
                st = [(world.station(n).eva, n) for n in stops]
                # ohne Admin noch ohne Besitzer: geht beim Registrieren an den ersten Admin
                owner = accounts.owner_id(conn)
                a, b = st[0], st[-1]
                new = {(a[0], b[0]): (st, "RE 99"), (b[0], a[0]): (st[::-1], "RE 99")}
                repo.add_route(conn, owner, [a, b], True, new, clock.now())
        return db, SimSource(world), clock
    from tracker.engine.ratelimit import RateLimiter
    from tracker.source.openboards import OpenBoardsSource

    clock = SystemClock()
    limiter = RateLimiter(clock, settings.max_requests_per_second)  # gemeinsam für Takt und Dashboard
    src = OpenBoardsSource(
        settings.openboards_url, settings.db_client_id, settings.db_api_key, limiter=limiter
    )
    return db, src, clock


def tick_loop(engine: Engine, interval: float, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            rep = engine.tick()
            if rep.queried or rep.closed:
                log.info(
                    "Takt: %d Tafeln, %d Fehler, %d neue Fahrten, %d geschlossen, %d neue Fälle",
                    len(rep.queried),
                    len(rep.failed),
                    rep.new_runs,
                    rep.closed,
                    rep.cases,
                )
        except Exception:  # Schleife darf nie sterben
            log.exception("Takt fehlgeschlagen")
        stop.wait(interval)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()
    settings.check()
    db, source, clock = build(settings)
    engine = Engine(db, source, clock, settings)
    interval = settings.tick_seconds / (settings.sim_speed if settings.source == "sim" else 1)
    stop = threading.Event()
    threading.Thread(target=tick_loop, args=(engine, interval, stop), daemon=True).start()
    app = create_app(settings, db, source, clock)
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
    stop.set()


if __name__ == "__main__":
    main()
