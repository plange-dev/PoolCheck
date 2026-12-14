"""Mehrere gespeicherte PoolCheck-Listen (.xlsx, .csv, .ods) zu einer zusammenführen.

- Jede Datei (erkannt am Pfad) kommt nur einmal vor.
- Steht dieselbe Datei in mehreren Listen, zählt der Eintrag aus der neuesten Liste.
  Weicht der Status in einer anderen Liste ab, steht das im Hinweis.
- Die Spalte "Quelle" nennt die Liste(n), in denen der Eintrag vorkam.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import zipfile
from dataclasses import dataclass, field, replace
from typing import Callable, Optional
from xml.etree import ElementTree

from . import core

# Spaltenüberschrift in der Liste -> Feld in core.Ergebnis
FELDER = {
    "Datei": "datei", "Mein Datum": "mein_datum", "Pool-Datum": "pool_datum", "Status": "status",
    "Hinweis": "hinweis", "Pfad": "pfad", "Pool-Pfad": "pool_pfad", "Quelle": "quelle",
}
# Blätter, in denen die Einträge stehen (in dieser Reihenfolge gesucht)
DATENBLAETTER = ("Alle", "Vergleich")


class ListenFehler(Exception):
    pass


@dataclass
class Liste:
    name: str                               # Dateiname der Liste, wird als Quelle angezeigt
    pfad: str
    erstellt: Optional[dt.datetime]         # aus dem Blatt "Übersicht" oder Änderungsdatum der Datei
    eintraege: list[core.Ergebnis] = field(default_factory=list)
    ist_kombiniert: bool = False            # Liste ist selbst schon eine kombinierte Liste


# ------------------------------------------------------------- Lesen
def _als_text(wert) -> str:
    """Zellwert wie im Programm anzeigen; Datumswerte als TT.MM.JJ."""
    if wert is None:
        return ""
    if isinstance(wert, dt.datetime):
        wert = wert.date()
    if isinstance(wert, dt.date):
        return wert.strftime("%d.%m.%y")
    text = str(wert).strip()
    datum = core.parse_datum(text)
    return datum.strftime("%d.%m.%y") if datum else text


def _zeilen_zu_eintraegen(zeilen: list[list], quelle: str) -> list[core.Ergebnis]:
    if not zeilen:
        return []
    kopf = [str(k or "").strip() for k in zeilen[0]]
    if "Datei" not in kopf or "Status" not in kopf:
        raise ListenFehler("Keine PoolCheck-Liste (Spalten „Datei“ und „Status“ fehlen).")
    index = {FELDER[k]: i for i, k in enumerate(kopf) if k in FELDER}
    eintraege = []
    for zeile in zeilen[1:]:
        werte = {f: _als_text(zeile[i]) if i < len(zeile) else "" for f, i in index.items()}
        if not werte.get("datei"):
            continue
        # Die Datumsspalten bleiben "-", wenn dort kein Datum stand
        for f in ("mein_datum", "pool_datum"):
            werte[f] = werte.get(f) or "-"
        werte.setdefault("pfad", "")
        werte.setdefault("hinweis", "")
        werte.setdefault("pool_pfad", "")
        werte["quelle"] = quelle   # bei einer schon kombinierten Liste: deren Dateiname
        eintraege.append(core.Ergebnis(**werte))
    return eintraege


def _erstellt_aus_uebersicht(zeilen: list[list]) -> Optional[dt.datetime]:
    for zeile in zeilen:
        if zeile and str(zeile[0] or "").strip() == "Erstellt am" and len(zeile) > 1:
            wert = zeile[1]
            if isinstance(wert, dt.datetime):
                return wert
            try:
                return dt.datetime.strptime(str(wert).strip(), "%d.%m.%Y %H:%M")
            except ValueError:
                return None
    return None


def _lese_xlsx(pfad: str) -> tuple[list[list], list[list]]:
    from openpyxl import load_workbook
    wb = load_workbook(pfad, read_only=True, data_only=True)
    try:
        name = next((n for n in DATENBLAETTER if n in wb.sheetnames), wb.sheetnames[0])
        daten = [list(z) for z in wb[name].iter_rows(values_only=True)]
        uebersicht = ([list(z) for z in wb["Übersicht"].iter_rows(values_only=True)]
                      if "Übersicht" in wb.sheetnames else [])
    finally:
        wb.close()
    return daten, uebersicht


def _lese_csv(pfad: str) -> tuple[list[list], list[list]]:
    with open(pfad, encoding="utf-8-sig", newline="") as f:
        probe = f.read(4096)
        f.seek(0)
        trenner = ";" if probe.count(";") >= probe.count(",") else ","
        return [list(z) for z in csv.reader(f, delimiter=trenner)], []


_ODS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
}


def _ods_tabelle(tabelle: ElementTree.Element) -> list[list]:
    """Liest eine ODS-Tabelle; berücksichtigt zusammengefasste Wiederholungen (LibreOffice)."""
    t, o = "{%s}" % _ODS["table"], "{%s}" % _ODS["office"]
    zeilen: list[list] = []
    for zeile in tabelle.iter(t + "table-row"):
        werte: list = []
        for zelle in zeile:
            if zelle.tag not in (t + "table-cell", t + "covered-table-cell"):
                continue
            wdh = min(int(zelle.get(t + "number-columns-repeated", "1")), 64)
            if zelle.get(o + "value-type") == "date":
                roh = zelle.get(o + "date-value", "")
                try:
                    wert = dt.datetime.fromisoformat(roh)
                except ValueError:
                    wert = roh
            else:
                wert = "\n".join("".join(p.itertext()) for p in zelle.iter("{%s}p" % _ODS["text"]))
            werte.extend([wert] * wdh)
        while werte and werte[-1] in ("", None):
            werte.pop()
        if werte:
            zeilen.extend([werte] * min(int(zeile.get(t + "number-rows-repeated", "1")), 1000))
    return zeilen


def _lese_ods(pfad: str) -> tuple[list[list], list[list]]:
    with zipfile.ZipFile(pfad) as z:
        wurzel = ElementTree.fromstring(z.read("content.xml"))
    t = "{%s}" % _ODS["table"]
    tabellen = {tab.get(t + "name"): tab for tab in wurzel.iter(t + "table")}
    if not tabellen:
        return [], []
    name = next((n for n in DATENBLAETTER if n in tabellen), next(iter(tabellen)))
    uebersicht = _ods_tabelle(tabellen["Übersicht"]) if "Übersicht" in tabellen else []
    return _ods_tabelle(tabellen[name]), uebersicht


def lese_liste(pfad: str) -> Liste:
    """Liest eine von PoolCheck gespeicherte Liste."""
    endung = os.path.splitext(pfad)[1].lower()
    lesen: dict[str, Callable[[str], tuple[list[list], list[list]]]] = {
        ".xlsx": _lese_xlsx, ".csv": _lese_csv, ".ods": _lese_ods,
    }
    if endung not in lesen:
        raise ListenFehler(f"Format {endung or '(ohne Endung)'} wird nicht unterstützt (.xlsx, .csv, .ods).")
    name = os.path.basename(pfad)
    try:
        daten, uebersicht = lesen[endung](pfad)
    except ListenFehler:
        raise
    except PermissionError as e:
        raise ListenFehler(f"{name}: Datei ist gesperrt (vielleicht noch in Excel geöffnet).") from e
    except Exception as e:  # noqa: BLE001 – beschädigte oder fremde Dateien verständlich melden
        raise ListenFehler(f"{name}: Datei kann nicht gelesen werden ({e}).") from e
    try:
        eintraege = _zeilen_zu_eintraegen(daten, name)
    except ListenFehler as e:
        raise ListenFehler(f"{name}: {e}") from e
    erstellt = _erstellt_aus_uebersicht(uebersicht)
    if erstellt is None:
        erstellt = dt.datetime.fromtimestamp(os.path.getmtime(pfad))
    kopf = [str(k or "").strip() for k in (daten[0] if daten else [])]
    return Liste(name, pfad, erstellt, eintraege, ist_kombiniert="Quelle" in kopf)


ENDUNGEN = (".xlsx", ".csv", ".ods")


def listen_im_ordner(ordner: str) -> tuple[list[Liste], list[str]]:
    """Liest alle PoolCheck-Listen in einem Ordner (ohne Unterordner).

    Übersprungen werden: Sperrdateien von Excel/LibreOffice, fremde Tabellen und bereits
    kombinierte Listen (sonst würde ein gespeichertes Ergebnis beim nächsten Mal mitgezählt).
    Gibt die Listen und die Gründe für übersprungene Dateien zurück.
    """
    listen: list[Liste] = []
    uebersprungen: list[str] = []
    try:
        namen = sorted(os.listdir(ordner), key=str.lower)
    except OSError as e:
        raise ListenFehler(f"Ordner kann nicht gelesen werden: {e.strerror or e}") from e
    for name in namen:
        pfad = os.path.join(ordner, name)
        if (not name.lower().endswith(ENDUNGEN) or name.startswith(("~$", ".~lock"))
                or not os.path.isfile(pfad)):
            continue
        try:
            liste = lese_liste(pfad)
        except ListenFehler as e:
            uebersprungen.append(str(e))
            continue
        if liste.ist_kombiniert:
            uebersprungen.append(f"{name}: schon eine kombinierte Liste")
            continue
        listen.append(liste)
    return listen, uebersprungen


# -------------------------------------------------------- Kombinieren
def _schluessel(e: core.Ergebnis) -> str:
    if e.pfad:
        return e.pfad.replace("/", "\\").lower()   # Windows-Pfade: Groß-/Kleinschreibung egal
    return "datei:" + e.datei.lower()


def kombiniere(listen: list[Liste]) -> list[core.Ergebnis]:
    """Führt die Listen zusammen. Bei gleicher Datei gewinnt die neueste Liste."""
    # Neueste zuerst; bei gleicher Zeit zählt die später ausgewählte Liste
    neueste_zuerst = [l for _, l in sorted(enumerate(listen), reverse=True,
                                           key=lambda il: (il[1].erstellt or dt.datetime.min, il[0]))]
    ergebnis: dict[str, core.Ergebnis] = {}
    vorkommen: dict[str, list[tuple[str, core.Ergebnis]]] = {}
    for liste in neueste_zuerst:
        for e in liste.eintraege:
            k = _schluessel(e)
            vorkommen.setdefault(k, []).append((liste.name, e))
            if k not in ergebnis:
                ergebnis[k] = replace(e, quelle=liste.name)

    for k, e in ergebnis.items():
        alle = vorkommen[k]
        if len(alle) < 2:
            continue
        namen = list(dict.fromkeys(n for n, _ in alle))
        e.quelle = ", ".join(namen)
        abweichend = [f"{n}: {x.status}" for n, x in alle[1:] if x.status != e.status]
        if abweichend:
            zusatz = "Ältere Liste abweichend – " + "; ".join(abweichend)
            e.hinweis = f"{e.hinweis} | {zusatz}" if e.hinweis else zusatz
    # Abweichungen zuerst
    return sorted(ergebnis.values(), key=lambda e: (e.status == core.GLEICH, e.datei.lower()))
