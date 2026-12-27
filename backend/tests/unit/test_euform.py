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
    v = euform.read_values(euform.fill(c, PROFILE, date(2027, 1, 1), "Aufstellung-2026-12.txt"))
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


def test_section6_fits_and_points_to_appendix():
    short = euform.section6(claim_with(5), "Aufstellung-2026-12.txt")
    assert "05) 05.12. MEX 18 19004: Reutlingen Hbf 07:04 -> Wendlingen (Neckar) 07:40/08:05 +29" in short
    assert "Anlage" not in short
    long = euform.section6(claim_with(60), "Aufstellung-2026-12.txt")
    assert len(long) <= euform.SECTION6_MAX
    assert long.endswith("vollständige Aufstellung aller 60 Reisen in der Anlage Aufstellung-2026-12.txt")


def test_appendix_lists_all():
    text = euform.appendix(claim_with(30), PROFILE)
    assert text.count("\n30) ") == 1 and "(SWEG Bahn Stuttgart)" in text
    assert "Beantragte Entschädigung: 15,75 €" in text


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
    """Eine Zeile je Reise; bei Umstiegen nennt die Anlage die geplanten Anschlüsse (Bitte der DB)."""
    mex = train("MEX 12", "120", "Reutlingen", "Wendlingen", "06:00", "06:23")
    late = {**mex, "actual_arr": "2026-12-07T06:33:00+01:00"}
    first = train("RE 200", "200", "Wendlingen", "Ulm", "06:30", "06:57", operator="Arverio")
    second = train("RE 200", "202", "Wendlingen", "Ulm", "07:00", "07:27", operator="Arverio")
    cl = journey([mex, first], [late, second], 30)
    row = "01) 07.12.: Reutlingen 06:00 -> Ulm 06:57/07:27 +30"
    six = euform.section6(cl, "a.txt")
    assert row + ", Anschluss RE 200 200 in Wendlingen verpasst" in six and "Anlage a.txt" in six
    text = euform.appendix(cl, PROFILE)
    assert row + "\n" in text and "RE 200 200 (Arverio): Wendlingen 06:30 -> Ulm 06:57\n" in text
    assert "RE 200 202 (Arverio): Wendlingen 07:00/07:00 -> Ulm 07:27/07:27" in text
    assert "Anschluss RE 200 200 in Wendlingen verpasst (Ankunft dort 06:33, Abfahrt des Anschlusses " in text
    assert euform.operators(cl) == "SWEG, Arverio"
    missed = {
        "Motivi della richiesta 1": "/Yes",
        "Motivi della richiesta 3": "/Yes",
        "Viaggio effettivo 5": "Wendlingen",
    }
    assert euform.reason_fields(cl) == missed
    assert missed.items() <= euform.read_values(euform.fill(cl, PROFILE, date(2027, 1, 1), "a.txt")).items()

    # Der Anschluss fuhr selbst so spät, dass er erreichbar war: nichts behaupten
    waited = {**first, "actual_dep": "2026-12-07T06:50:00+01:00"}
    cl = journey([mex, waited], [late, second], 30)
    assert "verpasst" not in euform.section6(cl, "a.txt") + euform.appendix(cl, PROFILE)
    assert euform.reason_fields(cl) == {"Motivi della richiesta 1": "/Yes"}
    # Anschluss ausgefallen, nicht verpasst
    cl = journey([mex, {**first, "cancelled": True}], [late, second], 30)
    assert "+30, RE 200 200 ausgefallen" in euform.section6(cl, "a.txt")
    assert euform.reason_fields(cl) == {
        "Motivi della richiesta 1": "/Yes",
        "Motivi della richiesta 2": "/Yes",
    }


def test_cancelled_train_row_names_the_planned_train():
    """Zur geplanten Abfahrt gehört der geplante Zug, nicht der später genutzte"""
    plan = train("MEX 18", "19021", "Reutlingen", "Wendlingen", "07:04", "07:40", cancelled=True)
    used = train("MEX 18", "19023", "Reutlingen", "Wendlingen", "08:04", "08:40")
    cl = journey([plan], [used], 60)
    row = "MEX 18 19021: Reutlingen 07:04 -> Wendlingen 07:40/08:40 +60, ausgefallen, genutzt MEX 18 19023"
    six = euform.section6(cl, "a.txt")
    assert row in six and "Anlage a.txt" in six
    text = euform.appendix(cl, PROFILE)
    assert "01) 07.12. MEX 18 19021 (SWEG): Reutlingen 07:04" in text
    assert "Grund: MEX 18 19021 ab Reutlingen 07:04 ausgefallen" in text
