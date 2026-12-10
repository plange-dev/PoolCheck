"""Fortlaufende Versionsnummern für PoolCheck.

Regel: Jede neue Version zählt die letzte Stelle hoch, 1.0.0 -> 1.0.1 -> ... -> 1.0.9.
Statt 1.0.10 folgt 1.1.0. Genauso folgt auf 1.9.9 die Version 2.0.0.

Aufruf:
  python tools/version.py aktuell     zeigt die aktuelle Version
  python tools/version.py naechste    zeigt die nächste Version (ändert nichts)
  python tools/version.py erhoehen    trägt die nächste Version in poolcheck/__init__.py ein
  python tools/version.py release     für GitHub Actions: Ist die aktuelle Version noch nicht
                                      veröffentlicht (kein Git-Tag), bleibt sie. Sonst wird erhöht.
                                      Gibt die Version für das Release aus.
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys

DATEI = pathlib.Path(__file__).resolve().parent.parent / "poolcheck" / "__init__.py"
MUSTER = re.compile(r'^__version__ = "(\d+)\.(\d+)\.(\d+)"$', re.MULTILINE)
GRENZE = 10  # bei 10 wird auf die nächsthöhere Stelle umgesprungen


def naechste_version(version: str) -> str:
    major, minor, patch = (int(x) for x in version.split("."))
    patch += 1
    if patch >= GRENZE:
        patch, minor = 0, minor + 1
    if minor >= GRENZE:
        minor, major = 0, major + 1
    return f"{major}.{minor}.{patch}"


def aktuelle_version() -> str:
    treffer = MUSTER.search(DATEI.read_text(encoding="utf-8"))
    if not treffer:
        sys.exit(f"Keine Versionsnummer in {DATEI} gefunden.")
    return ".".join(treffer.groups())


def schreibe_version(version: str) -> None:
    text = DATEI.read_text(encoding="utf-8")
    DATEI.write_text(MUSTER.sub(f'__version__ = "{version}"', text, count=1), encoding="utf-8")


def tag_existiert(version: str) -> bool:
    ergebnis = subprocess.run(["git", "tag", "--list", f"v{version}"],
                              capture_output=True, text=True, check=True)
    return bool(ergebnis.stdout.strip())


def main() -> None:
    befehl = sys.argv[1] if len(sys.argv) > 1 else "aktuell"
    version = aktuelle_version()
    if befehl == "aktuell":
        print(version)
    elif befehl == "naechste":
        print(naechste_version(version))
    elif befehl == "erhoehen":
        neu = naechste_version(version)
        schreibe_version(neu)
        print(neu)
    elif befehl == "release":
        while tag_existiert(version):
            version = naechste_version(version)
        schreibe_version(version)
        print(version)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
