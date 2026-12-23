"""Entschädigung nach Teil C Nr. 8.1/8.2 Deutschlandtarif: Rechnung, Grenzen, Phasen, Text."""

from datetime import date

import pytest

from tracker import claim
from tracker.claim import Price, evaluate, price_for
from tracker.config import Profile

PROFILE = Profile.demo()
P63 = Price(6300, "beleg", "2026-12")


def case(i: int, delay: int | None, day: int = 2, train: str | None = None, coupled=(), hour=7) -> dict:
    return {
        "id": i,
        "service_date": f"2026-12-{day:02d}",
        "planned_dep": f"2026-12-{day:02d}T{hour:02d}:{i % 60:02d}:00+01:00",
        "planned_arr": f"2026-12-{day:02d}T{hour:02d}:40:00+01:00",
        "actual_arr": f"2026-12-{day:02d}T{hour + 1:02d}:05:00+01:00",
        "line": "MEX 18",
        "train_number": train or str(19000 + i),
        "coupled": [{"train_number": n} for n in coupled],
        "from_name": "Reutlingen Hbf",
        "to_name": "Wendlingen (Neckar)",
        "arr_delay_min": delay,
    }


def minutes(*delays: int) -> list[dict]:
    return [case(i, d, day=1 + i % 28, hour=7 + i // 28 * 2) for i, d in enumerate(delays)]


def test_prices_receipt_then_previous_then_regular():
    assert price_for("2026-12", {"2026-12": 5000}) == Price(5000, "beleg", "2026-12")
    assert price_for("2027-02", {"2026-11": 4900, "2026-12": 5000}) == Price(5000, "vormonat", "2026-12")
    assert price_for("2026-12", {"2027-01": 6680}) == Price(6300, "regulaer")
    assert price_for("2027-01", {}).cents == 6680  # Erhöhung zum 01.01.2027
    assert price_for("2026-12", {}).forecast and not price_for("2026-12", {"2026-12": 1}).forecast


def test_only_full_hours_count():
    c = evaluate("2026-12", minutes(25, 25, 25), P63)
    assert (c.total_min, c.units, c.payable_cents) == (75, 1, 150)


def test_bagatelle_must_be_exceeded():
    """Auszahlung nur über 4 €: 2 Stunden (3,00 €) nein, 3 Stunden (4,50 €) ja."""
    assert not evaluate("2026-12", minutes(60, 60, 59), P63).due
    c = evaluate("2026-12", minutes(60, 60, 60), P63)
    assert c.due and c.payable_cents == 450
    assert c.min_for_due == 180


def test_cap_is_25_percent_of_paid_price():
    c = evaluate("2026-12", minutes(*[60] * 10), P63)
    assert (c.payable_cents, c.cap_cents, c.cap_reached) == (1500, 1575, False)
    c = evaluate("2026-12", minutes(*[60] * 11), P63)
    assert (c.raw_cents, c.payable_cents, c.cap_reached) == (1650, 1575, True)
    assert c.min_for_cap == 660
    assert evaluate("2027-01", [], Price(6680, "regulaer")).min_for_cap == 720  # 16,70 €


def test_cap_below_bagatelle_never_pays():
    c = evaluate("2026-12", minutes(*[60] * 5), Price(1500, "beleg", "2026-12"))
    assert c.payable_cents == 375 and not c.due and c.min_for_due is None


def test_under_20_minutes_and_duplicates_do_not_count():
    cases = [
        case(1, 25, train="100"),
        case(2, 19),
        case(3, None),
        case(4, 30, train="100"),  # derselbe Zug am selben Tag (zweite Strecke)
        case(5, 30, train="200", coupled=["100"]),  # Flügel desselben Zugs
        case(6, 30, day=3, train="100"),  # gleiche Nummer, anderer Tag: zählt
    ]
    c = evaluate("2026-12", cases, P63)
    assert [x["id"] for x in c.cases] == [1, 6]
    assert {s.id for s in c.skipped} == {2, 3, 4, 5}


@pytest.mark.parametrize(
    ("delays", "price", "today", "phase"),
    [
        ([60] * 3, P63, date(2026, 12, 20), "sammeln"),
        ([60] * 11, P63, date(2026, 12, 20), "obergrenze"),
        ([60] * 3, P63, date(2027, 1, 1), "bereit"),
        ([60] * 3, Price(6300, "vormonat", "2026-11"), date(2027, 1, 1), "beleg_fehlt"),
        ([60] * 2, P63, date(2027, 1, 1), "verfallen"),
        ([60] * 3, P63, date(2028, 1, 1), "verjaehrt"),
    ],
)
def test_phases(delays, price, today, phase):
    assert evaluate("2026-12", minutes(*delays), price).phase(today) == phase


def test_sendable_only_after_month():
    c = evaluate("2026-12", [], P63)
    assert c.sendable_from == date(2027, 1, 1) and c.expires == date(2028, 1, 1)


def test_render_text():
    c = evaluate("2026-12", minutes(*[60] * 11), P63)
    m = claim.render(c, PROFILE, "Rechnung Dez.pdf")
    assert m["to"] == "EUAntragFGR@deutschebahn.com"
    assert m["subject"].startswith("Fahrgastrechte: EU-Antragsformular") and "Dezember 2026" in m["subject"]
    body = m["body"]
    assert "Geltungszeitraum 01.12.2026 bis 31.12.2026" in body
    assert "Teil C Nr. 8.1 und 8.2" in body
    assert "660 Minuten ergeben 11 volle Stunden zu je 1,50 €, also 16,50 €, begrenzt auf 25 %" in body
    assert "Entschädigung von 15,75 €" in body
    assert [a["name"] for a in m["attachments"]] == [
        "EU-Antragsformular-2026-12.pdf",
        "Aufstellung-2026-12.txt",
        "Rechnung Dez.pdf",
    ]
    assert PROFILE.iban not in body and PROFILE.iban_masked in body
    assert PROFILE.iban in claim.render(c, PROFILE, mask_iban=False)["body"]
    assert "Rechnung (fehlt noch)" in claim.render(c, PROFILE)["body"]


def test_exclusion_hints():
    codes = ["7 Personen im Gleis", "43 Bauarbeiten", "TECHNICAL_PROBLEM", "Notarzteinsatz am Gleis"]
    assert claim.exclusion_hints(codes) == ["Personen im Gleis", "Notarzteinsatz am Gleis"]
    assert claim.exclusion_hints(["21 Warten auf Anschlussreisende", "9 Streik"]) == []


def test_overlapping_journeys_count_once():
    """Hin- und Rückfahrt zählen beide, zwei Reisen zur selben Zeit nicht."""
    cases = [
        case(1, 25, train="19212"),  # 7:01 bis 8:05
        case(2, 30, train="4205"),  # 7:02 bis 8:05: gleichzeitig
        case(3, 40, train="19237", hour=17),  # abends zurück
    ]
    c = evaluate("2026-12", cases, P63)
    assert [x["id"] for x in c.cases] == [1, 3] and [s.id for s in c.skipped] == [2]
