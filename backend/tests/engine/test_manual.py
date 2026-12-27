"""Eingabe in Schritten: aus Uhrzeiten wird eine Reise wie jede andere"""

from datetime import date, time

import pytest

from tracker import claim, euform
from tracker.clock import berlin
from tracker.config import Profile
from tracker.smart.manual import Invalid, Step, journey

R, W, U, M = ("1", "Reutlingen Hbf"), ("2", "Wendlingen"), ("3", "Ulm Hbf"), ("4", "München Hbf")
DAY, NOW = date(2026, 12, 8), berlin(2026, 12, 9, 12)


def t(s):
    return time.fromisoformat(s)


def step(line, dep, to, arr, delay=None):
    return Step(line, t(dep), to, t(arr), delay)


def rows(j):
    c = {**j, "id": 1, "service_date": j["planned_dep"][:10], "train_number": "", "coupled": []}
    k = claim.evaluate("2026-12", [c], claim.Price(6300, "regulaer"))
    (row,) = euform.appendix(k, Profile.demo())["rows"]
    return k, row


def test_one_train():
    j = journey(DAY, R, [step("MEX 18", "07:00", U, "08:10", 25)], None, NOW)
    assert (j["arr_delay_min"], j["planned_arr"][11:16], j["actual_arr"][11:16]) == (25, "08:10", "08:35")
    k, row = rows(j)
    assert k.total_min == 25
    assert row == {
        "date": "Di, 08.12.",
        "route": "Reutlingen Hbf – Ulm Hbf",
        "planned": "08:10",
        "actual": "08:35",
        "delay": "25 min",
        "details": ["Zug: 07:00 MEX 18", "Zeiten selbst notiert"],
    }


def test_missed_connection_counts_against_the_original_plan():
    steps = [step("MEX18", "07:00", W, "07:22", 12), step("RE200", "08:30", U, "08:56", 0)]
    j = journey(DAY, R, steps, t("07:56"), NOW)
    assert j["arr_delay_min"] == 60 and j["planned"] == []
    row = rows(j)[1]
    assert (row["planned"], row["actual"]) == ("07:56", "08:56")
    # Die geplanten Züge sind unbekannt: kein Grund, nichts behaupten
    assert row["details"] == ["Gefahren: 07:00 MEX18, ab Wendlingen 08:30 RE200", "Zeiten selbst notiert"]


def test_unknown_delay_on_the_way_stays_empty():
    steps = [step("MEX18", "07:00", W, "07:22"), step("RE200", "07:30", U, "07:56", 30)]
    j = journey(DAY, R, steps, None, NOW)
    assert j["legs"][0]["actual_arr"] is None and rows(j)[1]["actual"] == "08:26"


def test_over_midnight():
    steps = [step("RE9", "22:50", U, "00:20", 30), step("RE200", "00:15", W, "00:45", 40)]
    j = journey(
        DAY, M, steps, None, NOW
    )  # der zweite fuhr laut Plan vor der Ankunft des ersten, kam aber später
    assert j["planned_arr"][:16] == "2026-12-09T00:45" and j["arr_delay_min"] == 40
    late = journey(DAY, M, [step("RE9", "22:00", U, "00:20", 0)], t("23:40"), NOW)
    assert late["planned_arr"][:16] == "2026-12-08T23:40" and late["arr_delay_min"] == 40


@pytest.mark.parametrize(
    ("steps", "planned", "message"),
    [
        ([step("RE9", "07:00", M, "09:00", 19)], None, "erst ab 20"),
        ([step("RE9", "07:00", M, "09:00")], None, "Wie viel zu spät"),
        ([step("ICE 512", "07:00", M, "09:00", 30)], None, "Fernverkehr"),
        ([step("RE9", "07:00", M, "06:00", 30)], None, "vor der Abfahrt"),
        ([step("RE9", "07:00", R, "09:00", 30)], None, "gleich"),
        ([step("A", "07:00", W, "08:00", 0), step("B", "07:10", U, "07:30", 5)], None, "bevor du"),
        ([step("A", "07:00", W, "08:00", 0), step("B", "08:10", R, "09:30", 25)], None, "gleich"),
    ],
)
def test_rejects_what_cannot_be(steps, planned, message):
    with pytest.raises(Invalid, match=message):
        journey(DAY, R, steps, planned, NOW)


def test_not_before_arrival():
    with pytest.raises(Invalid, match="noch nicht vorbei"):
        journey(date(2026, 12, 9), R, [step("RE9", "10:00", M, "11:50", 25)], None, NOW)
