"""EU-Antragsformular (Durchführungsverordnung (EU) 2024/949) ausfüllen, plus Aufstellung der Fahrten.

Das Servicecenter Fahrgastrechte nimmt per Mail (EUAntragFGR@deutschebahn.com) nur das *vollständig
ausgefüllte* EU-Formular mit Belegen an (bahn.de/faq/eu-formular). Das Formular kennt in Abschnitt 4 die
Option „für wiederholte Verspätungen oder Ausfälle, die Fahrgäste betreffen, die Inhaber einer
Zeitfahrkarte sind“. Abschnitt 3 ist für eine einzelne Fahrt gebaut: Dort steht der Verweis auf die
Einzelaufstellung in Abschnitt 6 (höchstens 2500 Zeichen) und in der Anlage.

Vorlage: data/eu_form_de.pdf, barrierefreie deutsche Fassung der Kommission
(europa.eu/youreurope/citizens/files/forms/reimbursement-compensation-railway/reimbursement-form_de.pdf).
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from importlib import resources

from pypdf import PdfReader, PdfWriter

from tracker.claim import MIN_CASE_MIN, RATE_CENTS, UNIT_MIN, Claim, euro, month_start, next_month
from tracker.config import Profile
from tracker.smart.journeys import S

SECTION6_MAX = 2500  # laut Formular
SEE = "siehe Abschnitt 6"


def street_parts(street: str) -> tuple[str, str]:
    """'Musterstraße 1a' -> ('Musterstraße', '1a'); ohne Hausnummer bleibt das Feld leer."""
    m = re.match(r"^(.*?)[\s,]+(\d+\s*[a-zA-Z]?(?:\s*[-/]\s*\d+\s*[a-zA-Z]?)?)$", street.strip())
    return (m.group(1), m.group(2).replace(" ", "")) if m else (street.strip(), "")


def _period(month: str) -> tuple[date, date]:
    first, nxt = month_start(month), month_start(next_month(month))
    return first, date.fromordinal(nxt.toordinal() - 1)


def _hm(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%H:%M") if iso else "–"


def case_row(i: int, c: dict, operator: bool = True) -> str:
    """Eine Reise in einer Zeile: Zug und Zeiten wie geplant, dazu die echte Ankunft. Ohne Unternehmen kurz
    genug für Abschnitt 6 (das steht in 3.1), dafür mit dem Grund; in der Anlage steht der bei den Zügen."""
    d = datetime.fromisoformat(c["planned_dep"])
    changes = len(legs_of(c)) > 1
    plan = (c.get("planned") or [c])[0]  # fuhr man mit einem anderen Zug, passt nur der geplante zur Abfahrt
    train = "" if changes else " " + _train(plan)
    op = f" ({plan['operator']})" if operator and not changes and plan.get("operator") else ""
    why = "" if operator else short_reason(c)
    return (
        f"{i:02d}) {d:%d.%m.}{train}{op}: {c['from_name']} {_hm(c['planned_dep'])} -> {c['to_name']} "
        f"{_hm(c['planned_arr'])}/{_hm(c['actual_arr'])} +{c['arr_delay_min']}" + (f", {why}" if why else "")
    )


def _train(x: dict) -> str:
    return f"{x['line']} {x['train_number']}".strip()


def legs_of(c: dict) -> list[dict]:
    """Genutzte Züge einer Reise; früher einzeln bestätigte Fahrten haben keine"""
    return c.get("legs") or []


def deviation(c: dict) -> tuple[str, int] | None:
    """Wo die Reise zuerst vom Plan abwich und warum: ("ausgefallen" | "verpasst" | "anders", Abschnitt).
    Verpasst nur, wenn es die Zeiten belegen; sonst steht im Antrag kein Grund."""
    legs = legs_of(c)
    for i, (p, x) in enumerate(zip(c.get("planned") or [], legs, strict=False)):
        if p["train_number"] == x["train_number"]:
            continue
        if p.get("cancelled"):
            return "ausgefallen", i
        arrived = legs[i - 1].get("actual_arr") if i else None
        if arrived:
            # Ältere Einträge kennen die echte Abfahrt des geplanten Zugs nicht, dann zählt der Fahrplan
            left = datetime.fromisoformat(p.get("actual_dep") or p["planned_dep"])
            if left - datetime.fromisoformat(arrived) < S.min_catch:
                return "verpasst", i
        return "anders", i
    return None


def reason_fields(claim: Claim) -> dict[str, str]:
    """Abschnitt 1 und 3.3.5: Ausfall und verpasster Anschluss, soweit die Zugdaten sie belegen. Verspätet war
    jede Reise."""
    out = {"Motivi della richiesta 1": "/Yes"}
    found = [
        (kind, c["planned"][i]["from_name"])
        for c in claim.cases
        for kind, i in [deviation(c) or ("", 0)]
        if kind
    ]
    if any(kind == "ausgefallen" for kind, _ in found):
        out["Motivi della richiesta 2"] = "/Yes"
    if stations := {name for kind, name in found if kind == "verpasst"}:
        out["Motivi della richiesta 3"] = "/Yes"
        out["Viaggio effettivo 5"] = stations.pop() if len(stations) == 1 else SEE
    return out


def short_reason(c: dict) -> str:
    """Für Abschnitt 6: Grund und, ohne Umstieg, der stattdessen genutzte Zug"""
    dev = deviation(c)
    if dev is None:
        return ""
    kind, i = dev
    p, single = c["planned"][i], len(legs_of(c)) == 1
    why = {
        "ausgefallen": "ausgefallen" if single else f"{_train(p)} ausgefallen",
        "verpasst": f"Anschluss {_train(p)} in {p['from_name']} verpasst",
        "anders": "",
    }[kind]
    return ", ".join(x for x in (why, f"genutzt {_train(legs_of(c)[0])}" if single else "") if x)


def reason_row(c: dict) -> list[str]:
    """Für die Anlage: der Grund in einem Satz"""
    kind, i = deviation(c) or ("anders", 0)
    if kind == "anders":
        return []
    p = c["planned"][i]
    if kind == "ausgefallen":
        return [f"    Grund: {_train(p)} ab {p['from_name']} {_hm(p['planned_dep'])} ausgefallen"]
    left = f"/{_hm(p['actual_dep'])}" if p.get("actual_dep") else ""
    return [
        f"    Grund: Anschluss {_train(p)} in {p['from_name']} verpasst (Ankunft dort "
        f"{_hm(legs_of(c)[i - 1]['actual_arr'])}, Abfahrt des Anschlusses {_hm(p['planned_dep'])}{left})"
    ]


def train_rows(c: dict) -> list[str]:
    """Geplante und genutzte Züge einer Reise. Nur, wo eine Zeile nicht reicht: bei Umstiegen oder wenn
    der geplante Zug nicht der genutzte war."""
    legs, planned = legs_of(c), c.get("planned") or []
    if len(legs) < 2 and [p["train_number"] for p in planned] == [x["train_number"] for x in legs]:
        return []

    def train(x: dict) -> str:
        op = f" ({x['operator']})" if x.get("operator") else ""
        return _train(x) + op

    if not planned:  # von Hand eingetragen und anders gefahren als geplant
        planned_rows = [f"    geplant: {c['to_name']} an {_hm(c['planned_arr'])}"]
    else:
        planned_rows = ["    geplant:"]
    return [
        *reason_row(c),
        *planned_rows,
        *(
            f"      {train(x)}: {x['from_name']} {_hm(x['planned_dep'])} -> {x['to_name']} "
            f"{_hm(x['planned_arr'])}" + (" (ausgefallen)" if x.get("cancelled") else "")
            for x in planned
        ),
        "    genutzt (Fahrplan/tatsächlich):",
        *(
            f"      {train(x)}: {x['from_name']} {_hm(x['planned_dep'])}/{_hm(x['actual_dep'])} -> "
            f"{x['to_name']} {_hm(x['planned_arr'])}/{_hm(x['actual_arr'])}"
            for x in legs
        ),
    ]


def operators(claim: Claim) -> str:
    seen: list[str] = []
    for c in claim.cases:
        for x in legs_of(c) or [c]:
            if x.get("operator") and x["operator"] not in seen:
                seen.append(x["operator"])
    return ", ".join(seen)


def section6(claim: Claim, appendix_name: str) -> str:
    """Zusätzliche Angaben: Rechtsgrundlage, Summe, Einzelaufstellung (gekürzt, falls zu lang)."""
    first, last = _period(claim.month)
    sums = (
        f"{len(claim.cases)} Reisen, zusammen {claim.total_min} min = {claim.units} volle Stunden "
        f"x {euro(RATE_CENTS)} = {euro(claim.raw_cents)}, max. 25 % von {euro(claim.price_cents)}: "
        f"beantragt {euro(claim.payable_cents)}"
    )
    details = any(train_rows(c) for c in claim.cases)
    head = (
        f"Deutschland-Ticket (Zeitkarte), Geltungsdauer {first:%d.%m.%Y}-{last:%d.%m.%Y}. Gesammelte "
        f"Verspätungsfälle ab {MIN_CASE_MIN} min nach Teil C Nr. 8.1/8.2 der Tarifbedingungen für "
        f"Zeitkarten im Deutschlandtarif: {sums}. Je Reise: Datum, geplanter Zug, Start Abfahrt laut "
        "Fahrplan -> Ziel Ankunft laut Fahrplan/tatsächlich, Minuten Verspätung am Ziel."
        + (f" Geplante und genutzte Züge: Anlage {appendix_name}." if details else "")
        + "\n"
    )
    rows = [case_row(i, c, operator=False) for i, c in enumerate(claim.cases, 1)]
    text = head + "\n".join(rows)
    if len(text) <= SECTION6_MAX:
        return text
    tail = f"\n... vollständige Aufstellung aller {len(rows)} Reisen in der Anlage {appendix_name}"
    keep: list[str] = []
    for r in rows:
        if len(head) + len("\n".join([*keep, r])) + len(tail) > SECTION6_MAX:
            break
        keep.append(r)
    return head + "\n".join(keep) + tail


def appendix(claim: Claim, profile: Profile) -> str:
    """Anlage: vollständige Aufstellung als Text (.txt nimmt das Servicecenter an)."""
    first, last = _period(claim.month)
    lines = [
        "Aufstellung der Verspätungsfälle – Deutschland-Ticket",
        f"Inhaber: {profile.full_name}, Vertragsnummer {profile.contract_number}",
        f"Geltungsdauer: {first:%d.%m.%Y} bis {last:%d.%m.%Y}",
        "Rechtsgrundlage: Teil C Nr. 8.1 und 8.2 der Tarifbedingungen für Zeitkarten im Deutschlandtarif "
        "(i. V. m. Nr. 1.6 der Tarifbedingungen für das Deutschland-Ticket)",
        "",
        "Je Reise: Datum, geplanter Zug (Unternehmen): Start Abfahrt laut Fahrplan -> Ziel Ankunft laut "
        "Fahrplan/tatsächlich, Minuten Verspätung am Ziel gegenüber der geplanten Verbindung",
        *(line for i, c in enumerate(claim.cases, 1) for line in (case_row(i, c), *train_rows(c))),
        "",
        f"Summe: {claim.total_min} Minuten = {claim.units} volle Stunden x {euro(RATE_CENTS)} "
        f"(je volle {UNIT_MIN} Minuten) = {euro(claim.raw_cents)}",
        f"Höchstens 25 % des gezahlten Preises von {euro(claim.price_cents)}: {euro(claim.cap_cents)}",
        f"Beantragte Entschädigung: {euro(claim.payable_cents)}",
    ]
    return "\n".join(lines) + "\n"


TEMPLATE = "data/eu_form_de.pdf"


def template() -> bytes:
    return resources.files("tracker").joinpath(TEMPLATE).read_bytes()


def form_values(
    claim: Claim,
    profile: Profile,
    today: date,
    appendix_name: str,
    mask_iban: bool = True,
    street: tuple[str, str] | None = None,
) -> dict[str, str]:
    """Feldname -> Wert; Kästchen mit ihrem An-Wert ("/Yes", "/Ja"). `street` = (Straße, Hausnummer),
    sonst aus profile.street getrennt."""
    p = profile
    first, last = _period(claim.month)
    street_name, number = street or street_parts(p.street)
    return {
        **reason_fields(claim),  # 1. und 3.3.5
        "Nome dell'impresa ferroviaria 1": operators(claim) or SEE,  # 3.1
        "Viaggio previsto 1": f"{first:%d.%m.}-{last:%d.%m.%Y}",  # 3.2.1
        "Viaggio previsto 2": SEE,
        "Viaggio previsto 3": SEE,
        "Viaggio previsto 4": SEE,
        "Scheduled journey 5": SEE,
        "Viaggio previsto 6": SEE,
        "Viaggio previsto 7": f"{p.contract_number} (Deutschland-Ticket)",  # 3.2.7
        "Viaggio previsto 8": f"{euro(claim.price_cents)} (Monatspreis, Rechnung anbei)",  # 3.2.8
        "Viaggio effettivo 1": SEE,
        "Viaggio effettivo 2": SEE,
        "Viaggio effettivo 3": SEE,
        "Viaggio effettivo 4": SEE,
        "Specificare la richiesta/le richieste 2": "/Yes",  # 4. Entschädigung …
        "Selezionare una delle 3 opzioni 3": "/Yes",  # … für wiederholte Verspätungen (Zeitfahrkarte)
        "Nome 1": p.first_name,
        "Nome 2": p.last_name,
        "Indirizzo 6": street_name,
        "Indirizzo 2": number,
        "Indirizzo 3": "Deutschland",
        "Indirizzo 4": p.zip,
        "Indirizzo 5": p.city,
        "Dati di contatto 1": p.email,
        "Forma di pagamento preferita 1": "/Yes",  # Geld
        "Estremi del pagamento 1": p.iban_masked if mask_iban else p.iban,
        "Estremi del pagamento 4": p.holder,
        "Informazioni supplementari 1": section6(claim, appendix_name),
        "Regolamento generale sulla protezione dei dati 1": "/Ja",  # Weitergabe zur Bearbeitung: ja
        "Informazioni 1": f"{today:%d.%m.%Y}",
        "Informazioni 2": p.city,
        "Informazioni 3": p.full_name,
    }


def fill(claim: Claim, profile: Profile, today: date, appendix_name: str, mask_iban: bool = True) -> bytes:
    """Ausgefülltes EU-Formular als PDF (pypdf). Im Betrieb füllt der Browser aus (Profil nur dort),
    das hier bleibt für Tests und als Referenz."""
    values = form_values(claim, profile, today, appendix_name, mask_iban)
    reader = PdfReader(io.BytesIO(template()))
    writer = PdfWriter(clone_from=reader)
    known = set(reader.get_fields() or {})
    missing = set(values) - known
    if missing:  # Vorlage geändert: lieber laut scheitern als ein halbleeres Formular verschicken
        raise RuntimeError(f"EU-Formular: Felder fehlen in der Vorlage: {sorted(missing)}")
    for page in writer.pages:
        writer.update_page_form_field_values(page, values, auto_regenerate=False)
    writer.set_need_appearances_writer(True)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def read_values(pdf: bytes) -> dict[str, str]:
    """Feldwerte eines ausgefüllten Formulars (für Tests und Kontrolle)."""
    fields = PdfReader(io.BytesIO(pdf)).get_fields() or {}
    return {k: str(v.get("/V")) for k, v in fields.items() if v.get("/V") is not None}
