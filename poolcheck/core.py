"""Kernlogik: Datum aus Interleaf-/QuickSilver-Dateien lesen und Ordner vergleichen.

Interleaf speichert das Datum im Kopf-/Fußbereich in den Feldern "X:Datum" und
"Erstellt:am", z. B. als "06.10.16". Manche Zeichen im Text sind mit einem
Zusatz-Bit (+128) markiert; Ziffern und Punkte werden vor der Suche zurückgewandelt.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import os
import re
from dataclasses import dataclass
from typing import Callable, Iterable, Optional, Union

# --- Status-Texte -----------------------------------------------------------
GLEICH = "Gleich"
POOL_NEUER = "Pool ist neuer"
MEINE_NEUER = "Meine ist neuer"
NICHT_IM_POOL = "Nicht im Pool"
KEIN_DATUM = "Kein Datum gefunden"

# --- Suchmuster ---------------------------------------------------------------
# Markierte Ziffern (0xB0–0xB9) und markierten Punkt (0xAE) zurückwandeln.
_ENTMARKIEREN = bytes.maketrans(bytes(range(0xB0, 0xBA)) + b"\xae", b"0123456789.")

# 1. Datums-Komponenten im Kopf-/Fußbereich. Die Komponente kann am Anfang oder am Ende des
#    Satzes stehen, das Datum also dahinter oder davor. Deshalb zählt der NÄCHSTE datumsähnliche
#    Eintrag in beide Richtungen: ein echtes Datum (06.10.16) oder ein Platzhalter (xx.xx.xx).
# 2. Ohne Treffer dort: das ganze Dokument durchsuchen. Ein ausdrücklicher Platzhalter
#    (nicht die Vorlage "TT.MM.JJ") bedeutet "kein Datum eingetragen"; dann wird nicht weiter gesucht.
_FELD_NAME_RE = re.compile(rb"X:Datum|Erstellt:am")
_FELD_FENSTER = 200
_VORLAGE = "TT.MM.JJ"
_EINTRAG_RE = re.compile(
    rb"(?<![A-Za-z0-9.\x80-\xff])([A-Za-z0-9\x80-\xff]{1,2}\.[A-Za-z0-9\x80-\xff]{1,2}\.[A-Za-z0-9\x80-\xff]{2,4})"
    rb"(?![A-Za-z0-9\x80-\xff])"
)
_NUR_DATUM_RE = re.compile(rb"\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2})")
# Suche im ganzen Dokument: irgendein Datum TT.MM.JJ.
_KURZ_RE = re.compile(rb"(?<![\d.])(\d{1,2}\.\d{1,2}\.\d{2})(?!\d)")
_DATUM_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})$")


@dataclass
class DatumsInfo:
    text: Optional[str] = None        # gefundenes Datum wie in der Datei, z. B. "06.10.16"
    datum: Optional[dt.date] = None
    hinweis: str = ""                 # z. B. "Mehrere Daten: ..."
    fehler: str = ""                  # Grund, falls kein Datum gefunden wurde


@dataclass
class Ergebnis:
    datei: str
    mein_datum: str
    pool_datum: str
    status: str
    hinweis: str
    pfad: str
    pool_pfad: str = ""
    quelle: str = ""      # nur bei kombinierten Listen: aus welcher Liste der Eintrag stammt


# Fortschritt: (aktuell, gesamt, text). gesamt == 0 heißt: Anzahl noch unbekannt.
Fortschritt = Callable[[int, int, str], None]
Abbruch = Callable[[], bool]


class Abgebrochen(Exception):
    """Der Vergleich wurde vom Benutzer abgebrochen."""


def parse_datum(text: str) -> Optional[dt.date]:
    """'06.10.16' oder '06.10.2016' -> date. Jahre 80–99 -> 19xx, 00–79 -> 20xx."""
    m = _DATUM_RE.match(text)
    if not m:
        return None
    tag, monat, jahr = (int(g) for g in m.groups())
    if jahr < 100:
        jahr += 1900 if jahr >= 80 else 2000
    try:
        return dt.date(jahr, monat, tag)
    except ValueError:
        return None


def _ist_vorlage(eintrag: bytes) -> bool:
    return bytes(b & 0x7F for b in eintrag).decode("ascii", "replace").upper() == _VORLAGE


# Formatwechsel mitten im Text (z. B. Schriftwechsel): \x02 \x00 <Format-Nr.>. Steht so etwas
# zwischen den Ziffern, ist "08.01.25" als "0", "8", ".", "0", "1.2", "5" gespeichert.
_FORMATWECHSEL_RE = re.compile(rb"\x02\x00.", re.DOTALL)


def _ohne_formatwechsel(abschnitt: bytes) -> bytes:
    return _FORMATWECHSEL_RE.sub(b"", abschnitt)


def _naechster_eintrag(daten: bytes, start: int, ende: int) -> Optional[bytes]:
    """Datumsähnlicher Eintrag zur Komponente zwischen start und ende.

    Reihenfolge: 1. der erste Eintrag dahinter (so speichert Interleaf den Inhalt der Komponente),
    2. sonst der nächste Eintrag davor (Komponente am Satzende), 3. sonst die Vorlage "TT.MM.JJ".
    Formatwechsel zwischen den Zeichen werden vorher entfernt (nur in diesem Bereich).
    """
    vorlage: Optional[bytes] = None
    dahinter = _ohne_formatwechsel(daten[ende:ende + _FELD_FENSTER])
    for m in _EINTRAG_RE.finditer(dahinter):
        if _ist_vorlage(m.group(1)):
            vorlage = vorlage or m.group(1)
            continue
        return m.group(1)
    davor = _ohne_formatwechsel(daten[max(0, start - _FELD_FENSTER):start])
    for eintrag in reversed([m.group(1) for m in _EINTRAG_RE.finditer(davor)]):   # nächstgelegener zuerst
        if _ist_vorlage(eintrag):
            vorlage = vorlage or eintrag
            continue
        return eintrag
    return vorlage


def finde_datum(daten: bytes) -> DatumsInfo:
    """Sucht das eingetragene Datum im Inhalt einer Interleaf-Datei."""
    daten = daten.translate(_ENTMARKIEREN)
    treffer: list[bytes] = []
    platzhalter: list[str] = []
    felder = 0
    for feld in _FELD_NAME_RE.finditer(daten):
        felder += 1
        eintrag = _naechster_eintrag(daten, feld.start(), feld.end())
        if eintrag is None:
            continue
        if _NUR_DATUM_RE.fullmatch(eintrag):
            treffer.append(eintrag)
        else:
            # Markierte Buchstaben (+128) für die Anzeige zurückwandeln, z. B. "TT.MM.J\xca" -> "TT.MM.JJ"
            platzhalter.append(bytes(b & 0x7F for b in eintrag).decode("ascii", "replace"))

    # "TT.MM.JJ" steht als Vorlage in jeder Datei; nur ein anderer Platzhalter (z. B. xx.xx.xx)
    # heißt "im Kopf-/Fußbereich ist ausdrücklich kein Datum eingetragen".
    eigene_platzhalter = [p for p in dict.fromkeys(platzhalter) if p.upper() != _VORLAGE]
    aus_text = False
    if not treffer and not eigene_platzhalter:
        treffer = [m.group(1) for m in _KURZ_RE.finditer(daten)]
        aus_text = bool(treffer) and felder > 0

    # Ein ausdrücklicher Platzhalter (z. B. xx.xx.xx) hat Vorrang: Das Dokument ist noch ohne
    # gültigen Stand, auch wenn an einer anderen Stelle (z. B. einer zweiten Seitenvorlage)
    # noch ein altes Datum steht. Das alte Datum wird im Hinweis genannt.
    if eigene_platzhalter:
        alte = sorted({t.decode("ascii") for t in treffer}, key=lambda t: parse_datum(t) or dt.date.min)
        fehler = ("kein Datum eingetragen, im Kopf-/Fußbereich steht "
                  + ", ".join(f"„{p}“" for p in eigene_platzhalter))
        if alte:
            fehler += "; an anderer Stelle steht noch " + ", ".join(alte)
        return DatumsInfo(fehler=fehler)

    gefunden: dict[dt.date, str] = {}
    for roh in treffer:
        text = roh.decode("ascii")
        datum = parse_datum(text)
        if datum:
            gefunden.setdefault(datum, text)

    if gefunden:
        daten_sortiert = sorted(gefunden)
        neuestes = daten_sortiert[-1]
        hinweis = ""
        if len(daten_sortiert) > 1:
            hinweis = "Mehrere Daten: " + ", ".join(gefunden[d] for d in daten_sortiert)
        if aus_text:
            hinweis = "Datum nicht an der Datums-Komponente, im Dokument gefunden" + (
                f" ({hinweis})" if hinweis else "")
        return DatumsInfo(gefunden[neuestes], neuestes, hinweis)

    if platzhalter:
        anzeigen = eigene_platzhalter or list(dict.fromkeys(platzhalter))
        return DatumsInfo(fehler="kein Datum eingetragen, im Kopf-/Fußbereich steht "
                                 + ", ".join(f"„{p}“" for p in anzeigen))
    grund = "Datumsfeld vorhanden, aber leer" if felder else "kein Datumsfeld"
    return DatumsInfo(fehler=f"gelesen ({len(daten) // 1024} KB), {grund}")


def _lange_pfade(pfad: str) -> list[str]:
    """Pfad plus Windows-Variante für Pfade über 260 Zeichen."""
    if os.name != "nt" or pfad.startswith("\\\\?\\"):
        return [pfad]
    voll = os.path.abspath(pfad)
    if voll.startswith("\\\\"):
        return [pfad, "\\\\?\\UNC\\" + voll[2:]]
    return [pfad, "\\\\?\\" + voll]


def lese_datei(pfad: str) -> bytes:
    """Liest eine Datei, auch wenn sie in einem anderen Programm geöffnet ist."""
    letzter_fehler: Optional[OSError] = None
    for variante in _lange_pfade(pfad):
        try:
            with open(variante, "rb") as f:
                return f.read()
        except OSError as e:
            letzter_fehler = e
    assert letzter_fehler is not None
    raise letzter_fehler


def datum_aus_datei(pfad: str) -> DatumsInfo:
    try:
        daten = lese_datei(pfad)
    except OSError as e:
        return DatumsInfo(fehler=f"nicht lesbar: {e.strerror or e}")
    if not daten:
        return DatumsInfo(fehler="Datei ist leer")
    return finde_datum(daten)


def endungen_aus_text(text: str) -> list[str]:
    """'*.ildoc; *.doc' -> ['*.ildoc', '*.doc']; leer -> ['*']"""
    teile = [t for t in re.split(r"[;,\s]+", text) if t]
    return teile or ["*"]


def _passt(name: str, muster: Iterable[str]) -> bool:
    name = name.lower()
    return any(fnmatch.fnmatchcase(name, m.lower()) for m in muster)


def dateien_finden(ordner: str, rekursiv: bool, muster: list[str],
                   fortschritt: Optional[Fortschritt] = None,
                   abbruch: Optional[Abbruch] = None,
                   beschreibung: str = "") -> list[str]:
    ergebnis: list[str] = []

    def pruefe_abbruch() -> None:
        if abbruch and abbruch():
            raise Abgebrochen()

    if rekursiv:
        for wurzel, _ordner, dateien in os.walk(ordner):
            pruefe_abbruch()
            for name in dateien:
                if _passt(name, muster):
                    ergebnis.append(os.path.join(wurzel, name))
            if fortschritt:
                fortschritt(0, 0, f"{beschreibung} ({len(ergebnis)} gefunden)")
    else:
        with os.scandir(ordner) as it:
            for eintrag in it:
                if eintrag.is_file() and _passt(eintrag.name, muster):
                    ergebnis.append(eintrag.path)
    return ergebnis


def pool_index_erstellen(pool_ordner: list[str], rekursiv: bool, muster: list[str],
                         fortschritt: Optional[Fortschritt] = None,
                         abbruch: Optional[Abbruch] = None) -> dict[str, list[str]]:
    """Dateiname (klein) -> alle Fundstellen in den Pool-Ordnern, in der Reihenfolge der Ordner."""
    index: dict[str, list[str]] = {}
    gesehen: set[str] = set()   # gleiche Datei nicht doppelt, falls sich Ordner überschneiden
    for nr, ordner in enumerate(pool_ordner, start=1):
        text = f"Suche Dateien im Pool ({nr} von {len(pool_ordner)}): {ordner}"
        if fortschritt:
            fortschritt(0, 0, text)
        for pfad in dateien_finden(ordner, rekursiv, muster, fortschritt, abbruch, text):
            schluessel = pfad_schluessel(pfad)
            if schluessel in gesehen:
                continue
            gesehen.add(schluessel)
            index.setdefault(os.path.basename(pfad).lower(), []).append(pfad)
    return index


AUFTRAG_ENDUNG = ".ildrw"


def _auftrag_aus_name(name: str) -> Optional[str]:
    stamm, endung = os.path.splitext(name.rstrip("\\/"))
    return stamm if endung.lower() == AUFTRAG_ENDUNG and stamm else None


def auftrag_finden(ordner: str) -> Optional[str]:
    """Name des Auftrags = Name der .ildrw-Schublade ohne Endung, z. B. "13301(M409008061)".

    In Interleaf ist "13301(M409008061).ildrw" meist ein ORDNER (Schublade), es kann aber
    auch eine Datei sein. Gesucht wird in dieser Reihenfolge:
      1. "Mein Ordner" selbst oder einer seiner übergeordneten Ordner heißt *.ildrw
      2. darin ein Ordner oder eine Datei *.ildrw, oberste Ebene zuerst, dann alphabetisch
    Ohne Treffer: None.
    """
    # 1. Ordner selbst oder übergeordnet
    pfad = os.path.abspath(ordner)
    while True:
        auftrag = _auftrag_aus_name(os.path.basename(pfad))
        if auftrag:
            return auftrag
        eltern = os.path.dirname(pfad)
        if not eltern or eltern == pfad:
            break
        pfad = eltern

    # 2. darunter (Ordner oder Datei)
    beste: Optional[tuple[int, str, str]] = None   # (Tiefe, Name klein, Name)
    basis_tiefe = os.path.abspath(ordner).rstrip(os.sep).count(os.sep)
    try:
        for wurzel, unterordner, dateien in os.walk(ordner):
            tiefe = os.path.abspath(wurzel).rstrip(os.sep).count(os.sep) - basis_tiefe
            if beste and tiefe >= beste[0]:
                unterordner[:] = []      # tiefer liegt nichts Besseres mehr
                continue
            for name in unterordner + dateien:
                auftrag = _auftrag_aus_name(name)
                if auftrag:
                    kandidat = (tiefe, auftrag.lower(), auftrag)
                    if beste is None or kandidat < beste:
                        beste = kandidat
    except OSError:
        return None
    return beste[2] if beste else None


def dateiname_sicher(text: str) -> str:
    """Entfernt Zeichen, die Windows in Dateinamen nicht erlaubt."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text).strip(" .")


def dauer_text(sekunden: float) -> str:
    """Dauer lesbar: '0,8 s', '45 s', '3 Min 07 s', '1 Std 02 Min'."""
    if sekunden < 10:
        return f"{sekunden:.1f} s".replace(".", ",")
    gesamt = int(round(sekunden))
    std, rest = divmod(gesamt, 3600)
    minuten, sek = divmod(rest, 60)
    if std:
        return f"{std} Std {minuten:02d} Min"
    if minuten:
        return f"{minuten} Min {sek:02d} s"
    return f"{sek} s"


def pfad_schluessel(pfad: str) -> str:
    """Vergleichbare Form eines Pfads (Windows: ohne Groß-/Kleinschreibung)."""
    return os.path.normcase(os.path.abspath(pfad))


def vergleiche(mein_ordner: str, pool_ordner: Union[str, list[str]], muster: list[str],
               rekursiv: bool = True,
               fortschritt: Optional[Fortschritt] = None,
               abbruch: Optional[Abbruch] = None,
               ausschliessen: Optional[Iterable[str]] = None) -> list[Ergebnis]:
    """Vergleicht jede Datei in mein_ordner mit der gleichnamigen Datei in den Pool-Ordnern.

    Liegt eine Datei in mehreren Pool-Ordnern, zählt die aus dem ersten Ordner der Liste.
    Dateien in ausschliessen (Pfade aus mein_ordner) werden übersprungen.
    """
    melde = fortschritt or (lambda a, g, t: None)
    if isinstance(pool_ordner, str):
        pool_ordner = [pool_ordner]
    pool_index = pool_index_erstellen(pool_ordner, rekursiv, muster, melde, abbruch)

    melde(0, 0, "Suche Dateien in deinem Ordner ...")
    meine = dateien_finden(mein_ordner, rekursiv, muster, melde, abbruch, "Suche Dateien in deinem Ordner ...")
    if ausschliessen:
        ohne = {pfad_schluessel(p) for p in ausschliessen}
        meine = [p for p in meine if pfad_schluessel(p) not in ohne]
    gesamt = len(meine)

    ergebnisse: list[Ergebnis] = []
    for nr, pfad in enumerate(meine, start=1):
        if abbruch and abbruch():
            raise Abgebrochen()
        name = os.path.basename(pfad)
        melde(nr - 1, gesamt, f"Prüfe Datei {nr} von {gesamt}: {name}")
        ergebnisse.append(vergleiche_datei(pfad, pool_index.get(name.lower(), [])))

    melde(gesamt, gesamt, "Fertig.")
    return ergebnisse


def vergleiche_datei(mein_pfad: str, pool_pfade: Union[None, str, list[str]]) -> Ergebnis:
    if isinstance(pool_pfade, str):
        pool_pfade = [pool_pfade]
    pool_pfade = pool_pfade or []
    pool_pfad = pool_pfade[0] if pool_pfade else None
    name = os.path.basename(mein_pfad)
    meins = datum_aus_datei(mein_pfad)
    hinweise: list[str] = []
    pool: Optional[DatumsInfo] = None
    if len(pool_pfade) > 1:
        hinweise.append(f"{len(pool_pfade)}× im Pool, verwendet: {os.path.dirname(pool_pfad)}")

    if not pool_pfad:
        status = NICHT_IM_POOL
    else:
        pool = datum_aus_datei(pool_pfad)
        if not meins.datum or not pool.datum:
            status = KEIN_DATUM
            if not meins.datum:
                hinweise.append("Meine Datei: " + meins.fehler)
            if not pool.datum:
                hinweise.append("Pool-Datei: " + pool.fehler)
        elif meins.datum == pool.datum:
            status = GLEICH
        elif meins.datum < pool.datum:
            status = POOL_NEUER
        else:
            status = MEINE_NEUER

    if meins.hinweis:
        hinweise.append("Meine: " + meins.hinweis)
    if pool and pool.hinweis:
        hinweise.append("Pool: " + pool.hinweis)

    return Ergebnis(
        datei=name,
        mein_datum=meins.text or "-",
        pool_datum=(pool.text if pool and pool.text else "-"),
        status=status,
        hinweis=" | ".join(hinweise),
        pfad=mein_pfad,
        pool_pfad=pool_pfad or "",
    )
