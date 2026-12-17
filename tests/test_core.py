"""Tests für die Datumssuche. Start: python -m pytest"""
import datetime as dt

from poolcheck import core, updater

# Nachbildung des Aufbaus echter Interleaf-Dateien (Binärformat)
VORLAGE = (b"\x88OPS\x00\x00\x00\x0f ... Erstellt:am\x00\x04\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x02\x04"
           b"TT.MM.J\xca\x04\x00 ... ")
KOPF = (b"X:Datum\x00\x12\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x02\x12\x0c1.1 - 1\x00%s\x04\x00"
        b"(lisp-set-implementation \"Interleaf Lisp\" \"2.0\")")
FUSS = (b"Erstellt:am\x00\x11\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00\x02\x11\x0c1.1 - 1\x00%s\x04\x00")


def datei(kopf: bytes, fuss: bytes | None = None) -> bytes:
    return VORLAGE + KOPF % kopf + b" ... " + FUSS % (fuss or kopf)


def test_normales_datum():
    info = core.finde_datum(datei(b"06.10.16"))
    assert info.text == "06.10.16"
    assert info.datum == dt.date(2016, 10, 6)
    assert info.hinweis == ""


def test_platzhalter_wird_ignoriert():
    info = core.finde_datum(VORLAGE)        # nur die Vorlage "TT.MM.JJ", kein eingetragenes Datum
    assert info.datum is None
    assert "Datumsfeld vorhanden, aber leer" in info.fehler


def test_platzhalter_xx_nimmt_kein_anderes_datum_aus_dem_text():
    # Kopf- und Fußbereich mit Platzhalter, irgendwo im Text ein altes Datum (z. B. Änderungsliste)
    inhalt = datei(b"xx.xx.xx") + b" Aenderung vom 12.03.19 "
    info = core.finde_datum(inhalt)
    assert info.datum is None
    assert "„xx.xx.xx“" in info.fehler and "TT.MM.JJ" not in info.fehler
    # markierter Buchstabe im Platzhalter (x + 128)
    assert "„xx.xx.xx“" in core.finde_datum(datei(b"xx.xx.x\xf8")).fehler


def test_datum_ohne_datumsfelder_wird_weiter_im_text_gesucht():
    assert core.finde_datum(b"irgendein Text 05.06.21 mehr Text").text == "05.06.21"


def test_im_pool_platzhalter_ergibt_kein_datum(tmp_path):
    mein, pool = tmp_path / "mein", tmp_path / "pool"
    mein.mkdir(); pool.mkdir()
    (mein / "a.ildoc").write_bytes(datei(b"06.10.16"))
    (pool / "a.ildoc").write_bytes(datei(b"xx.xx.xx") + b" alt 01.01.15 ")
    e = core.vergleiche(str(mein), [str(pool)], ["*.ildoc"])[0]
    assert e.status == core.KEIN_DATUM and e.pool_datum == "-"
    assert "Pool-Datei: kein Datum eingetragen" in e.hinweis


def test_markierte_ziffer_und_punkt():
    # "17.01.25" mit markierter "5" (0xB5) und markiertem Punkt (0xAE)
    info = core.finde_datum(datei(b"17.01\xae2\xb5"))
    assert info.text == "17.01.25"


def test_unterschiedliche_daten_nimmt_neuestes():
    info = core.finde_datum(datei(b"15.11.26", b"01.12.26"))
    assert info.text == "01.12.26"
    assert "15.11.26" in info.hinweis


def test_vierstelliges_jahr_und_alte_jahre():
    assert core.parse_datum("01.12.2026") == dt.date(2026, 12, 1)
    assert core.parse_datum("01.12.98") == dt.date(1998, 12, 1)
    assert core.parse_datum("31.02.24") is None


def test_kein_datumsfeld():
    info = core.finde_datum(b"irgendwas ohne Datum")
    assert "kein Datumsfeld" in info.fehler


def test_vergleich_ordner(tmp_path):
    mein, pool = tmp_path / "mein", tmp_path / "pool"
    (pool / "unter").mkdir(parents=True)
    mein.mkdir()
    (mein / "a.ildoc").write_bytes(datei(b"06.10.16"))
    (pool / "unter" / "A.ildoc").write_bytes(datei(b"06.10.16"))
    (mein / "b.ildoc").write_bytes(datei(b"01.01.20"))
    (pool / "b.ildoc").write_bytes(datei(b"01.01.21"))
    (mein / "c.ildoc").write_bytes(datei(b"01.01.20"))
    (mein / "ignorieren.txt").write_bytes(b"x")

    ergebnis = {e.datei: e.status for e in core.vergleiche(str(mein), str(pool), ["*.ildoc"])}
    assert ergebnis == {"a.ildoc": core.GLEICH, "b.ildoc": core.POOL_NEUER, "c.ildoc": core.NICHT_IM_POOL}


ERGEBNISSE = [
    core.Ergebnis("a.ildoc", "06.10.16", "06.10.16", core.GLEICH, "", "C:/a.ildoc", "P:/a.ildoc"),
    core.Ergebnis("b.ildoc", "01.01.20", "-", core.NICHT_IM_POOL, "Hinweis <&> Ä", "C:/b.ildoc"),
]


def test_export_xlsx(tmp_path):
    from openpyxl import load_workbook
    from poolcheck import export

    pfad = tmp_path / "x.xlsx"
    export.exportiere(ERGEBNISSE, str(pfad), "C:/mein", "P:/pool")
    wb = load_workbook(pfad)
    ws = wb["Vergleich"]
    assert ws["A1"].value == "Datei"
    assert ws["B2"].value.date() == dt.date(2016, 10, 6)   # echtes Datum
    assert ws["C3"].value == "-"
    assert ws["D2"].fill.fgColor.rgb.endswith("D4EDDA")
    assert wb["Übersicht"]["B5"].value == 2


def test_export_csv(tmp_path):
    from poolcheck import export

    pfad = tmp_path / "x.csv"
    export.exportiere(ERGEBNISSE, str(pfad))
    zeilen = pfad.read_text(encoding="utf-8-sig").splitlines()
    assert zeilen[0].startswith("Datei;Mein Datum")
    assert zeilen[1].startswith("a.ildoc;06.10.2016;06.10.2016;Gleich")


def test_export_ods(tmp_path):
    import zipfile
    import xml.dom.minidom
    from poolcheck import export

    pfad = tmp_path / "x.ods"
    export.exportiere(ERGEBNISSE, str(pfad), "C:/mein", "P:/pool")
    with zipfile.ZipFile(pfad) as z:
        assert z.namelist()[0] == "mimetype"
        assert z.read("mimetype") == b"application/vnd.oasis.opendocument.spreadsheet"
        inhalt = z.read("content.xml").decode("utf-8")
    xml.dom.minidom.parseString(inhalt)          # gültiges XML
    assert 'office:date-value="2016-10-06"' in inhalt
    assert "Hinweis &lt;&amp;&gt; Ä" in inhalt


def test_export_unbekanntes_format(tmp_path):
    import pytest
    from poolcheck import export

    with pytest.raises(export.UnbekanntesFormat):
        export.exportiere(ERGEBNISSE, str(tmp_path / "x.pdf"))


def test_versionsvergleich():
    assert updater.ist_neuer("v1.10.0", "1.9.3")
    assert not updater.ist_neuer("v1.0.0", "1.0.0")
    assert updater.version_tupel("v2.1.0-beta") == (2, 1, 0)


def test_mehrere_pool_ordner(tmp_path):
    mein = tmp_path / "mein"
    pool_a, pool_b, nicht_gewaehlt = tmp_path / "pool" / "A", tmp_path / "pool" / "B", tmp_path / "pool" / "C"
    for o in (mein, pool_a, pool_b, nicht_gewaehlt):
        o.mkdir(parents=True)
    (mein / "x.ildoc").write_bytes(datei(b"01.01.20"))
    (mein / "y.ildoc").write_bytes(datei(b"01.01.20"))
    (mein / "z.ildoc").write_bytes(datei(b"01.01.20"))
    (pool_a / "x.ildoc").write_bytes(datei(b"01.01.20"))     # A steht oben: zählt
    (pool_b / "x.ildoc").write_bytes(datei(b"05.05.25"))
    (pool_b / "y.ildoc").write_bytes(datei(b"02.02.22"))
    (nicht_gewaehlt / "z.ildoc").write_bytes(datei(b"01.01.20"))  # wird nicht durchsucht

    ergebnis = {e.datei: e for e in core.vergleiche(str(mein), [str(pool_a), str(pool_b)], ["*.ildoc"])}
    assert ergebnis["x.ildoc"].status == core.GLEICH
    assert "2× im Pool" in ergebnis["x.ildoc"].hinweis
    assert ergebnis["y.ildoc"].status == core.POOL_NEUER
    assert ergebnis["z.ildoc"].status == core.NICHT_IM_POOL


def test_ueberlappende_pool_ordner_zaehlen_nicht_doppelt(tmp_path):
    mein, pool = tmp_path / "mein", tmp_path / "pool"
    (pool / "unter").mkdir(parents=True)
    mein.mkdir()
    (mein / "x.ildoc").write_bytes(datei(b"01.01.20"))
    (pool / "unter" / "x.ildoc").write_bytes(datei(b"01.01.20"))
    e = core.vergleiche(str(mein), [str(pool), str(pool / "unter")], ["*.ildoc"])[0]
    assert e.status == core.GLEICH and e.hinweis == ""


def test_alte_einstellungen_mit_einem_pool_ordner(tmp_path, monkeypatch):
    import json
    from poolcheck import einstellungen

    monkeypatch.setenv("APPDATA", str(tmp_path))
    ordner = tmp_path / einstellungen.APP_NAME   # "PoolCheck" oder "PoolCheck Nightly"
    ordner.mkdir()
    (ordner / "einstellungen.json").write_text(json.dumps({"pool_ordner": "P:/pool"}), encoding="utf-8")
    assert einstellungen.Einstellungen.laden().pool_ordner == ["P:/pool"]


def test_ausgeschlossene_dateien_werden_nicht_geprueft(tmp_path):
    mein, pool = tmp_path / "mein", tmp_path / "pool"
    (mein / "unter").mkdir(parents=True)
    pool.mkdir()
    for name in ("a.ildoc", "b.ildoc"):
        (mein / name).write_bytes(datei(b"01.01.20"))
        (pool / name).write_bytes(datei(b"01.01.20"))
    (mein / "unter" / "c.ildoc").write_bytes(datei(b"01.01.20"))

    gelesen = []
    original = core.datum_aus_datei
    core.datum_aus_datei = lambda p: (gelesen.append(p), original(p))[1]
    try:
        ergebnis = core.vergleiche(str(mein), [str(pool)], ["*.ildoc"],
                                   ausschliessen=[str(mein / "b.ildoc"), str(mein / "unter" / "c.ildoc")])
    finally:
        core.datum_aus_datei = original
    assert [e.datei for e in ergebnis] == ["a.ildoc"]
    assert not any("b.ildoc" in p and "mein" in p for p in gelesen)   # gar nicht erst gelesen


def test_export_zeigt_anzahl_ausgeschlossen(tmp_path):
    from openpyxl import load_workbook
    from poolcheck import export

    pfad = tmp_path / "x.xlsx"
    export.exportiere(ERGEBNISSE, str(pfad), "C:/mein", ["P:/pool"], ausgeschlossen=3)
    werte = {r[0].value: r[1].value for r in load_workbook(pfad)["Übersicht"].iter_rows()}
    assert werte["Ausgeschlossen"] == "3 Datei(en), nicht geprüft"


def test_ods_zeigt_datum_und_uhrzeit():
    from poolcheck import export
    zelle = export._ods_zelle(dt.datetime(2026, 12, 10, 14, 5))
    assert "<text:p>10.12.2026 14:05</text:p>" in zelle


def test_ein_blatt_je_status(tmp_path):
    import zipfile
    from openpyxl import load_workbook
    from poolcheck import export

    ergebnisse = [
        core.Ergebnis("a", "01.01.20", "01.01.20", core.GLEICH, "", "C:/a"),
        core.Ergebnis("b", "01.01.20", "02.02.22", core.POOL_NEUER, "", "C:/b"),
        core.Ergebnis("c", "01.01.20", "02.02.22", core.POOL_NEUER, "", "C:/c"),
        core.Ergebnis("d", "01.01.20", "-", core.NICHT_IM_POOL, "", "C:/d"),
    ]
    export.exportiere(ergebnisse, str(tmp_path / "x.xlsx"))
    wb = load_workbook(tmp_path / "x.xlsx")
    # Abweichungen zuerst, "Gleich" zuletzt, leere Status (z. B. "Kein Datum") entfallen
    assert wb.sheetnames == ["Vergleich", "Pool ist neuer (2)", "Nicht im Pool (1)", "Gleich (1)", "Übersicht"]
    assert wb["Pool ist neuer (2)"].max_row == 3

    export.exportiere(ergebnisse, str(tmp_path / "x.ods"))
    inhalt = zipfile.ZipFile(tmp_path / "x.ods").read("content.xml").decode()
    assert 'table:name="Pool ist neuer (2)"' in inhalt


def test_dauer_lesbar():
    assert core.dauer_text(0.84) == "0,8 s"
    assert core.dauer_text(45.2) == "45 s"
    assert core.dauer_text(187) == "3 Min 07 s"
    assert core.dauer_text(3725) == "1 Std 02 Min"


def test_dauer_in_der_uebersicht(tmp_path):
    from openpyxl import load_workbook
    from poolcheck import export

    pfad = tmp_path / "x.xlsx"
    export.exportiere(ERGEBNISSE, str(pfad), "C:/mein", ["P:/pool"], dauer=187.4)
    werte = {z[0].value: z[1].value for z in load_workbook(pfad)["Übersicht"].iter_rows()}
    assert werte["Dauer der Suche"] == "3 Min 07 s"
    export.exportiere(ERGEBNISSE, str(pfad), "C:/mein", ["P:/pool"])   # ohne Dauer: keine Zeile
    assert "Dauer der Suche" not in {z[0].value for z in load_workbook(pfad)["Übersicht"].iter_rows()}


def test_auftrag_aus_ildrw_datei(tmp_path):
    (tmp_path / "unter").mkdir()
    (tmp_path / "a.ildoc").write_bytes(b"x")
    assert core.auftrag_finden(str(tmp_path)) is None                       # keine .ildrw
    (tmp_path / "unter" / "99999(TIEF).ildrw").write_bytes(b"x")
    assert core.auftrag_finden(str(tmp_path)) == "99999(TIEF)"              # zur Not im Unterordner
    (tmp_path / "13301(M409008061).ILDRW").write_bytes(b"x")
    assert core.auftrag_finden(str(tmp_path)) == "13301(M409008061)"        # oberste Ebene gewinnt
    (tmp_path / "20000(Z).ildrw").write_bytes(b"x")
    assert core.auftrag_finden(str(tmp_path)) == "13301(M409008061)"        # dann alphabetisch


def test_dateiname_sicher():
    assert core.dateiname_sicher("13301(M409008061)_PoolCheck") == "13301(M409008061)_PoolCheck"
    assert core.dateiname_sicher('a:b/c?') == "a_b_c_"


def test_auftrag_in_der_uebersicht(tmp_path):
    from openpyxl import load_workbook
    from poolcheck import export

    pfad = tmp_path / "x.xlsx"
    export.exportiere(ERGEBNISSE, str(pfad), "C:/mein", ["P:/pool"], auftrag="13301(M409008061)")
    zeilen = [z[0].value for z in load_workbook(pfad)["Übersicht"].iter_rows()]
    assert zeilen[2] == "Auftrag"
    werte = {z[0].value: z[1].value for z in load_workbook(pfad)["Übersicht"].iter_rows()}
    assert werte["Auftrag"] == "13301(M409008061)"


def test_auftrag_ildrw_ist_ordner(tmp_path):
    schublade = tmp_path / "13301(M409008061).ildrw"
    (schublade / "Kapitel").mkdir(parents=True)
    (schublade / "a.ildoc").write_bytes(b"x")
    # "Mein Ordner" ist die Schublade selbst
    assert core.auftrag_finden(str(schublade)) == "13301(M409008061)"
    # "Mein Ordner" liegt innerhalb der Schublade
    assert core.auftrag_finden(str(schublade / "Kapitel")) == "13301(M409008061)"
    # "Mein Ordner" liegt darüber
    assert core.auftrag_finden(str(tmp_path)) == "13301(M409008061)"
    # Schublade mit abschließendem Schrägstrich
    assert core.auftrag_finden(str(schublade) + "/") == "13301(M409008061)"


def test_komponente_am_satzende_datum_davor():
    # Datum steht VOR der Komponente (Komponente am Ende des Satzes)
    inhalt = (VORLAGE + b" Kopfzeile \x0217.01.25 Seite \x00X:Datum\x00\x12\x00\x00\x00\x01\x02\x12\x04\x00"
              b" viel Text ohne Datum " * 2)
    info = core.finde_datum(inhalt)
    # Die Komponente selbst ist leer; das Datum daneben wird über die Suche im Dokument gefunden
    assert info.text == "17.01.25" and "im Dokument gefunden" in info.hinweis


def test_datum_irgendwo_im_dokument_wenn_komponente_leer():
    # Komponenten ohne Datum in der Nähe, Datum steht weit entfernt im Dokument
    inhalt = VORLAGE + b"X:Datum\x00\x12\x02\x12\x04\x00" + b"-" * 1000 + b" Stand 05.06.21 "
    info = core.finde_datum(inhalt)
    assert info.text == "05.06.21"
    assert "im Dokument gefunden" in info.hinweis


def test_ausdruecklicher_platzhalter_bleibt_kein_datum_auch_mit_datum_im_text():
    inhalt = datei(b"xx.xx.xx") + b"-" * 1000 + b" Stand 05.06.21 "
    assert core.finde_datum(inhalt).datum is None


def test_datum_mit_formatwechseln_zwischen_den_ziffern():
    # So steht "08.01.25" in 408.18.119_1(en).ildoc: zwischen den Zeichen wechselt die Schrift
    zerlegt = b"0\x02\x00)8\x02\x00 .\x02\x00)0\x02\x00 1.2\x02\x00)5"
    info = core.finde_datum(datei(zerlegt))
    assert info.text == "08.01.25"
    assert info.datum == dt.date(2025, 1, 8)


def test_platzhalter_hat_vorrang_vor_altem_datum_in_zweitem_kopfbereich():
    # So in 3.1WHB409_ex2.1BHB409(de).ildoc: ein Kopfbereich xx.xx.xx, ein zweiter noch 16.03.16
    inhalt = VORLAGE + KOPF % b"xx.xx.xx" + b" ... " + KOPF % b"16.03.16" + b" ... " + FUSS % b"xx.xx.x\xf8"
    info = core.finde_datum(inhalt)
    assert info.datum is None
    assert "„xx.xx.xx“" in info.fehler
    assert "an anderer Stelle steht noch 16.03.16" in info.fehler


def test_eigenes_erstellt_am_hat_vorrang_vor_kopfzeile():
    # So in 4.0WHB(de).ildoc nach dem Speichern: Kopfzeile (X:Datum) zeigt 15.06.12, von QuickSilver
    # aus dem Buch übernommen; der eigene Stand ("Erstellt:am" im Dokument) ist 01.02.08.
    lisp = b'(tell ileaf::*load-object* mid:put-data :variable-tag "Erstellt:am")'
    inhalt = VORLAGE + KOPF % b"15.06.12" + lisp + b" ... " + FUSS % b"01.02.08"
    info = core.finde_datum(inhalt)
    assert info.text == "01.02.08"
    assert "Kopf-/Fußzeile zeigt 15.06.12" in info.hinweis


def test_name_im_lisp_text_zaehlt_nicht():
    # Der Name "Erstellt:am" im Lisp-Text darf nicht das Datum der Kopfzeile davor "erben"
    lisp = b'(tell ileaf::*load-object* mid:put-data :variable-tag "Erstellt:am")'
    inhalt = VORLAGE + KOPF % b"15.06.12" + lisp
    info = core.finde_datum(inhalt)
    assert info.text == "15.06.12" and info.hinweis == ""     # nur Kopfzeile vorhanden -> Ersatz


def test_ohne_eigenes_datum_zaehlt_die_kopfzeile():
    assert core.finde_datum(VORLAGE + KOPF % b"17.01.25").text == "17.01.25"


def test_alt_ordner_erkennen():
    assert core.ist_alt_pfad(r"V:\pool\_ALT\x.ildoc")
    assert core.ist_alt_pfad(r"V:\pool\_Alt.ilfdr\unter\x.ildoc")
    assert core.ist_alt_pfad("/pool/_alt_2019/x.ildoc")
    assert core.ist_alt_pfad(r"V:\pool\707.ilcab\alt.ildrw\x.ildoc")
    assert core.ist_alt_pfad(r"V:\pool\707.ilcab\Alt.ildr\x.ildoc")
    assert core.ist_alt_pfad(r"V:\pool\Alt\x.ildoc")
    assert not core.ist_alt_pfad(r"V:\pool\Altbestand.ildrw\x.ildoc")
    assert core.ist_alt_pfad(r"V:\desktop35.ileaf\QuickSilver.ilcab\408_ALT.ilcab\de.ildrw\x.ildoc")
    assert core.ist_alt_pfad(r"V:\pool\408_alt_2019.ilcab\x.ildoc")
    assert not core.ist_alt_pfad(r"V:\pool\408_ALTERNATIV.ilcab\x.ildoc")
    assert not core.ist_alt_pfad(r"V:\pool\Kap_ALTE.ilfdr\x.ildoc")
    assert not core.ist_alt_pfad(r"V:\pool\408.ilcab\x.ildoc")
    assert not core.ist_alt_pfad(r"V:\pool\de.ildrw\_ALT.ildoc")     # Datei, kein Ordner


def test_alt_zaehlt_nicht_und_steht_nur_im_alt_blatt(tmp_path):
    from openpyxl import load_workbook
    from poolcheck import export

    mein, pool = tmp_path / "mein", tmp_path / "pool"
    (pool / "408_ALT.ilcab").mkdir(parents=True)
    (pool / "408.ilcab").mkdir()
    mein.mkdir()
    (mein / "a.ildoc").write_bytes(datei(b"06.10.16"))
    (pool / "408.ilcab" / "a.ildoc").write_bytes(datei(b"06.10.16"))
    (pool / "408_ALT.ilcab" / "a.ildoc").write_bytes(datei(b"01.01.25"))   # neuer, zählt aber nicht
    (mein / "b.ildoc").write_bytes(datei(b"01.01.20"))
    (pool / "408_ALT.ilcab" / "b.ildoc").write_bytes(datei(b"01.01.21"))   # nur in _ALT
    (mein / "c.ildoc").write_bytes(datei(b"01.01.20"))

    ergebnis = {e.datei: e for e in core.vergleiche(str(mein), [str(pool)], ["*.ildoc"])}
    assert ergebnis["a.ildoc"].status == core.GLEICH                     # _ALT-Kopie ignoriert
    assert "in _ALT (zählt nicht)" in ergebnis["a.ildoc"].hinweis
    assert ergebnis["b.ildoc"].status == core.NUR_ALT
    assert ergebnis["c.ildoc"].status == core.NICHT_IM_POOL

    zeilen = {z.datei: z for z in core.alt_zeilen(ergebnis.values())}
    assert set(zeilen) == {"a.ildoc", "b.ildoc"}
    assert "nur in _ALT" in zeilen["b.ildoc"].hinweis
    assert "auch im aktuellen Pool" in zeilen["a.ildoc"].hinweis

    pfad = tmp_path / "x.xlsx"
    export.exportiere(list(ergebnis.values()), str(pfad), str(mein), [str(pool)])
    wb = load_workbook(pfad)
    assert "_ALT (2)" in wb.sheetnames
    assert [z[0] for z in wb["Vergleich"].iter_rows(values_only=True)][1:] and \
        "b.ildoc" not in [z[0] for z in wb["Vergleich"].iter_rows(values_only=True)]
    assert not any(n.startswith("Nur in _ALT") for n in wb.sheetnames)
    werte = {z[0].value: z[1].value for z in wb["Übersicht"].iter_rows()}
    assert werte["Dateien gesamt"] == 2
    assert werte["In _ALT gefunden"] == "2 Datei(en), davon 1 nur in _ALT (nicht verglichen)"
    export.exportiere(list(ergebnis.values()), str(tmp_path / "x.ods"), str(mein), [str(pool)])


def test_pool_ordner_selbst_ist_alt(tmp_path):
    mein, alt = tmp_path / "mein", tmp_path / "408_ALT.ilcab"
    (alt / "de.ildrw").mkdir(parents=True)
    mein.mkdir()
    (mein / "a.ildoc").write_bytes(datei(b"06.10.16"))
    (alt / "de.ildrw" / "a.ildoc").write_bytes(datei(b"01.01.10"))
    e = core.vergleiche(str(mein), [str(alt)], ["*.ildoc"])[0]
    assert e.status == core.NUR_ALT and len(e.alt) == 1


def test_archivierte_auftraege_zaehlen_nicht_und_stehen_im_reiter_archiv(tmp_path):
    from openpyxl import load_workbook
    from poolcheck import export

    mein, pool = tmp_path / "mein", tmp_path / "pool"
    (mein / "Archivierte Aufträge").mkdir(parents=True)
    for unter in ("Archivierte Aufträge/707.ilcab", "ARCHIVIERTE AUFTRAEGE/708.ilcab", "Aktuell/707.ilcab"):
        (pool / unter).mkdir(parents=True)
    (mein / "a.ildoc").write_bytes(datei(b"01.01.20"))
    (mein / "b.ildoc").write_bytes(datei(b"01.01.20"))
    (mein / "Archivierte Aufträge" / "x.ildoc").write_bytes(datei(b"01.01.20"))   # eigenes Archiv: nie
    (pool / "Archivierte Aufträge" / "707.ilcab" / "a.ildoc").write_bytes(datei(b"05.05.25"))
    (pool / "ARCHIVIERTE AUFTRAEGE" / "708.ilcab" / "b.ildoc").write_bytes(datei(b"05.05.25"))
    (pool / "Aktuell" / "707.ilcab" / "a.ildoc").write_bytes(datei(b"01.01.20"))

    ergebnis = {e.datei: e for e in core.vergleiche(str(mein), [str(pool)], ["*.ildoc"])}
    assert set(ergebnis) == {"a.ildoc", "b.ildoc"}
    assert ergebnis["a.ildoc"].status == core.GLEICH                     # Archiv-Kopie zählt nicht
    assert "1× im Archiv (zählt nicht)" in ergebnis["a.ildoc"].hinweis
    assert ergebnis["b.ildoc"].status == core.NUR_ARCHIV
    zeilen = {z.datei: z.hinweis for z in core.archiv_zeilen(ergebnis.values())}
    assert "auch im aktuellen Pool" in zeilen["a.ildoc"] and "nur im Archiv" in zeilen["b.ildoc"]

    # Pool-Ordner, der selbst im Archiv liegt: Treffer sind "nur im Archiv"
    e = core.vergleiche(str(mein), [str(pool / "Archivierte Aufträge" / "707.ilcab")], ["*.ildoc"])
    assert {x.datei: x.status for x in e}["a.ildoc"] == core.NUR_ARCHIV

    pfad = tmp_path / "x.xlsx"
    export.exportiere(list(ergebnis.values()), str(pfad), str(mein), [str(pool)])
    wb = load_workbook(pfad)
    assert "Archiv (2)" in wb.sheetnames
    assert "Archiv-Ordner" in [c.value for c in wb["Archiv (2)"][1]]
    assert "b.ildoc" not in [z[0] for z in wb["Vergleich"].iter_rows(values_only=True)]
    werte = {z[0].value: z[1].value for z in wb["Übersicht"].iter_rows()}
    assert werte["Dateien gesamt"] == 1
    assert werte["Im Archiv gefunden"] == "2 Datei(en), davon 1 nur im Archiv (nicht verglichen)"
    assert core.im_gesperrten_ordner(r"V:\\Pool\\Archivierte Auftraege\\x\\a.ildoc")
    assert not core.im_gesperrten_ordner(r"V:\\Pool\\Archivierte\\a.ildoc")
