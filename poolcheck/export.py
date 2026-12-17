"""Speichert das Vergleichsergebnis als Tabelle: Excel (.xlsx), CSV (.csv)
oder OpenDocument (.ods, z. B. für LibreOffice). Das Format ergibt sich aus der Dateiendung."""
from __future__ import annotations

import csv
import datetime as dt
import os
import re
import zipfile
from collections import Counter
from typing import Iterable, Optional, Union
from xml.sax.saxutils import escape

from . import APP_NAME, __version__, core

# Auswahl im Speichern-Dialog: (Beschreibung, Endung). Die erste ist die Vorgabe.
FORMATE = [
    ("Excel-Datei", ".xlsx"),
    ("CSV-Datei (Excel, Semikolon)", ".csv"),
    ("OpenDocument-Tabelle (LibreOffice)", ".ods"),
]
ENDUNGEN = [e for _, e in FORMATE]

# Gleiche Farben wie in der Tabelle im Programm
FARBEN = {
    core.GLEICH: "D4EDDA",
    core.POOL_NEUER: "F8D7DA",
    core.MEINE_NEUER: "FFF3CD",
    core.NICHT_IM_POOL: "E9ECEF",
    core.KEIN_DATUM: "E9ECEF",
}
KOPF_FARBE = "1E5AA0"
SPALTEN = [  # Überschrift, Breite in Zeichen
    ("Datei", 40), ("Mein Datum", 13), ("Pool-Datum", 13), ("Status", 18),
    ("Hinweis", 60), ("Pfad", 70), ("Pool-Pfad", 70),
]

QUELLE_SPALTE = ("Quelle", 30)   # nur bei kombinierten Listen

Wert = Union[str, int, dt.date, dt.datetime]


class UnbekanntesFormat(ValueError):
    pass


# ---------------------------------------------------------------- Inhalt
def _datum_oder_text(text: str) -> Wert:
    """'06.10.16' wird als echtes Datum gespeichert (sortier- und filterbar)."""
    return core.parse_datum(text) or text


def ist_kombiniert(ergebnisse: list[core.Ergebnis]) -> bool:
    return any(e.quelle for e in ergebnisse)


def _spalten(kombiniert: bool, blatt: str = "") -> list[tuple[str, int]]:
    spalten = SPALTEN + [QUELLE_SPALTE] if kombiniert else list(SPALTEN)
    # Blätter "_ALT"/"Archiv": Pfad der Fundstelle, Hinweis = Ordner
    praefix = "_ALT" if blatt.startswith("_ALT") else "Archiv" if blatt.startswith("Archiv") else ""
    if praefix:
        spalten = [(f"{praefix}-Pfad" if t == "Pool-Pfad" else f"{praefix}-Ordner" if t == "Hinweis" else t, b)
                   for t, b in spalten]
    return spalten


def _vergleich_zeilen(ergebnisse: list[core.Ergebnis], kombiniert: bool = False
                      ) -> list[tuple[list[Wert], str]]:
    """Tabellenzeilen mit dem Status (für die Farbe)."""
    zeilen = []
    for e in ergebnisse:
        werte: list[Wert] = [e.datei, _datum_oder_text(e.mein_datum), _datum_oder_text(e.pool_datum),
                             e.status, e.hinweis, e.pfad, e.pool_pfad]
        if kombiniert:
            werte.append(e.quelle)
        zeilen.append((werte, e.status))
    return zeilen


# Reihenfolge der Status-Blätter: Abweichungen zuerst, "Gleich" zuletzt
STATUS_REIHENFOLGE = [core.POOL_NEUER, core.MEINE_NEUER, core.NICHT_IM_POOL, core.KEIN_DATUM, core.GLEICH]


def _blaetter(ergebnisse: list[core.Ergebnis]) -> list[tuple[str, list[core.Ergebnis]]]:
    """Normale Liste: "Vergleich" (alle). Kombinierte Liste: "Unterschiede" und "Alle".
    Danach je Status ein eigenes Blatt mit Anzahl im Namen, z. B. "Pool ist neuer (12)",
    damit man nicht filtern muss. Blätter ohne Einträge entfallen."""
    # Dateien, die im Pool nur in _ALT bzw. im Archiv liegen, erscheinen nur in den Blättern
    # "_ALT" bzw. "Archiv"
    alle = ergebnisse
    ergebnisse = [e for e in alle if e.status not in core.NICHT_VERGLICHEN]
    if ist_kombiniert(alle):
        blaetter = [("Unterschiede", [e for e in ergebnisse if e.status != core.GLEICH]), ("Alle", ergebnisse)]
    else:
        blaetter = [("Vergleich", ergebnisse)]
    bekannte = set(STATUS_REIHENFOLGE)
    sonstige = sorted({e.status for e in ergebnisse} - bekannte)
    for status in STATUS_REIHENFOLGE[:-1] + sonstige + STATUS_REIHENFOLGE[-1:]:
        inhalt = [e for e in ergebnisse if e.status == status]
        if inhalt:
            blaetter.append((_blattname(f"{status} ({len(inhalt)})"), inhalt))
    # Dateien, die im Pool (auch) in einem _ALT-Ordner liegen: eine Zeile je Datei
    alt = core.alt_zeilen(alle)
    if alt:
        blaetter.append((_blattname(f"_ALT ({len(alt)})"), alt))
    archiv = core.archiv_zeilen(alle)
    if archiv:
        blaetter.append((_blattname(f"Archiv ({len(archiv)})"), archiv))
    return blaetter


def _blattname(name: str) -> str:
    """Excel erlaubt höchstens 31 Zeichen und keine der Zeichen []:*?/\\ im Blattnamen."""
    for zeichen in '[]:*?/\\':
        name = name.replace(zeichen, "-")
    return name[:31]


def _uebersicht_zeilen(ergebnisse: list[core.Ergebnis], mein: str, pool: Union[str, list[str]],
                       ausgeschlossen: int = 0, quellen: Optional[list[str]] = None,
                       dauer: Optional[float] = None, auftrag: Optional[str] = None
                       ) -> list[tuple[str, Wert]]:
    if quellen:
        herkunft: list[tuple[str, Wert]] = [
            ("Kombinierte Listen" if i == 0 else "", q) for i, q in enumerate(quellen)
        ]
    else:
        pool_liste = [pool] if isinstance(pool, str) else list(pool)
        herkunft = [("Mein Ordner", mein)] + [
            ("Pool-Ordner" if i == 0 else "", ordner) for i, ordner in enumerate(pool_liste or [""])
        ]
    zaehler = Counter(e.status for e in ergebnisse)
    nur_alt = zaehler.get(core.NUR_ALT, 0)
    nur_archiv = zaehler.get(core.NUR_ARCHIV, 0)
    verglichen = len(ergebnisse) - nur_alt - nur_archiv
    im_archiv = sum(1 for e in ergebnisse if e.archiv)
    abweichungen = verglichen - zaehler.get(core.GLEICH, 0)
    in_alt = sum(1 for e in ergebnisse if e.alt)
    return [
        ("Erstellt am", dt.datetime.now().replace(microsecond=0)),
        ("Programm", f"{APP_NAME} {__version__}"),
    ] + ([("Auftrag", auftrag)] if auftrag else []) + herkunft + (
        [("Dauer der Suche", core.dauer_text(dauer))] if dauer is not None else []
    ) + [
        ("Dateien gesamt", verglichen),
        ("Abweichungen", abweichungen),
    ] + (
        [("In _ALT gefunden", f"{in_alt} Datei(en), davon {nur_alt} nur in _ALT (nicht verglichen)")]
        if in_alt else []
    ) + (
        [("Im Archiv gefunden",
          f"{im_archiv} Datei(en), davon {nur_archiv} nur im Archiv (nicht verglichen)")]
        if im_archiv else []
    ) + [(status, zaehler.get(status, 0)) for status in FARBEN] + (
        [("Ausgeschlossen", f"{ausgeschlossen} Datei(en), nicht geprüft")] if ausgeschlossen else [])


def exportiere(ergebnisse: Iterable[core.Ergebnis], pfad: str, mein_ordner: str = "",
               pool_ordner: Union[str, list[str]] = "", ausgeschlossen: int = 0,
               quellen: Optional[list[str]] = None, dauer: Optional[float] = None,
               auftrag: Optional[str] = None) -> None:
    """Speichert im Format passend zur Endung von pfad.

    quellen: Namen der Listen, wenn das Ergebnis aus mehreren Listen kombiniert wurde.
    dauer: Dauer der Suche in Sekunden (steht dann im Blatt "Übersicht").
    auftrag: Name des Auftrags (.ildrw-Datei), steht dann im Blatt "Übersicht".
    """
    endung = os.path.splitext(pfad)[1].lower()
    ergebnisse = list(ergebnisse)
    uebersicht = _uebersicht_zeilen(ergebnisse, mein_ordner, pool_ordner, ausgeschlossen, quellen, dauer,
                                    auftrag)
    if endung == ".xlsx":
        _xlsx(ergebnisse, pfad, uebersicht)
    elif endung == ".csv":
        _csv(ergebnisse, pfad)
    elif endung == ".ods":
        _ods(ergebnisse, pfad, uebersicht)
    else:
        raise UnbekanntesFormat(f"Unbekanntes Format: {endung or '(keine Endung)'}")


# ------------------------------------------------------------------- CSV
def _csv(ergebnisse: list[core.Ergebnis], pfad: str) -> None:
    """Eine Tabelle, Semikolon getrennt, UTF-8 mit BOM: Excel öffnet sie mit Umlauten richtig."""
    kombiniert = ist_kombiniert(ergebnisse)
    with open(pfad, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([titel for titel, _ in _spalten(kombiniert)])
        for werte, _status in _vergleich_zeilen(ergebnisse, kombiniert):
            w.writerow([v.strftime("%d.%m.%Y") if isinstance(v, dt.date) else v for v in werte])


# ------------------------------------------------------------------ XLSX
def _xlsx(ergebnisse: list[core.Ergebnis], pfad: str, uebersicht: list[tuple[str, Wert]]) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    kombiniert = ist_kombiniert(ergebnisse)
    spalten = _spalten(kombiniert)
    wb = Workbook()
    wb.remove(wb.active)
    for blatt, inhalt in _blaetter(ergebnisse):
        ws = wb.create_sheet(blatt)
        ws.append([titel for titel, _ in _spalten(kombiniert, blatt)])
        for zelle in ws[1]:
            zelle.font = Font(bold=True, color="FFFFFF")
            zelle.fill = PatternFill("solid", fgColor=KOPF_FARBE)

        for werte, status in _vergleich_zeilen(inhalt, kombiniert):
            ws.append(werte)
            fuellung = PatternFill("solid", fgColor=FARBEN.get(status, "FFFFFF"))
            for zelle in ws[ws.max_row]:
                zelle.fill = fuellung
                if isinstance(zelle.value, dt.date):
                    zelle.number_format = "DD.MM.YYYY"
                    zelle.alignment = Alignment(horizontal="left")

        for i, (_, breite) in enumerate(spalten, start=1):
            ws.column_dimensions[get_column_letter(i)].width = breite
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(spalten))}{ws.max_row}"

    info = wb.create_sheet("Übersicht")
    for name, wert in uebersicht:
        info.append([name, wert])
        a, b = info.cell(info.max_row, 1), info.cell(info.max_row, 2)
        a.font = Font(bold=True)
        b.alignment = Alignment(horizontal="left")
        if isinstance(wert, dt.datetime):
            b.number_format = "DD.MM.YYYY HH:MM"
        if name in FARBEN:
            a.fill = PatternFill("solid", fgColor=FARBEN[name])
    info.column_dimensions["A"].width = 18
    info.column_dimensions["B"].width = 80
    wb.save(pfad)


# ------------------------------------------------------------------- ODS
_UNGUELTIG_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
       'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
       'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
       'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
       'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
       'xmlns:number="urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0" office:version="1.2"')


def _ods_zelle(wert: Wert, stil: str = "", datum_stil: str = "") -> str:
    attr = f' table:style-name="{stil}"' if stil else ""
    if isinstance(wert, dt.datetime):
        anzeige = wert.strftime("%d.%m.%Y %H:%M")
        return (f'<table:table-cell office:value-type="date" office:date-value="{wert.isoformat()}"'
                f' table:style-name="zeit"><text:p>{anzeige}</text:p></table:table-cell>')
    if isinstance(wert, dt.date):
        return (f'<table:table-cell office:value-type="date" office:date-value="{wert.isoformat()}"'
                f' table:style-name="{datum_stil or "d"}"><text:p>{wert:%d.%m.%Y}</text:p></table:table-cell>')
    if isinstance(wert, int):
        return f'<table:table-cell office:value-type="float" office:value="{wert}"{attr}><text:p>{wert}</text:p></table:table-cell>'
    text = escape(_UNGUELTIG_XML.sub("", str(wert)))
    return f'<table:table-cell office:value-type="string"{attr}><text:p>{text}</text:p></table:table-cell>'


def _ods(ergebnisse: list[core.Ergebnis], pfad: str, uebersicht: list[tuple[str, Wert]]) -> None:
    kombiniert = ist_kombiniert(ergebnisse)
    spalten = _spalten(kombiniert)
    status_nr = {status: f"s{i}" for i, status in enumerate(FARBEN)}
    stile = [
        '<number:date-style style:name="Ndatum"><number:day number:style="long"/><number:text>.</number:text>'
        '<number:month number:style="long"/><number:text>.</number:text><number:year number:style="long"/>'
        '</number:date-style>',
        '<number:date-style style:name="Nzeit"><number:day number:style="long"/><number:text>.</number:text>'
        '<number:month number:style="long"/><number:text>.</number:text><number:year number:style="long"/>'
        '<number:text> </number:text><number:hours number:style="long"/><number:text>:</number:text>'
        '<number:minutes number:style="long"/></number:date-style>',
        f'<style:style style:name="kopf" style:family="table-cell"><style:table-cell-properties '
        f'fo:background-color="#{KOPF_FARBE}"/><style:text-properties fo:font-weight="bold" '
        f'fo:color="#FFFFFF"/></style:style>',
        '<style:style style:name="fett" style:family="table-cell"><style:text-properties '
        'fo:font-weight="bold"/></style:style>',
        '<style:style style:name="d" style:family="table-cell" style:data-style-name="Ndatum"/>',
        '<style:style style:name="zeit" style:family="table-cell" style:data-style-name="Nzeit"/>',
    ]
    for status, nr in status_nr.items():
        farbe = f'<style:table-cell-properties fo:background-color="#{FARBEN[status]}"/>'
        stile.append(f'<style:style style:name="{nr}" style:family="table-cell">{farbe}</style:style>')
        stile.append(f'<style:style style:name="{nr}d" style:family="table-cell" '
                     f'style:data-style-name="Ndatum">{farbe}</style:style>')
        stile.append(f'<style:style style:name="{nr}f" style:family="table-cell">{farbe}'
                     f'<style:text-properties fo:font-weight="bold"/></style:style>')
    for i, (_, breite) in enumerate(spalten):
        stile.append(f'<style:style style:name="co{i}" style:family="table-column"><style:table-column-properties '
                     f'style:column-width="{breite * 0.21:.2f}cm"/></style:style>')
    stile.append('<style:style style:name="coA" style:family="table-column"><style:table-column-properties '
                 'style:column-width="4cm"/></style:style>')
    stile.append('<style:style style:name="coB" style:family="table-column"><style:table-column-properties '
                 'style:column-width="16cm"/></style:style>')

    teile = [f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {_NS}>',
             "<office:automatic-styles>", *stile, "</office:automatic-styles>",
             "<office:body><office:spreadsheet>"]

    for blatt, inhalt in _blaetter(ergebnisse):
        teile.append(f'<table:table table:name="{escape(blatt, {chr(34): "&quot;"})}">')
        teile += [f'<table:table-column table:style-name="co{i}"/>' for i in range(len(spalten))]
        teile.append("<table:table-header-rows><table:table-row>"
                     + "".join(_ods_zelle(titel, "kopf")
                               for titel, _ in _spalten(kombiniert, blatt))
                     + "</table:table-row></table:table-header-rows>")
        for werte, status in _vergleich_zeilen(inhalt, kombiniert):
            nr = status_nr.get(status, "")
            teile.append("<table:table-row>"
                         + "".join(_ods_zelle(w, nr, nr + "d" if nr else "d") for w in werte)
                         + "</table:table-row>")
        teile.append("</table:table>")

    # Blatt "Übersicht"
    teile.append('<table:table table:name="Übersicht"><table:table-column table:style-name="coA"/>'
                 '<table:table-column table:style-name="coB"/>')
    for name, wert in uebersicht:
        stil = status_nr[name] + "f" if name in status_nr else "fett"
        teile.append("<table:table-row>" + _ods_zelle(name, stil) + _ods_zelle(wert)
                     + "</table:table-row>")
    teile.append("</table:table></office:spreadsheet></office:body></office:document-content>")

    manifest = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
                'manifest:version="1.2">'
                '<manifest:file-entry manifest:full-path="/" manifest:version="1.2" '
                'manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                '</manifest:manifest>')

    with zipfile.ZipFile(pfad, "w") as z:
        # "mimetype" muss als erste Datei und unkomprimiert gespeichert werden.
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.spreadsheet",
                   compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/manifest.xml", manifest, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("content.xml", "".join(teile), compress_type=zipfile.ZIP_DEFLATED)

