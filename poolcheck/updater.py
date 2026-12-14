"""Update-Funktion über GitHub Releases.

Zwei getrennte Kanäle:
- stable:  das neueste normale Release (GitHub "latest", Pre-Releases zählen nicht)
- nightly: das Pre-Release mit dem Tag "nightly", bei jedem Push auf den Zweig nightly neu gebaut

Ablauf: Die neueste Veröffentlichung (Release) des Kanals abfragen, die
Versionsnummer mit der eigenen vergleichen, das Setup (…_Setup_x.y.z.exe)
herunterladen, prüfen und still installieren. Das Setup schließt das laufende
Programm und startet die neue Version danach wieder.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

API_URL = "https://api.github.com/repos/{repo}/releases/latest"
API_URL_NIGHTLY = "https://api.github.com/repos/{repo}/releases/tags/nightly"
ZEITLIMIT = 15


class UpdateFehler(Exception):
    pass


@dataclass
class UpdateInfo:
    version: str          # z. B. "1.2.0"
    download_url: str
    dateiname: str
    groesse: int
    sha256: str           # leer, falls GitHub keinen Prüfwert liefert
    notizen: str
    seite: str            # Link zur Release-Seite


def version_tupel(v: str) -> tuple[int, ...]:
    """'v1.2.10' -> (1, 2, 10). Vergleicht korrekt, auch bei zweistelligen Teilen."""
    zahlen = re.findall(r"\d+", v.split("-")[0].split("+")[0])
    return tuple(int(z) for z in zahlen) or (0,)


def ist_neuer(kandidat: str, aktuell: str) -> bool:
    return version_tupel(kandidat) > version_tupel(aktuell)


def _anfrage(url: str) -> urllib.request.Request:
    return urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "PoolCheck-Updater",
    })


def hole_neueste_version(repo: str, kanal: str = "stable") -> UpdateInfo:
    """Fragt GitHub nach dem neuesten Release des Kanals und dessen Setup-Datei."""
    if "DEIN-GITHUB-NAME" in repo:
        raise UpdateFehler("Im Programm ist noch kein GitHub-Repository eingetragen "
                           "(GITHUB_REPO in poolcheck/__init__.py).")
    try:
        url = (API_URL_NIGHTLY if kanal == "nightly" else API_URL).format(repo=repo)
        with urllib.request.urlopen(_anfrage(url), timeout=ZEITLIMIT) as r:
            daten = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            if kanal == "nightly":
                raise UpdateFehler("Zurzeit gibt es keine Nightly-Version (wird vielleicht gerade "
                                   "neu gebaut). Bitte später erneut versuchen.") from e
            raise UpdateFehler("Keine Veröffentlichung gefunden. Ist das Repository öffentlich "
                               "und gibt es schon ein Release?") from e
        if e.code == 403:
            raise UpdateFehler("GitHub hat die Anfrage abgelehnt (zu viele Anfragen). "
                               "Bitte später erneut versuchen.") from e
        raise UpdateFehler(f"GitHub-Fehler {e.code}: {e.reason}") from e
    except (urllib.error.URLError, OSError) as e:
        raise UpdateFehler(f"Keine Verbindung zu GitHub: {getattr(e, 'reason', e)}") from e

    setup = next((a for a in daten.get("assets", []) if _passendes_setup(a.get("name", ""), kanal)), None)
    if kanal == "nightly":
        # Tag ist immer "nightly"; die Version steht im Dateinamen: PoolCheck-Nightly_Setup_1.0.3.57.exe
        treffer = re.search(r"_Setup_([\d.]+)\.exe$", setup["name"]) if setup else None
        version = treffer.group(1) if treffer else ""
    else:
        version = str(daten.get("tag_name", "")).lstrip("vV")
    if not version or not setup:
        raise UpdateFehler("Das neueste Release enthält keine Setup-Datei.")

    digest = str(setup.get("digest") or "")
    return UpdateInfo(
        version=version,
        download_url=setup["browser_download_url"],
        dateiname=setup["name"],
        groesse=int(setup.get("size") or 0),
        sha256=digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "",
        notizen=str(daten.get("body") or "").strip(),
        seite=str(daten.get("html_url") or ""),
    )


def _passendes_setup(name: str, kanal: str) -> bool:
    name = name.lower()
    if not (name.endswith(".exe") and "setup" in name):
        return False
    return ("nightly" in name) == (kanal == "nightly")


def pruefe_update(aktuelle_version: str, repo: str, kanal: str = "stable") -> Optional[UpdateInfo]:
    """Gibt UpdateInfo zurück, wenn es im Kanal eine neuere Version gibt, sonst None."""
    info = hole_neueste_version(repo, kanal)
    return info if ist_neuer(info.version, aktuelle_version) else None


def lade_herunter(info: UpdateInfo,
                  fortschritt: Optional[Callable[[int, int], None]] = None,
                  abbruch: Optional[Callable[[], bool]] = None) -> str:
    """Lädt das Setup in einen Temp-Ordner und prüft Größe und SHA-256."""
    ziel_ordner = tempfile.mkdtemp(prefix="poolcheck_update_")
    ziel = os.path.join(ziel_ordner, os.path.basename(info.dateiname))
    pruefsumme = hashlib.sha256()
    geladen = 0
    try:
        with urllib.request.urlopen(_anfrage(info.download_url), timeout=ZEITLIMIT) as r, \
                open(ziel, "wb") as f:
            gesamt = int(r.headers.get("Content-Length") or info.groesse or 0)
            while True:
                if abbruch and abbruch():
                    raise UpdateFehler("Download abgebrochen.")
                block = r.read(256 * 1024)
                if not block:
                    break
                f.write(block)
                pruefsumme.update(block)
                geladen += len(block)
                if fortschritt:
                    fortschritt(geladen, gesamt)
    except (urllib.error.URLError, OSError) as e:
        raise UpdateFehler(f"Download fehlgeschlagen: {getattr(e, 'reason', e)}") from e

    if info.groesse and geladen != info.groesse:
        raise UpdateFehler("Download unvollständig. Bitte erneut versuchen.")
    if info.sha256 and pruefsumme.hexdigest() != info.sha256:
        raise UpdateFehler("Prüfsumme stimmt nicht. Die Datei wurde nicht installiert.")
    return ziel


def starte_installation(setup_pfad: str) -> None:
    """Startet das Inno-Setup still. Danach muss sich das Programm beenden."""
    if os.name != "nt":
        raise UpdateFehler("Die Installation ist nur unter Windows möglich.")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        [setup_pfad, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
        creationflags=flags, close_fds=True,
    )
