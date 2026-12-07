"""Erzeugt src/tracker/data/stations_de.csv (EVA;Name) aus der trainline-eu/stations-Liste.

Quelle: https://github.com/trainline-eu/stations (ODbL 1.0, © trainline-eu und Mitwirkende).
Aufruf: uv run python scripts/build_stations.py <pfad/zu/stations.csv>
"""

import csv
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/tracker/data/stations_de.csv"


def main(src: str) -> None:
    rows: dict[str, str] = {}
    with open(src, encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter=";"):
            eva = r.get("db_id", "").strip()
            if r.get("country") == "DE" and eva.isdigit() and len(eva) == 7:
                rows.setdefault(eva, r["name"].strip())
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["eva", "name"])
        for eva, name in sorted(rows.items(), key=lambda x: x[1]):
            w.writerow([eva, name])
    print(f"{len(rows)} Bahnhöfe -> {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
