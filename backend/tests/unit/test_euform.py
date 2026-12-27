"""EU-Antragsformular: Felder, Abschnitt 6 (max. 2500 Zeichen), Anlage."""

from datetime import date

from test_claim import P63, PROFILE, minutes

from tracker import euform
from tracker.claim import evaluate


def claim_with(n: int):
    cases = minutes(*[25 + i % 50 for i in range(n)])
    for i, c in enumerate(cases):
        c["operator"] = "SWEG Bahn Stuttgart" if i % 2 else "Arverio Baden-Württemberg"
    return evaluate("2026-12", cases, P63)


def test_form_fields():
    c = claim_with(4)
    v = euform.read_values(euform.fill(c, PROFILE, date(2027, 1, 1), "Fahrten-2026-12.pdf"))
    assert v["Motivi della richiesta 1"] == "/Yes"  # Verspätung
    assert v["Specificare la richiesta/le richieste 2"] == "/Yes"  # Entschädigung
    assert v["Selezionare una delle 3 opzioni 3"] == "/Yes"  # wiederholt, Zeitfahrkarte
    assert v.get("Selezionare una delle 3 opzioni 1", "/Off") == "/Off"
    assert v["Nome dell'impresa ferroviaria 1"] == "Arverio Baden-Württemberg, SWEG Bahn Stuttgart"
    assert v["Viaggio previsto 1"] == "01.12.-31.12.2026"
    assert v["Viaggio previsto 7"] == "D-TICKET-0000 (Deutschland-Ticket)"
    assert v["Viaggio previsto 8"].startswith("63,00 €")
    assert (v["Nome 1"], v["Nome 2"]) == ("Erika", "Mustermann")
    assert (v["Indirizzo 6"], v["Indirizzo 2"], v["Indirizzo 4"]) == ("Musterstraße", "1", "12345")
    assert v["Forma di pagamento preferita 1"] == "/Yes"
    assert v["Estremi del pagamento 1"] == PROFILE.iban_masked  # Vorschau maskiert
    assert v["Regolamento generale sulla protezione dei dati 1"] == "/Ja"
    assert v["Informazioni 1"] == "01.01.2027" and v["Informazioni 3"] == "Erika Mustermann"
    full = euform.read_values(euform.fill(c, PROFILE, date(2027, 1, 1), "a.txt", mask_iban=False))
    assert full["Estremi del pagamento 1"] == PROFILE.iban


def test_section6_lists_trips_only_if_readable():
    short = euform.section6(claim_with(5), "Fahrten-2026-12.pdf")
    assert "05.12. Reutlingen Hbf – Wendlingen (Neckar), an 08:05 statt 07:40, 29 min" in short
    long = euform.section6(claim_with(30), "Fahrten-2026-12.pdf")
    assert len(long.splitlines()) <= euform.SECTION6_LINES and "05.12." not in long
    assert long.endswith("Alle 30 Reisen mit Zügen, Zeiten und Gründen: siehe Anlage Fahrten-2026-12.pdf")
    assert max(map(len, (short, long))) <= euform.SECTION6_MAX


def test_appendix_lists_all():
    a = euform.appendix(claim_with(30), PROFILE)
    assert len(a["rows"]) == 30 and a["sums"][-1] == ["Beantragte Entschädigung", "15,75 €"]
    assert euform.appendix(claim_with(5), PROFILE)["rows"][4] == {
        "date": "Sa, 05.12.",
        "route": "Reutlingen Hbf – Wendlingen (Neckar)",
        "planned": "07:40",
        "actual": "08:05",
        "delay": "29 min",
        "details": ["Zug: 07:04 MEX 18 (19004)"],
    }


def test_street_parts():
    assert euform.street_parts("Musterstraße 1a") == ("Musterstraße", "1a")
    assert euform.street_parts("Am Hang 12 - 14") == ("Am Hang", "12-14")
    assert euform.street_parts("Hauptstr.") == ("Hauptstr.", "")


def train(line, no, a, b, dep, arr, **kw):
    t = {"line": line, "train_number": no, "operator": "SWEG", "from_name": a, "to_name": b}
    at = {"planned_dep": f"2026-12-07T{dep}:00+01:00", "planned_arr": f"2026-12-07T{arr}:00+01:00"}
    return {**t, **at, "actual_dep": at["planned_dep"], "actual_arr": at["planned_arr"], **kw}


def journey(planned: list[dict], legs: list[dict], delay: int):
    c = {**legs[0], "id": 1, "service_date": "2026-12-07", "coupled": [], "arr_delay_min": delay}
    c |= {"planned_dep": planned[0]["planned_dep"], "planned_arr": planned[-1]["planned_arr"]}
    c |= {"to_name": legs[-1]["to_name"], "actual_arr": legs[-1]["actual_arr"]}
    return evaluate("2026-12", [c | {"planned": planned, "legs": legs}], P63)


def test_journey_with_changes_lists_planned_and_used_trains():
    """Bei Umstiegen nennt die Anlage die geplanten Anschlüsse (Bitte der DB)"""
    mex = train("MEX 12", "120", "Reutlingen", "Wendlingen", "06:00", "06:23")
    late = {**mex, "actual_arr": "2026-12-07T06:33:00+01:00"}
    first = train("RE 200", "200", "Wendlingen", "Ulm", "06:30", "06:57", operator="Arverio")
    second = train("RE 200", "202", "Wendlingen", "Ulm", "07:00", "07:27", operator="Arverio")
    cl = journey([mex, first], [late, second], 30)
    assert euform.details(cl.cases[0]) == [
        "Anschluss in Wendlingen verpasst: Ankunft 06:33 statt 06:23, Anschluss fuhr 06:30",
        "Geplant: 06:00 MEX 12 (120), ab Wendlingen 06:30 RE 200 (200)",
        "Gefahren: 06:00 MEX 12 (120), ab Wendlingen 07:00 RE 200 (202)",
    ]
    assert euform.operators(cl) == "SWEG, Arverio"
    missed = {
        "Motivi della richiesta 1": "/Yes",
        "Motivi della richiesta 3": "/Yes",
        "Viaggio effettivo 5": "Wendlingen",
    }
    assert euform.reason_fields(cl) == missed
    assert missed.items() <= euform.read_values(euform.fill(cl, PROFILE, date(2027, 1, 1), "a.pdf")).items()

    # Der Anschluss fuhr selbst so spät, dass er erreichbar war: nichts behaupten
    waited = {**first, "actual_dep": "2026-12-07T06:50:00+01:00"}
    cl = journey([mex, waited], [late, second], 30)
    assert "verpasst" not in str(euform.appendix(cl, PROFILE))
    assert euform.reason_fields(cl) == {"Motivi della richiesta 1": "/Yes"}
    # Anschluss ausgefallen, nicht verpasst
    cl = journey([mex, {**first, "cancelled": True}], [late, second], 30)
    assert euform.details(cl.cases[0])[0] == "Zug ausgefallen: RE 200 (200) um 06:30 ab Wendlingen"
    assert euform.reason_fields(cl) == {
        "Motivi della richiesta 1": "/Yes",
        "Motivi della richiesta 2": "/Yes",
    }


def test_cancelled_train_is_named_once():
    plan = train("MEX 18", "19021", "Reutlingen", "Wendlingen", "07:04", "07:40", cancelled=True)
    used = train("MEX 18", "19023", "Reutlingen", "Wendlingen", "08:04", "08:40")
    cl = journey([plan], [used], 60)
    assert euform.details(cl.cases[0]) == [
        "Zug ausgefallen: MEX 18 (19021) um 07:04",
        "Gefahren: 08:04 MEX 18 (19023)",
    ]
    assert euform.appendix(cl, PROFILE)["source"].endswith("DB InfraGO AG.")


def test_trips_entered_by_hand_do_not_claim_db_data():
    """Selbst eingetragene Fahrten: keine Zugnummer, und die Zeiten stammen nicht von der Bahn"""
    own = train("Bus", "", "Reutlingen", "Wendlingen", "07:04", "07:40", actual_dep=None)
    cl = journey([own], [own], 30)
    assert euform.details(cl.cases[0]) == ["Zug: 07:04 Bus", "Zeiten selbst notiert"]
    assert euform.appendix(cl, PROFILE)["source"] is None
