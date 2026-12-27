"""EU-Antragsformular (Durchführungsverordnung (EU) 2024/949) ausfüllen, plus Aufstellung der Fahrten.

Das Servicecenter Fahrgastrechte nimmt per Mail (EUAntragFGR@deutschebahn.com) nur das *vollständig
ausgefüllte* EU-Formular mit Belegen an (bahn.de/faq/eu-formular). Das Formular kennt in Abschnitt 4 die
Option „für wiederholte Verspätungen oder Ausfälle, die Fahrgäste betreffen, die Inhaber einer
Zeitfahrkarte sind“. Abschnitt 3 ist für eine einzelne Fahrt gebaut: Dort steht der Verweis auf die Anlage,
eine Tabelle aller Reisen. Leitlinie: Wer das bearbeitet, soll es in einer halben Minute prüfen können.

Vorlage: data/eu_form_de.pdf, barrierefreie deutsche Fassung der Kommission
(europa.eu/youreurope/citizens/files/forms/reimbursement-compensation-railway/reimbursement-form_de.pdf).
"""

from __future__ import annotations

import io
import re
from datetime import date, datetime
from importlib import resources

from pypdf import PdfReader, PdfWriter

from tracker.claim import (
    MIN_CASE_MIN,
    RATE_CENTS,
    WEEKDAYS,
    Claim,
    euro,
    month_name,
    month_start,
    next_month,
)
from tracker.config import Profile
from tracker.smart.journeys import S

SECTION6_MAX = 2500  # laut Formular
SECTION6_LINES, SECTION6_WIDTH = 20, 82  # so viel passt in 10 pt ins Feld
SEE = "siehe Anlage"


def street_parts(street: str) -> tuple[str, str]:
    """'Musterstraße 1a' -> ('Musterstraße', '1a'); ohne Hausnummer bleibt das Feld leer."""
    m = re.match(r"^(.*?)[\s,]+(\d+\s*[a-zA-Z]?(?:\s*[-/]\s*\d+\s*[a-zA-Z]?)?)$", street.strip())
    return (m.group(1), m.group(2).replace(" ", "")) if m else (street.strip(), "")


def _period(month: str) -> tuple[date, date]:
    first, nxt = month_start(month), month_start(next_month(month))
    return first, date.fromordinal(nxt.toordinal() - 1)


def _hm(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%H:%M") if iso else "–"


def _train(x: dict) -> str:
    return f"{x['line']} ({x['train_number']})" if x["train_number"] else x["line"]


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


def _reason(c: dict) -> str | None:
    """Warum die Reise vom Plan abwich, in einem Satz; None, wenn es nichts zu belegen gibt"""
    kind, i = deviation(c) or ("anders", 0)
    if kind == "anders":
        return None
    p = c["planned"][i]
    if kind == "ausgefallen":
        where = f" ab {p['from_name']}" if i else ""
        return f"Zug ausgefallen: {_train(p)} um {_hm(p['planned_dep'])}{where}"
    before = legs_of(c)[i - 1]
    return (
        f"Anschluss in {p['from_name']} verpasst: Ankunft {_hm(before['actual_arr'])} statt "
        f"{_hm(before['planned_arr'])}, Anschluss fuhr {_hm(p.get('actual_dep') or p['planned_dep'])}"
    )


def _chain(trains: list[dict], real: bool) -> str:
    """'07:01 MEX 18 (19212), ab Wendlingen (Neckar) 07:30 S 1 (7123)'; der Start steht schon in der Zeile"""
    out = []
    for i, x in enumerate(trains):
        if x.get("through"):  # derselbe Zug fährt weiter, kein Umstieg
            continue
        time = _hm((x.get("actual_dep") if real else None) or x["planned_dep"])
        out.append((f"ab {x['from_name']} " if i else "") + f"{time} {_train(x)}")
    return ", ".join(out)


def by_hand(c: dict) -> bool:
    """Von Hand eingetragen (smart/manual.py): ohne Zugnummer, die Zeiten kommen nicht aus den Bahndaten"""
    return any(not x["train_number"] for x in legs_of(c) or [c])


def details(c: dict) -> list[str]:
    """Unter der Reise: Grund, geplante und genutzte Züge. Nur, was die Hauptzeile nicht schon sagt."""
    legs, planned = legs_of(c) or [c], c.get("planned") or []
    note = ["Zeiten selbst notiert"] if by_hand(c) else []
    if not planned and not legs_of(c) or [_train(p) for p in planned] == [_train(x) for x in legs]:
        return [("Züge: " if len(legs) > 1 else "Zug: ") + _chain(legs, real=False), *note]
    why = _reason(c)
    # Fiel der einzige geplante Zug aus, nennt ihn schon der Grund
    plan = [] if not planned or (why and len(planned) == 1) else ["Geplant: " + _chain(planned, real=False)]
    return [*([why] if why else []), *plan, "Gefahren: " + _chain(legs, real=True), *note]


def operators(claim: Claim) -> str:
    seen: list[str] = []
    for c in claim.cases:
        for x in legs_of(c) or [c]:
            if x.get("operator") and x["operator"] not in seen:
                seen.append(x["operator"])
    return ", ".join(seen)


def _sum(claim: Claim) -> str:
    return f"{claim.total_min} Minuten = {claim.units} volle Stunden zu je {euro(RATE_CENTS)}"


def section6(claim: Claim, appendix_name: str) -> str:
    """Zusätzliche Angaben: Summe, Grundlage und die Reisen, wenn sie in lesbarer Schrift ins Feld passen
    (claim-package.ts setzt es in 10 pt). Sonst stehen sie nur in der Anlage."""
    n = len(claim.cases)
    capped = claim.raw_cents > claim.cap_cents
    head = [
        f"Sammelantrag für mein Deutschland-Ticket (Zeitkarte), {month_name(claim.month)}",
        f"{n} {'Reise' if n == 1 else 'Reisen'} mit mindestens {MIN_CASE_MIN} Minuten Verspätung am Ziel",
        f"{_sum(claim)} = {euro(claim.raw_cents)}",
        *([f"Höchstens 25 % des Ticketpreises von {euro(claim.price_cents)}"] if capped else []),
        f"Beantragte Entschädigung: {euro(claim.payable_cents)}",
        "Grundlage: Deutschlandtarif Teil C (Zeitkarten) Nr. 8.1 und 8.2",
        "",
    ]
    rows = [
        f"{datetime.fromisoformat(c['planned_dep']):%d.%m.} {c['from_name']} – {c['to_name']}, "
        f"an {_hm(c['actual_arr'])} statt {_hm(c['planned_arr'])}, {c['arr_delay_min']} min"
        for c in claim.cases
    ]
    full = [*head, *rows, "", f"Züge und Gründe: siehe Anlage {appendix_name}"]
    if sum(max(1, -(-len(x) // SECTION6_WIDTH)) for x in full) <= SECTION6_LINES:
        return "\n".join(full)
    return "\n".join([*head, f"Alle {n} Reisen mit Zügen, Zeiten und Gründen: siehe Anlage {appendix_name}"])


# Wörtlich aus Teil C Nr. 8.1, geprüft am 27.12.2026 (Ausgabe vom 14.12.2025 ist die aktuelle)
TARIFF_QUOTE = (
    "„Inhaber einer Fahrkarte oder Fahrtberechtigung als Zeitkarte können auch wiederholte Verspätungsfälle "
    "ab 20 Minuten innerhalb der Geltungsdauer der Zeitkarte zusammenrechnen und gesammelt zur Erstattung "
    "bzw. Entschädigung bei den EVU geltend machen. In diesen Fällen wird für jeweils volle 60 Minuten "
    "Verspätung eine Erstattung bzw. Entschädigung in Höhe von 1,50 € für die 2. Wagenklasse […] geleistet.“"
)
TARIFF_SOURCE = (
    "Tarifbedingungen des Deutschlandtarifs, Teil C (Zeitkarten) Nr. 8.1, Stand 14.12.2025. Gilt für das "
    "Deutschland-Ticket nach Nr. 1.6 seiner Tarifbedingungen."
)


def appendix(claim: Claim, profile: Profile) -> dict:
    """Anlage: alle Reisen als Tabelle. Hier nur der Inhalt, das PDF zeichnet der Browser (trips-pdf.ts)."""
    first, last = _period(claim.month)
    hand = [by_hand(c) for c in claim.cases]
    source = "Geplante und tatsächliche Zeiten: Fahrplan- und Echtzeitdaten der DB InfraGO AG"
    return {
        "title": f"Verspätete Fahrten im {month_name(claim.month)}",
        "facts": [
            ["Name", profile.full_name],
            ["Ticket", f"Deutschland-Ticket, Vertragsnummer {profile.contract_number}"],
            ["Gültig", f"{first:%d.%m.%Y} bis {last:%d.%m.%Y}"],
            *([["Bahnen", ops]] if (ops := operators(claim)) else []),
        ],
        "rows": [
            {
                "date": f"{WEEKDAYS[d.weekday()]}, {d:%d.%m.}",
                "route": f"{c['from_name']} – {c['to_name']}",
                "planned": _hm(c["planned_arr"]),
                "actual": _hm(c["actual_arr"]),
                "delay": f"{c['arr_delay_min']} min",
                "details": details(c),
            }
            for c in claim.cases
            for d in [datetime.fromisoformat(c["planned_dep"])]
        ],
        "total": f"{claim.total_min} min",
        "sums": [
            [_sum(claim), euro(claim.raw_cents)],
            [f"Höchstens 25 % des Ticketpreises von {euro(claim.price_cents)}", euro(claim.cap_cents)],
            ["Beantragte Entschädigung", euro(claim.payable_cents)],
        ],
        "source": None if all(hand) else source + (", außer wo anders vermerkt." if any(hand) else "."),
        "quote": TARIFF_QUOTE,
        "quote_source": TARIFF_SOURCE,
    }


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
