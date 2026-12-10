"""Fortlaufende Versionsnummern für PoolCheck.

Regel: Jede neue Version zählt die letzte Stelle hoch, 1.0.0 -> 1.0.1 -> ... -> 1.0.9.
Statt 1.0.10 folgt 1.1.0. Genauso folgt auf 1.9.9 die Version 2.0.0.

Aufruf:
  python tools/version.py aktuell     zeigt die aktuelle Version
  python tools/version.py naechste    zeigt die nächste Version (ändert nichts)
  python tools/version.py erhoehen    trägt die nächste Version in poolcheck/__init__.py ein
  python tools/version.py release     für GitHub Actions: nimmt die nächste Nummer nach dem
                                      höchsten Git-Tag (oder die Nummer aus der Datei, wenn sie
                                      höher und noch nicht vergeben ist), trägt sie in die Datei
                                      ein und gibt sie aus.

  python tools/version.py nightly     für den Zweig nightly: setzt die Version auf eine Nummer
                                      über dem letzten Release (höchster Tag). Eine bewusst noch
                                      höher gesetzte Nummer bleibt erhalten.

Die Versionsnummer wird nur im Release-Tag gespeichert, nicht auf dem Zweig main.
Maßgeblich ist deshalb immer der höchste Tag (v1.0.0, v1.0.1, ...).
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


def _tupel(version: str) -> tuple[int, int, int]:
    major, minor, patch = (int(x) for x in version.split("."))
    return major, minor, patch


def vorhandene_tags() -> list[str]:
    ergebnis = subprocess.run(["git", "tag", "--list", "v*"], capture_output=True, text=True, check=True)
    return [t.strip()[1:] for t in ergebnis.stdout.splitlines()
            if re.fullmatch(r"v\d+\.\d+\.\d+", t.strip())]


def release_version(datei_version: str, tags: list[str]) -> str:
    """Nächste freie Nummer: nach dem höchsten Tag, außer die Datei nennt schon eine höhere."""
    if not tags:
        return datei_version
    hoechste = max(tags, key=_tupel)
    if _tupel(datei_version) > _tupel(hoechste):
        return datei_version          # z. B. bewusst auf 2.0.0 gesetzt
    return naechste_version(hoechste)


def nightly_version(datei_version: str, tags: list[str]) -> str:
    """nightly ist immer eine Nummer höher als das letzte Release."""
    if not tags:
        return naechste_version(datei_version)
    soll = naechste_version(max(tags, key=_tupel))
    return datei_version if _tupel(datei_version) > _tupel(soll) else soll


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
        version = release_version(version, vorhandene_tags())
        schreibe_version(version)
        print(version)
    elif befehl == "nightly":
        neu = nightly_version(version, vorhandene_tags())
        if neu != version:
            schreibe_version(neu)
        print(neu)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
