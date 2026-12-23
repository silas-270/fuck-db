"""Entschädigung fürs Deutschland-Ticket: Berechnung je Monat und Text des Antrags.

Rechtsgrundlage (gelesen am 07.12.2026 auf www.deutschlandtarifverbund.de/tarif):

- Tarifbedingungen für das Deutschland-Ticket (Stand 15.06.2026), Nr. 1.6: Für Bahnfahrten gelten die
  Fahrgastrechte nach Teil A Nr. 8 und Teil C Nr. 8 des Deutschlandtarifs. Die DB-Beförderungsbedingungen
  verweisen in Nr. 3.10.3 selbst darauf. Geltungsdauer des Tickets ist der Kalendermonat.
- Teil C Nr. 8.1 (Stand 14.12.2025): je Einzelfall ab 60 Minuten 1,50 € (2. Klasse). „Inhaber einer
  Fahrkarte oder Fahrtberechtigung als Zeitkarte können auch wiederholte Verspätungsfälle ab 20 Minuten
  innerhalb der Geltungsdauer der Zeitkarte zusammenrechnen und gesammelt zur Erstattung bzw. Entschädigung
  bei den EVU geltend machen. In diesen Fällen wird für jeweils volle 60 Minuten Verspätung eine Erstattung
  bzw. Entschädigung in Höhe von 1,50 € für die 2. Wagenklasse […] geleistet. Insgesamt werden max. 25 % des
  gezahlten Zeitkartenpreises ausgezahlt. Eine Zahlung erfolgt jeweils auf Antrag, wenn der Anspruch den
  Betrag von 4 € (Bagatellgrenze) überschreitet.“
  Wir rechnen nur zusammen: Jeder Einzelfall ab 60 Minuten bringt mindestens eine volle Stunde in die
  Summe, die Summe ist also nie weniger wert als die Einzelfälle.
- Teil C Nr. 8.2: gesammelt einreichen, bei Monatskarten nach Ablauf der Geltungsdauer. Fahrkarten ohne
  Preisaufdruck (das Deutschland-Ticket) brauchen einen Beleg über den gezahlten Preis.
- Teil A Nr. 8.2 (Stand 13.12.2026): Maßgeblich ist die Verspätung am Zielbahnhof, bei uns die echte
  Ankunft in B. Nr. 8.2.6: kein Anspruch bei außergewöhnlichen Umständen außerhalb des Bahnbetriebs
  oder bei Verhalten Dritter. Nr. 8.2.8: Verjährung ein Jahr nach Ablauf der Geltungsdauer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from tracker.config import Profile, regular_price_cents

MIN_CASE_MIN = 20  # Fälle ab 20 min dürfen zusammengerechnet werden
UNIT_MIN = 60  # je volle 60 Minuten …
RATE_CENTS = 150  # … 1,50 € (2. Klasse; das Deutschland-Ticket gilt nur in der 2. Klasse)
CAP_PERCENT = 25  # höchstens 25 % des gezahlten Preises
BAGATELLE_CENTS = 400  # Zahlung nur, wenn der Anspruch 4 € ÜBERSCHREITET

TO = "EUAntragFGR@deutschebahn.com"  # bahn.de: E-Mail-Weg fürs EU-Antragsformular
SUBJECT_PREFIX = "Fahrgastrechte: EU-Antragsformular"  # Betreff, den bahn.de für diesen Weg verlangt

# Ursachen, für die laut Teil A Nr. 8.2.6 meist kein Anspruch besteht. Nur ein Hinweis für die Prüfung:
# Die Bahn muss den Ausschluss nachweisen; eine gemeldete Ursache betrifft nicht immer die Verspätung in B.
EXCLUSION_WORDS = (
    "personen im gleis",
    "person im gleis",
    "personenunfall",
    "notarzt",
    "ärztliche versorgung",
    "polizei",
    "feuerwehr",
    "notbremse",
    "vandalismus",
    "diebstahl",
    "sabotage",
    "bombe",
    "bombendrohung",
    "unwetter",
    "sturm",
    "hochwasser",
    "witterung",
    "unfall an einem bahnübergang",
    "bahnübergang",
    "gegenstände im gleis",
    "tiere im gleis",
    "baum",
)


def exclusion_hints(cause_codes: list[str]) -> list[str]:
    """Gemeldete Ursachen, die nach einem Ausschlussgrund klingen (Text ohne führenden Code)."""
    out = []
    for c in cause_codes:
        text = c.split(" ", 1)[1] if " " in c and c.split(" ", 1)[0].isdigit() else c
        if any(w in text.casefold() for w in EXCLUSION_WORDS) and text not in out:
            out.append(text)
    return out


def euro(cents: int) -> str:
    return f"{cents // 100},{cents % 100:02d} €"


def next_month(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def month_start(month: str) -> date:
    y, m = map(int, month.split("-"))
    return date(y, m, 1)


@dataclass(frozen=True)
class Price:
    """Gezahlter Monatspreis. Maßgeblich ist der Preis laut hochgeladener Rechnung des Monats; bis dahin
    eine Prognose: Preis der letzten Rechnung davor, sonst der reguläre Preis."""

    cents: int
    source: str  # beleg | vormonat | regulaer
    from_month: str | None = None  # Monat der Rechnung, aus der der Preis stammt

    @property
    def forecast(self) -> bool:
        return self.source != "beleg"


def price_for(month: str, receipts: dict[str, int]) -> Price:
    """`receipts`: Monat -> gezahlter Preis in Cent, für alle Monate mit hochgeladener Rechnung."""
    if month in receipts:
        return Price(receipts[month], "beleg", month)
    earlier = [m for m in receipts if m < month]
    if earlier:
        m = max(earlier)
        return Price(receipts[m], "vormonat", m)
    return Price(regular_price_cents(month), "regulaer")


@dataclass(frozen=True)
class Skipped:
    id: int
    reason: str


@dataclass(frozen=True)
class Claim:
    """Anspruch eines Monats aus den bestätigten Fällen."""

    month: str
    price: Price
    cases: list[dict]  # zählen, in Reihenfolge der Abfahrt
    skipped: list[Skipped] = field(default_factory=list)

    @property
    def price_cents(self) -> int:
        return self.price.cents

    @property
    def total_min(self) -> int:
        return sum(c["arr_delay_min"] for c in self.cases)

    @property
    def units(self) -> int:
        return self.total_min // UNIT_MIN

    @property
    def raw_cents(self) -> int:
        return self.units * RATE_CENTS

    @property
    def cap_cents(self) -> int:
        return self.price_cents * CAP_PERCENT // 100

    @property
    def payable_cents(self) -> int:
        return min(self.raw_cents, self.cap_cents)

    @property
    def due(self) -> bool:
        """Wird ausgezahlt: Anspruch über der Bagatellgrenze."""
        return self.payable_cents > BAGATELLE_CENTS

    @property
    def cap_reached(self) -> bool:
        return self.raw_cents >= self.cap_cents

    @property
    def min_for_due(self) -> int | None:
        """Minuten, ab denen ausgezahlt wird (None: Obergrenze liegt unter der Bagatellgrenze)."""
        if self.cap_cents <= BAGATELLE_CENTS:
            return None
        return (BAGATELLE_CENTS // RATE_CENTS + 1) * UNIT_MIN

    @property
    def min_for_cap(self) -> int:
        return -(-self.cap_cents // RATE_CENTS) * UNIT_MIN

    @property
    def sendable_from(self) -> date:
        """Teil C Nr. 8.2: gesammelt erst nach Ablauf der Geltungsdauer (Kalendermonat)."""
        return month_start(next_month(self.month))

    @property
    def expires(self) -> date:
        """Teil A Nr. 8.2.8: Verjährung ein Jahr nach Ablauf der Geltungsdauer."""
        d = self.sendable_from
        return d.replace(year=d.year + 1)

    def phase(self, today: date, sent: bool = False) -> str:
        """sammeln | obergrenze (Monat läuft, Deckel erreicht) | beleg_fehlt | bereit | verfallen |
        verjaehrt | gesendet"""
        if sent:
            return "gesendet"
        if today < self.sendable_from:
            return "obergrenze" if self.cap_reached else "sammeln"
        if not self.due:
            return "verfallen"
        if today >= self.expires:
            return "verjaehrt"
        return "beleg_fehlt" if self.price.forecast else "bereit"


def _numbers(c: dict) -> set[str]:
    return {c["train_number"], *(p["train_number"] for p in c.get("coupled") or [])}


def span(c: dict) -> tuple[datetime, datetime]:
    """Von der echten Abfahrt bis zur echten Ankunft"""
    return (
        datetime.fromisoformat(c.get("actual_dep") or c["planned_dep"]),
        datetime.fromisoformat(c.get("actual_arr") or c["planned_arr"]),
    )


def overlap(a: dict, b: dict) -> bool:
    """Zwei Reisen zur selben Zeit: Man kann nur auf einer gewesen sein."""
    (a0, a1), (b0, b1) = span(a), span(b)
    return a0 < b1 and b0 < a1


def evaluate(month: str, confirmed: list[dict], price: Price) -> Claim:
    """Welche bestätigten Fälle zählen und was sie wert sind.

    Zählt: echte Ankunft am Ziel mindestens 20 min zu spät. Eine Reise mit Umstiegen ist ein Fall (Auskunft
    der DB vom 23.12.2026). Reisen zur selben Zeit zählen nur einmal, ebenso derselbe Zug am selben Tag bei
    früher einzeln bestätigten Fahrten: sonst wäre es ein doppelter Antrag.
    """
    counted: list[dict] = []
    skipped: list[Skipped] = []
    for c in sorted(confirmed, key=lambda c: c["planned_dep"]):
        delay = c.get("arr_delay_min")
        if delay is None or delay < MIN_CASE_MIN:
            skipped.append(Skipped(c["id"], f"Ankunft in {c['to_name']} unter {MIN_CASE_MIN} min zu spät"))
            continue
        twin = next(
            (
                k
                for k in counted
                if overlap(k, c)
                or (
                    not (k.get("legs") and c.get("legs"))
                    and k["service_date"] == c["service_date"]
                    and _numbers(k) & _numbers(c)
                )
            ),
            None,
        )
        if twin is not None:
            skipped.append(Skipped(c["id"], "zur selben Zeit ist schon eine Reise gezählt"))
            continue
        counted.append(c)
    return Claim(month, price, counted, skipped)


# --- Text des Antrags --------------------------------------------------------------------------------
MONTHS = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember")  # fmt: skip
WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def month_name(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{MONTHS[m - 1]} {y}"


def _hm(iso: str | None) -> str:
    return datetime.fromisoformat(iso).strftime("%H:%M") if iso else "–"


def attachment_names(month: str, receipt_name: str | None) -> dict[str, str | None]:
    return {
        "form": f"EU-Antragsformular-{month}.pdf",
        "appendix": f"Aufstellung-{month}.txt",
        "receipt": receipt_name,
    }


def render(claim: Claim, profile: Profile, receipt_name: str | None = None, mask_iban: bool = True) -> dict:
    """Betreff und Begleittext der Mail. Ohne LLM, nur aus den Fällen und dem Profil.

    Der eigentliche Antrag ist das ausgefüllte EU-Formular im Anhang (euform.py), dazu die Aufstellung
    und die Rechnung. `mask_iban`: für die Anzeige im Dashboard; der Versand setzt die volle IBAN ein.
    """
    p = profile
    first, last = month_start(claim.month), month_start(next_month(claim.month))
    last_day = date.fromordinal(last.toordinal() - 1)
    n = len(claim.cases)
    files = attachment_names(claim.month, receipt_name)
    capped = claim.raw_cents > claim.cap_cents
    amount = (
        f"{claim.total_min} Minuten ergeben {claim.units} volle Stunden zu je {euro(RATE_CENTS)}, "
        f"also {euro(claim.raw_cents)}"
        + (
            f", begrenzt auf 25 % des gezahlten Preises von {euro(claim.price_cents)}: "
            f"{euro(claim.payable_cents)}."
            if capped
            else "."
        )
    )
    iban = p.iban_masked if mask_iban else p.iban
    lines = [
        "Sehr geehrte Damen und Herren,",
        "",
        f"anbei mein Antrag auf Entschädigung für wiederholte Verspätungen mit meinem Deutschland-Ticket "
        f"(Vertragsnummer {p.contract_number}) im Geltungszeitraum {first:%d.%m.%Y} bis {last_day:%d.%m.%Y}, "
        "nach Teil C Nr. 8.1 und 8.2 der Tarifbedingungen für Zeitkarten im Deutschlandtarif (in Verbindung "
        "mit Nr. 1.6 der Tarifbedingungen für das Deutschland-Ticket).",
        "",
        f"Es geht um {n} {'Reise' if n == 1 else 'Reisen'} im Nahverkehr, die jeweils mindestens "
        f"{MIN_CASE_MIN} Minuten verspätet an meinem Reiseziel angekommen sind, zusammen "
        f"{claim.total_min} Minuten. {amount}",
        f"Ich beantrage daher eine Entschädigung von {euro(claim.payable_cents)} als Überweisung "
        f"auf das Konto von {p.holder}, IBAN {iban}.",
        "",
        "Im Anhang:",
        f"- {files['form']}: das ausgefüllte EU-Antragsformular",
        f"- {files['appendix']}: die Aufstellung aller Reisen mit geplanten und genutzten Zügen",
        f"- {files['receipt'] or 'Rechnung (fehlt noch)'}: die Rechnung über den gezahlten Preis von "
        f"{euro(claim.price_cents)}, da das Deutschland-Ticket keinen Preisaufdruck hat",
        "",
        "Mit freundlichen Grüßen",
        "",
        p.full_name,
        p.street,
        f"{p.zip} {p.city}",
        p.email,
    ]
    return {
        "to": TO,
        "subject": f"{SUBJECT_PREFIX} – Deutschland-Ticket {p.contract_number}, {month_name(claim.month)}",
        "body": "\n".join(lines) + "\n",
        "attachments": [{"kind": k, "name": v} for k, v in files.items()],
    }
