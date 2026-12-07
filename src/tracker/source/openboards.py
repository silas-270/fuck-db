"""DB InfraGO OpenBoards API (Nachfolger der Timetables API).

ACHTUNG – Stand 06.12.2026 UNGEPRÜFT: Die Feldnamen stammen aus der DB-Doku (Request-Beispiel)
und einer Spec-Analyse in openhab-addons#22492, nicht aus echten Antworten. Der Parser ist
deshalb tolerant (mehrere mögliche Pfade) und wirft SourceError, wenn Pflichtfelder fehlen,
statt still falsche Daten zu liefern. Sobald ein API-Key da ist:
    uv run python scripts/record_openboards.py <EVA>
und die Fixtures in tests/fixtures/openboards/ durch echte Antworten ersetzen.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import httpx

from tracker.engine.ratelimit import RateLimiter
from tracker.model import Kind, StopEvent, StopRef, TimeType
from tracker.source.base import AuthError, SourceError

ENDPOINT = {Kind.ARR: "arrivals", Kind.DEP: "departures"}


MAX_ENTRIES = 50  # erlaubtes Maximum der API (getestet 06.12.2026; 51 -> HTTP 400)
MIN_SPLIT_MINUTES = 10  # kleinstes Teilfenster beim Aufteilen gekürzter Tafeln


def build_request(eva: str, start: datetime, minutes: int, max_via: int = 99) -> dict:
    return {
        "stopPlaceOrStation": {"evaNumbers": [eva]},
        "timeWindow": {
            "timeStart": start.isoformat(timespec="seconds"),
            "timeEnd": (start + timedelta(minutes=minutes)).isoformat(timespec="seconds"),
        },
        "maxViaStops": max_via,
        "maxEntriesPerTransportType": MAX_ENTRIES,
        "boardConfigurations": ["NONE"],  # wirkt nicht zuverlässig, daher Filter in parse_board
        "languages": ["deu"],
    }


class OpenBoardsSource:
    def __init__(
        self,
        base_url: str,
        client_id: str,
        api_key: str,
        *,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
        limiter: RateLimiter | None = None,
    ) -> None:
        if not client_id or not api_key:
            raise ValueError("DB_CLIENT_ID und DB_API_KEY müssen gesetzt sein")
        self.limiter = limiter
        self.client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers={"DB-Client-Id": client_id, "DB-Api-Key": api_key, "Accept": "application/json"},
            timeout=timeout,
            transport=transport,
        )

    def raw(self, kind: Kind, eva: str, start: datetime, minutes: int) -> dict:
        if self.limiter is not None:
            self.limiter.acquire()  # jede einzelne HTTP-Anfrage zählt
        try:
            r = self.client.post(ENDPOINT[kind], json=build_request(eva, start, minutes))
        except httpx.HTTPError as e:
            raise SourceError(f"{type(e).__name__}: {e}") from e
        if r.status_code in (401, 403):
            raise AuthError(f"HTTP {r.status_code}")
        if r.status_code >= 400:
            raise SourceError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            return r.json()
        except ValueError as e:
            raise SourceError("keine JSON-Antwort") from e

    def board(
        self, eva: str, start: datetime, minutes: int, kinds: tuple[Kind, ...] = (Kind.ARR, Kind.DEP)
    ) -> list[StopEvent]:
        out: list[StopEvent] = []
        for kind in kinds:
            out.extend(self._complete(kind, eva, start, minutes))
        return out

    def _complete(self, kind: Kind, eva: str, start: datetime, minutes: int) -> list[StopEvent]:
        """Holt eine Tafel vollständig: Meldet die API gekürzte Verkehrsarten (große Bahnhöfe,
        > 50 Züge je Art im Fenster), wird das Fenster halbiert und beide Hälften geholt."""
        doc = self.raw(kind, eva, start, minutes)
        truncated = (doc.get("meta") or {}).get("truncatedTransportTypes") or []
        if not truncated or minutes <= MIN_SPLIT_MINUTES:
            return parse_board(doc, kind, eva)
        half = minutes // 2
        events = self._complete(kind, eva, start, half) + self._complete(
            kind, eva, start + timedelta(minutes=half), minutes - half
        )
        seen: set[tuple] = set()
        unique = []
        for e in events:  # Züge an der Fenstergrenze kommen doppelt
            key = (e.journey_id or e.train_number, e.planned)
            if key not in seen:
                seen.add(key)
                unique.append(e)
        return unique


# --------------------------------------------------------------------------- Parser
# Format geprüft am 06.12.2026 gegen echte Antworten (tests/fixtures/openboards/real_*.json):
#   {"departures"|"arrivals": [Eintrag], "stopPlaces": [...], "messages": {...},
#    "administrations": [...], "meta": {"consideredStopPlaces": [...]}}
# Eintrag: evaNumber, journeyId, timeSchedule, time, timeType, cancelled, messages: [IDs],
#   transport{category, journeyNumber, line{name}, administrationId, via[{evaNumber, cancelled}]},
#   journeyInfo{origin{evaNumber}, destination{evaNumber}}
LIST_KEY = {Kind.ARR: "arrivals", Kind.DEP: "departures"}
CAUSE_CATEGORIES = ("risCauseCodes", "disruptions")


def _get(obj: Any, *paths: str) -> Any:
    for path in paths:
        cur = obj
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                cur = None
                break
        if cur is not None:
            return cur
    return None


def _time(s: Any) -> datetime | None:
    if not s:
        return None
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise SourceError(f"Zeit ohne Zeitzone: {s}")
    return t


def _stop_names(doc: dict) -> dict[str, str]:
    names: dict[str, str] = {}
    for sp in doc.get("stopPlaces") or []:
        eva = sp.get("evaNumber")
        localized = sp.get("localizedNames") or []
        deu = [n for n in localized if n.get("language") == "deu"] or localized
        name = sp.get("name") or (deu[0].get("name") if deu else None)
        if eva and name:
            names[str(eva)] = str(name)
    return names


def _causes(doc: dict) -> dict[int, str]:
    """messageID -> lesbarer Ursachencode (nur Verspätungsgründe und Störungen)."""
    out: dict[int, str] = {}
    msgs = doc.get("messages") or {}
    for cat in CAUSE_CATEGORIES:
        for m in msgs.get(cat) or []:
            mid = m.get("messageID")
            code = m.get("code") or m.get("cause")
            text = next((d.get("text") for d in m.get("descriptions") or [] if d.get("text")), "")
            if mid is not None and code:
                out[int(mid)] = f"{code} {text}".strip() if cat == "risCauseCodes" else str(code)
    return out


def _operators(doc: dict) -> dict[str, str]:
    return {
        a["administrationId"]: a.get("operatorName") or a["administrationId"]
        for a in doc.get("administrations") or []
        if a.get("administrationId")
    }


def _ref(x: Any, names: dict[str, str]) -> StopRef | None:
    if not isinstance(x, dict):
        return None
    eva = x.get("evaNumber")
    eva = str(eva) if eva is not None else None
    name = x.get("name") or (names.get(eva) if eva else None)
    if name is None:
        return StopRef(eva, eva) if eva else None
    return StopRef(eva, str(name))


def parse_board(doc: dict, kind: Kind, eva: str) -> list[StopEvent]:
    entries = doc.get(LIST_KEY[kind])
    if entries is None:
        raise SourceError(f"Antwort ohne '{LIST_KEY[kind]}'")
    names, causes, operators = _stop_names(doc), _causes(doc), _operators(doc)
    station = names.get(eva, eva)
    # Die API liefert auch Nachbar-Haltestellen (Umsteigebereich) mit: nur den angefragten Bahnhof
    return [
        _parse_entry(e, kind, eva, station, names, causes, operators)
        for e in entries
        if str(e.get("evaNumber", eva)) == eva
    ]


def _parse_entry(
    e: dict,
    kind: Kind,
    eva: str,
    station: str,
    names: dict[str, str],
    causes: dict[int, str],
    operators: dict[str, str],
) -> StopEvent:
    planned = _time(e.get("timeSchedule"))
    if planned is None:
        raise SourceError("Eintrag ohne timeSchedule")
    ttype_raw = str(e.get("timeType") or "SCHEDULE").upper()
    ttype = TimeType(ttype_raw) if ttype_raw in TimeType.__members__ else TimeType.SCHEDULE
    actual = _time(e.get("time")) if ttype is not TimeType.SCHEDULE else None

    t = e.get("transport") or {}
    category = str(t.get("category") or "")
    number = t.get("journeyNumber")
    line = _get(t, "line.name", "journeyDescription")
    if number is None and line is None:
        raise SourceError("Eintrag ohne Zug-/Liniennummer")
    line_name = str(line) if line else f"{category} {number}".strip()

    here = StopRef(eva, station)
    info = e.get("journeyInfo") or {}
    via = tuple(r for r in (_ref(v, names) for v in t.get("via") or []) if r)
    codes = tuple(causes[m] for m in e.get("messages") or [] if isinstance(m, int) and m in causes)
    admin = t.get("administrationId")
    return StopEvent(
        eva=eva,
        station_name=station,
        kind=kind,
        line_name=line_name,
        category=category,
        train_number=str(number if number is not None else ""),
        journey_id=str(e["journeyId"]) if e.get("journeyId") else None,
        origin=_ref(info.get("origin"), names) or here,
        destination=_ref(info.get("destination"), names) or here,
        planned=planned,
        actual=actual,
        time_type=ttype,
        cancelled=bool(e.get("cancelled")),
        via=via,
        cause_codes=codes,
        operator=operators.get(admin, admin) if admin else None,
        transport_type=str(t["type"]) if t.get("type") else None,
    )
