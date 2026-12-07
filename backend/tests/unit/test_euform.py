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
    assert v["Viaggio previsto 7"] == "Deutschland-Ticket, Vertragsnr. D-TICKET-0000"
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
    assert long.endswith("vollständige Aufstellung aller 60 Fahrten in der Anlage Aufstellung-2026-12.txt")


def test_appendix_lists_all():
    text = euform.appendix(claim_with(30), PROFILE)
    assert text.count("\n30) ") == 1 and "(SWEG Bahn Stuttgart)" in text
    assert "Beantragte Entschädigung: 15,75 €" in text


def test_street_parts():
    assert euform.street_parts("Musterstraße 1a") == ("Musterstraße", "1a")
    assert euform.street_parts("Am Hang 12 - 14") == ("Am Hang", "12-14")
    assert euform.street_parts("Hauptstr.") == ("Hauptstr.", "")
