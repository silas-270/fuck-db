"""Nimmt echte OpenBoards-Antworten als Test-Fixtures auf (braucht DB_CLIENT_ID / DB_API_KEY).

    uv run python scripts/record_openboards.py 8000096 [weitere EVAs ...]

Schreibt tests/fixtures/openboards/real_<eva>_<arr|dep>_<zeit>.json und prüft, ob der Parser
die Antwort versteht. Danach die Parser-Tests auf die echten Dateien umstellen.
"""

import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tracker.model import Kind
from tracker.source.openboards import OpenBoardsSource, parse_board

OUT = Path(__file__).resolve().parents[1] / "tests/fixtures/openboards"


def main(evas: list[str]) -> None:
    src = OpenBoardsSource(
        os.environ.get(
            "OPENBOARDS_URL", "https://apis.deutschebahn.com/db-api-marketplace/apis/open-boards/v1"
        ),
        os.environ["DB_CLIENT_ID"],
        os.environ["DB_API_KEY"],
    )
    start = datetime.now(UTC) - timedelta(minutes=30)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M")
    for eva in evas:
        for kind in (Kind.ARR, Kind.DEP):
            doc = src.raw(kind, eva, start, 120)
            path = OUT / f"real_{eva}_{kind.value}_{stamp}.json"
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            try:
                events = parse_board(doc, kind, eva)
                print(f"{path.name}: {len(events)} Einträge geparst")
            except Exception as e:  # bewusst breit: Diagnose
                print(f"{path.name}: PARSER-FEHLER {type(e).__name__}: {e}")


if __name__ == "__main__":
    main(sys.argv[1:])
