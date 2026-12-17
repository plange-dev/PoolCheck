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
import unicodedata
from dataclasses import dataclass, field, replace
from typing import Callable, Iterable, Optional, Union

# --- Status-Texte -----------------------------------------------------------
GLEICH = "Gleich"
POOL_NEUER = "Pool ist neuer"
MEINE_NEUER = "Meine ist neuer"
NICHT_IM_POOL = "Nicht im Pool"
KEIN_DATUM = "Kein Datum gefunden"
NUR_ARCHIV = "Nur im Archiv"    # im Pool nur in "Archivierte Aufträge": wird nicht verglichen
NUR_ALT = "Nur in _ALT"          # im Pool nur in einem _ALT-Ordner: wird nicht verglichen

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
    # Fundstellen der Datei in _ALT-Ordnern im Pool (zählen nicht beim Vergleich)
    alt: list[str] = field(default_factory=list)
    # Fundstellen in "Archivierte Aufträge" (zählen nicht beim Vergleich)
    archiv: list[str] = field(default_factory=list)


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


# Aufbau einer Komponente direkt hinter ihrem Namen:
#   \x00 <n> \x00\x00\x00\x01 … \x02 <n> <Inhalt> \x04
# z. B. "X:Datum\x00\x03\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x02\x03\x0c4 - 1\x0015.06.12\x04"
_KOMPONENTE_RE = re.compile(rb"\x00([\s\S])\x00\x00\x00\x01[\s\S]{0,16}?\x02\1([^\x04]{0,300})\x04")


def _eintrag_der_komponente(daten: bytes, ende: int) -> tuple[bool, Optional[bytes]]:
    """(Struktur erkannt?, Eintrag) aus dem Inhalt der Komponente, die bei ende beginnt."""
    m = _KOMPONENTE_RE.match(daten, ende)
    if not m:
        return False, None
    vorlage: Optional[bytes] = None
    for t in _EINTRAG_RE.finditer(_ohne_formatwechsel(m.group(2))):
        if _ist_vorlage(t.group(1)):
            vorlage = vorlage or t.group(1)
            continue
        return True, t.group(1)
    return True, vorlage


def _naechster_eintrag(daten: bytes, start: int, ende: int) -> Optional[bytes]:
    """Datumsähnlicher Eintrag zur Komponente zwischen start und ende.

    Hat die Komponente die übliche Interleaf-Struktur, zählt nur ihr eigener Inhalt.
    Sonst wird in der Umgebung gesucht:

    Reihenfolge: 1. der erste Eintrag dahinter (so speichert Interleaf den Inhalt der Komponente),
    2. sonst der nächste Eintrag davor (Komponente am Satzende), 3. sonst die Vorlage "TT.MM.JJ".
    Formatwechsel zwischen den Zeichen werden vorher entfernt (nur in diesem Bereich).
    """
    erkannt, eintrag = _eintrag_der_komponente(daten, ende)
    if erkannt:
        return eintrag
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


def _anzeigetext(eintrag: bytes) -> str:
    # Markierte Buchstaben (+128) zurückwandeln, z. B. "TT.MM.J\xca" -> "TT.MM.JJ"
    return bytes(b & 0x7F for b in eintrag).decode("ascii", "replace")


def _sortiert(daten_texte: set[str]) -> list[str]:
    return sorted(daten_texte, key=lambda t: parse_datum(t) or dt.date.min)


def finde_datum(daten: bytes) -> DatumsInfo:
    """Sucht das eingetragene Datum im Inhalt einer Interleaf-Datei.

    Zwei Arten von Datumsstellen:
    - "Erstellt:am" im Dokument: der EIGENE Stand des Dokuments (dort wird das Datum eingetragen).
    - "X:Datum" in der Kopf-/Fußzeile: ZEIGT die Variable nur an. QuickSilver berechnet diesen Wert
      beim Öffnen im Buch neu (z. B. mit dem Wert eines anderen Kapitels) und speichert ihn mit.
    Deshalb hat der eigene Stand Vorrang; die Kopf-/Fußzeile dient nur als Ersatz.
    Namen in Lisp-Texten (z. B. :variable-tag "Erstellt:am") zählen nicht.
    """
    daten = daten.translate(_ENTMARKIEREN)
    eigene: list[bytes] = []          # Daten aus "Erstellt:am"
    eigene_platz: list[str] = []
    anzeige: list[bytes] = []         # Daten aus "X:Datum"
    anzeige_platz: list[str] = []
    felder = 0
    for feld in _FELD_NAME_RE.finditer(daten):
        if feld.start() > 0 and daten[feld.start() - 1:feld.start()] == b'"':
            continue                  # nur der Name in einem Lisp-Text, keine Komponente
        felder += 1
        eintrag = _naechster_eintrag(daten, feld.start(), feld.end())
        if eintrag is None:
            continue
        ist_eigen = feld.group() == b"Erstellt:am"
        if _NUR_DATUM_RE.fullmatch(eintrag):
            (eigene if ist_eigen else anzeige).append(eintrag)
        elif not _ist_vorlage(eintrag):
            (eigene_platz if ist_eigen else anzeige_platz).append(_anzeigetext(eintrag))

    alle_daten = {t.decode("ascii") for t in eigene + anzeige}

    # Reihenfolge: 1. eigener Stand ("Erstellt:am"), 2. Kopf-/Fußzeile ("X:Datum"), 3. ganzes Dokument
    if eigene or eigene_platz:
        treffer, platzhalter, quelle = eigene, eigene_platz, "eigen"
    elif anzeige or anzeige_platz:
        treffer, platzhalter, quelle = anzeige, anzeige_platz, "anzeige"
    else:
        treffer, platzhalter, quelle = [m.group(1) for m in _KURZ_RE.finditer(daten)], [], "text"

    # Ein ausdrücklicher Platzhalter (z. B. xx.xx.xx) bedeutet: noch kein gültiger Stand,
    # auch wenn an einer anderen Stelle noch ein altes Datum steht (steht dann im Hinweis).
    if platzhalter:
        fehler = ("kein Datum eingetragen, im Dokument steht "
                  + ", ".join(f"„{p}“" for p in dict.fromkeys(platzhalter)))
        if alle_daten:
            fehler += "; an anderer Stelle steht noch " + ", ".join(_sortiert(alle_daten))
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
        hinweise = []
        if len(daten_sortiert) > 1:
            hinweise.append("Mehrere Daten: " + ", ".join(gefunden[d] for d in daten_sortiert))
        if quelle == "eigen":
            abweichend = _sortiert({t.decode("ascii") for t in anzeige} - {gefunden[neuestes]})
            if abweichend:
                hinweise.append("Kopf-/Fußzeile zeigt " + ", ".join(abweichend)
                                + " (von QuickSilver übernommen, zählt nicht)")
        elif quelle == "text" and felder:
            hinweise.insert(0, "Datum nicht an der Datums-Komponente, im Dokument gefunden")
        return DatumsInfo(gefunden[neuestes], neuestes, "; ".join(hinweise))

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


# Ordner, in denen nie gesucht wird (archivierte Aufträge). Vergleich ohne Groß-/Kleinschreibung,
# "ä" und "ae" gelten gleich.
GESPERRTE_ORDNER = {"archivierte auftraege"}


def _ordnername_normal(name: str) -> str:
    name = unicodedata.normalize("NFC", name).lower()
    return name.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss").strip()


def ist_gesperrter_ordner(name: str) -> bool:
    return _ordnername_normal(name) in GESPERRTE_ORDNER


def im_gesperrten_ordner(pfad: str) -> bool:
    """True, wenn irgendein Ordner im Pfad "Archivierte Aufträge"/"Archivierte Auftraege" heißt."""
    return any(ist_gesperrter_ordner(teil) for teil in re.split(r"[\\/]+", pfad))


def dateien_finden(ordner: str, rekursiv: bool, muster: list[str],
                   fortschritt: Optional[Fortschritt] = None,
                   abbruch: Optional[Abbruch] = None,
                   beschreibung: str = "", archiv_ueberspringen: bool = True) -> list[str]:
    ergebnis: list[str] = []

    def pruefe_abbruch() -> None:
        if abbruch and abbruch():
            raise Abgebrochen()

    if rekursiv:
        for wurzel, unterordner, dateien in os.walk(ordner):
            pruefe_abbruch()
            # archivierte Aufträge gar nicht erst betreten
            if archiv_ueberspringen:
                unterordner[:] = [u for u in unterordner if not ist_gesperrter_ordner(u)]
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
                         abbruch: Optional[Abbruch] = None,
                         alt_menge: Optional[set[str]] = None,
                         archiv_menge: Optional[set[str]] = None) -> dict[str, list[str]]:
    """Dateiname (klein) -> alle Fundstellen in den Pool-Ordnern, in der Reihenfolge der Ordner.
    alt_menge: wird mit den Fundstellen in _ALT-Ordnern gefüllt (geprüft werden der Pool-Ordner
    selbst und alles darunter, nicht die Ordner darüber).
    archiv_menge: wird mit den Fundstellen in "Archivierte Aufträge" gefüllt. Ohne archiv_menge
    werden archivierte Aufträge gar nicht durchsucht."""
    index: dict[str, list[str]] = {}
    gesehen: set[str] = set()   # gleiche Datei nicht doppelt, falls sich Ordner überschneiden
    for nr, ordner in enumerate(pool_ordner, start=1):
        if archiv_menge is None and im_gesperrten_ordner(ordner):
            continue          # Pool-Ordner liegt selbst in "Archivierte Aufträge"
        text = f"Suche Dateien im Pool ({nr} von {len(pool_ordner)}): {ordner}"
        if fortschritt:
            fortschritt(0, 0, text)
        for pfad in dateien_finden(ordner, rekursiv, muster, fortschritt, abbruch, text,
                                   archiv_ueberspringen=archiv_menge is None):
            schluessel = pfad_schluessel(pfad)
            if schluessel in gesehen:
                continue
            gesehen.add(schluessel)
            index.setdefault(os.path.basename(pfad).lower(), []).append(pfad)
            # Der Pool-Ordner selbst zählt mit (z. B. "…\\408_ALT.ilcab" als Pool-Ordner), höher liegende nicht
            unter = os.path.join(os.path.basename(os.path.normpath(ordner)), os.path.relpath(pfad, ordner))
            if archiv_menge is not None and im_gesperrten_ordner(pfad):
                archiv_menge.add(pfad)       # Archiv hat Vorrang vor _ALT
            elif alt_menge is not None and ist_alt_pfad(unter):
                alt_menge.add(pfad)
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
    alt_menge: set[str] = set()
    archiv_menge: set[str] = set()
    pool_index = pool_index_erstellen(pool_ordner, rekursiv, muster, melde, abbruch, alt_menge, archiv_menge)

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
        ergebnisse.append(vergleiche_datei(pfad, pool_index.get(name.lower(), []), alt_menge, archiv_menge))

    melde(gesamt, gesamt, "Fertig.")
    return ergebnisse


# _ALT-Ordner: Name (ohne Interleaf-Endung wie .ilcab/.ilfdr/.ildrw) ist "alt" oder enthält "_ALT" als
# eigenes Namensteil, z. B. "alt.ildrw", "408_ALT.ilcab", "_ALT.ilfdr", "_Alt_2019".
# Nicht: "ALTERNATIV", "Altbestand", "Kap_ALTE".
_ALT_RE = re.compile(r"(?:^|_)alt(?:$|_)", re.IGNORECASE)


def ist_alt_pfad(pfad: str) -> bool:
    """True, wenn die Datei in einem _ALT-Ordner liegt."""
    for teil in re.split(r"[\\/]+", pfad)[:-1]:      # nur Ordner, nicht der Dateiname
        stamm = re.sub(r"\.il[a-z]{2,4}$", "", teil, flags=re.IGNORECASE)
        if _ALT_RE.search(stamm):
            return True
    return False


def _sonder_zeilen(ergebnisse: Iterable["Ergebnis"], feld: str, nur_text: str) -> list["Ergebnis"]:
    """Eine Zeile je Datei mit Fundstellen in ergebnis.<feld>; pool_pfad = erste Fundstelle.
    Status/Pool-Datum bleiben der Vergleich mit dem aktuellen Pool."""
    zeilen = []
    for e in ergebnisse:
        fundstellen = getattr(e, feld)
        if not fundstellen:
            continue
        ordner = os.path.dirname(fundstellen[0])
        if len(fundstellen) > 1:
            ordner += f" (+{len(fundstellen) - 1} weitere)"
        zusatz = "auch im aktuellen Pool" if e.pool_pfad else nur_text
        zeilen.append(replace(e, pool_pfad=fundstellen[0], hinweis=f"{ordner} – {zusatz}"))
    return zeilen


def alt_zeilen(ergebnisse: Iterable["Ergebnis"]) -> list["Ergebnis"]:
    """Dateien, die im Pool (auch) in einem _ALT-Ordner liegen."""
    return _sonder_zeilen(ergebnisse, "alt", "nur in _ALT")


def archiv_zeilen(ergebnisse: Iterable["Ergebnis"]) -> list["Ergebnis"]:
    """Dateien, die im Pool (auch) in "Archivierte Aufträge" liegen."""
    return _sonder_zeilen(ergebnisse, "archiv", "nur im Archiv")


# Status von Dateien, die nur in den gesonderten Reitern/Blättern erscheinen
NICHT_VERGLICHEN = {NUR_ALT, NUR_ARCHIV}


def vergleiche_datei(mein_pfad: str, pool_pfade: Union[None, str, list[str]],
                     alt_menge: Optional[set[str]] = None,
                     archiv_menge: Optional[set[str]] = None) -> Ergebnis:
    """Vergleicht die eigene Datei mit dem Pool. Kopien in _ALT-Ordnern zählen nicht
    (_ALT wird nicht mehr gepflegt); sie werden nur in Ergebnis.alt vermerkt."""
    if isinstance(pool_pfade, str):
        pool_pfade = [pool_pfade]
    alle = pool_pfade or []
    ist_archiv = (lambda p: p in archiv_menge) if archiv_menge is not None else im_gesperrten_ordner
    ist_alt = (lambda p: p in alt_menge) if alt_menge is not None else ist_alt_pfad
    archiv = [p for p in alle if ist_archiv(p)]
    alt = [p for p in alle if p not in archiv and ist_alt(p)]
    pool_pfade = [p for p in alle if p not in archiv and p not in alt]
    pool_pfad = pool_pfade[0] if pool_pfade else None
    name = os.path.basename(mein_pfad)
    meins = datum_aus_datei(mein_pfad)
    hinweise: list[str] = []
    pool: Optional[DatumsInfo] = None
    if len(pool_pfade) > 1:
        hinweise.append(f"{len(pool_pfade)}× im Pool, verwendet: {os.path.dirname(pool_pfad)}")

    if not pool_pfad:
        status = NUR_ALT if alt else NUR_ARCHIV if archiv else NICHT_IM_POOL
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
    if alt and pool_pfad:
        hinweise.append(f"zusätzlich {len(alt)}× in _ALT (zählt nicht)")
    if archiv and pool_pfad:
        hinweise.append(f"zusätzlich {len(archiv)}× im Archiv (zählt nicht)")

    return Ergebnis(
        datei=name,
        mein_datum=meins.text or "-",
        pool_datum=(pool.text if pool and pool.text else "-"),
        status=status,
        hinweis=" | ".join(hinweise),
        pfad=mein_pfad,
        pool_pfad=pool_pfad or "",
        alt=alt,
        archiv=archiv,
    )
