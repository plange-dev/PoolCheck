"""Tests für "Listen kombinieren"."""
import datetime as dt
import os

import pytest

from poolcheck import core, export, kombinieren


def eintrag(datei, status, mein="06.10.16", pool="06.10.16", pfad=None, hinweis=""):
    return core.Ergebnis(datei, mein, pool, status, hinweis, pfad or f"C:\\mein\\{datei}", f"P:\\pool\\{datei}")


def speichere(tmp_path, name, eintraege):
    pfad = tmp_path / name
    export.exportiere(eintraege, str(pfad), "C:\\mein", ["P:\\pool"])
    return str(pfad)


@pytest.mark.parametrize("endung", [".xlsx", ".csv", ".ods"])
def test_liste_lesen_alle_formate(tmp_path, endung):
    pfad = speichere(tmp_path, "liste" + endung, [
        eintrag("a.ildoc", core.GLEICH),
        eintrag("b.ildoc", core.POOL_NEUER, mein="01.01.20", pool="02.02.22", hinweis="Mehrere Daten: x"),
        eintrag("c.ildoc", core.NICHT_IM_POOL, pool="-"),
    ])
    liste = kombinieren.lese_liste(pfad)
    assert liste.name == "liste" + endung
    assert liste.erstellt is not None
    b = {e.datei: e for e in liste.eintraege}["b.ildoc"]
    assert (b.mein_datum, b.pool_datum, b.status) == ("01.01.20", "02.02.22", core.POOL_NEUER)
    assert b.hinweis == "Mehrere Daten: x"
    assert b.pfad == "C:\\mein\\b.ildoc"
    assert {e.datei: e for e in liste.eintraege}["c.ildoc"].pool_datum == "-"


def test_kombinieren_ohne_doppelte_neueste_liste_gewinnt(tmp_path):
    alt = speichere(tmp_path, "montag.xlsx", [
        eintrag("a.ildoc", core.POOL_NEUER, mein="01.01.20", pool="02.02.22"),
        eintrag("nur_alt.ildoc", core.GLEICH),
    ])
    neu = speichere(tmp_path, "dienstag.ods", [
        eintrag("a.ildoc", core.GLEICH, mein="02.02.22", pool="02.02.22"),
        eintrag("kollege.ildoc", core.MEINE_NEUER, pfad="D:\\kollege\\kollege.ildoc"),
    ])
    listen = [kombinieren.lese_liste(alt), kombinieren.lese_liste(neu)]
    listen[0].erstellt = dt.datetime(2026, 12, 14, 9, 0)
    listen[1].erstellt = dt.datetime(2026, 12, 15, 9, 0)

    ergebnis = {e.datei: e for e in kombinieren.kombiniere(listen)}
    assert len(ergebnis) == 3                                    # a nur einmal
    a = ergebnis["a.ildoc"]
    assert a.status == core.GLEICH                               # neueste Liste zählt
    assert a.quelle == "dienstag.ods, montag.xlsx"
    assert "montag.xlsx: Pool ist neuer" in a.hinweis
    assert ergebnis["nur_alt.ildoc"].quelle == "montag.xlsx"
    assert ergebnis["kollege.ildoc"].quelle == "dienstag.ods"


def test_gleicher_dateiname_anderer_pfad_bleibt_getrennt():
    l1 = kombinieren.Liste("a.xlsx", "a.xlsx", dt.datetime(2026, 1, 1),
                           [eintrag("x.ildoc", core.GLEICH, pfad="C:\\anna\\x.ildoc")])
    l2 = kombinieren.Liste("b.xlsx", "b.xlsx", dt.datetime(2026, 1, 2),
                           [eintrag("x.ildoc", core.POOL_NEUER, pfad="C:\\ben\\x.ildoc")])
    assert len(kombinieren.kombiniere([l1, l2])) == 2


def test_abweichungen_zuerst():
    liste = kombinieren.Liste("a.xlsx", "a.xlsx", None, [
        eintrag("a.ildoc", core.GLEICH), eintrag("b.ildoc", core.POOL_NEUER)])
    assert [e.datei for e in kombinieren.kombiniere([liste])] == ["b.ildoc", "a.ildoc"]


def test_kombinierte_liste_speichern_hat_blatt_unterschiede(tmp_path):
    from openpyxl import load_workbook
    liste = kombinieren.Liste("montag.xlsx", "", None, [
        eintrag("a.ildoc", core.GLEICH), eintrag("b.ildoc", core.POOL_NEUER)])
    ergebnis = kombinieren.kombiniere([liste])
    pfad = tmp_path / "kombi.xlsx"
    export.exportiere(ergebnis, str(pfad), quellen=["montag.xlsx"])
    wb = load_workbook(pfad)
    assert wb.sheetnames == ["Unterschiede", "Alle", "Pool ist neuer (1)", "Gleich (1)", "Übersicht"]
    assert [z[0] for z in wb["Pool ist neuer (1)"].iter_rows(values_only=True)] == ["Datei", "b.ildoc"]
    unterschiede = [[c.value for c in z] for z in wb["Unterschiede"].iter_rows()]
    assert unterschiede[0][-1] == "Quelle"
    assert [z[0] for z in unterschiede[1:]] == ["b.ildoc"]
    assert wb["Alle"].max_row == 3
    werte = {z[0].value: z[1].value for z in wb["Übersicht"].iter_rows()}
    assert werte["Kombinierte Listen"] == "montag.xlsx"
    assert werte["Abweichungen"] == 1
    # Eine kombinierte Liste lässt sich selbst wieder einlesen (Blatt "Alle")
    assert len(kombinieren.lese_liste(str(pfad)).eintraege) == 2


def test_fremde_datei_wird_verstaendlich_abgelehnt(tmp_path):
    pfad = tmp_path / "irgendwas.csv"
    pfad.write_text("Name;Wert\nx;1\n", encoding="utf-8")
    with pytest.raises(kombinieren.ListenFehler, match="Keine PoolCheck-Liste"):
        kombinieren.lese_liste(str(pfad))
    kaputt = tmp_path / "kaputt.xlsx"
    kaputt.write_bytes(b"kein zip")
    with pytest.raises(kombinieren.ListenFehler, match="kaputt.xlsx"):
        kombinieren.lese_liste(str(kaputt))
    assert os.path.exists(kaputt)


def test_ganzen_ordner_kombinieren(tmp_path):
    speichere(tmp_path, "anna.xlsx", [eintrag("a.ildoc", core.POOL_NEUER, pfad="C:\\anna\\a.ildoc")])
    speichere(tmp_path, "ben.ods", [eintrag("b.ildoc", core.GLEICH, pfad="C:\\ben\\b.ildoc")])
    speichere(tmp_path, "carl.csv", [eintrag("c.ildoc", core.NICHT_IM_POOL, pfad="C:\\carl\\c.ildoc")])
    (tmp_path / "~$anna.xlsx").write_bytes(b"Sperrdatei von Excel")
    (tmp_path / "notizen.csv").write_text("Name;Wert\n", encoding="utf-8")
    (tmp_path / "bild.png").write_bytes(b"x")
    (tmp_path / "unter").mkdir()
    speichere(tmp_path / "unter", "nicht_mit.xlsx", [eintrag("z.ildoc", core.GLEICH)])
    # ein früher gespeichertes Kombi-Ergebnis im selben Ordner darf nicht mitgezählt werden
    alt = kombinieren.kombiniere([kombinieren.lese_liste(str(tmp_path / "anna.xlsx"))])
    export.exportiere(alt, str(tmp_path / "Kombiniert.xlsx"), quellen=["anna.xlsx"])

    listen, uebersprungen = kombinieren.listen_im_ordner(str(tmp_path))
    assert [l.name for l in listen] == ["anna.xlsx", "ben.ods", "carl.csv"]
    assert any("notizen.csv" in u for u in uebersprungen)
    assert any("Kombiniert.xlsx: schon eine kombinierte Liste" in u for u in uebersprungen)
    assert len(kombinieren.kombiniere(listen)) == 3
