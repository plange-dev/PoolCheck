# Änderungen

## 1.0.5 (in Entwicklung, nightly)
- Neu: Reiter „Archiv“ bzw. Blatt „Archiv (n)“: Dateien, die im Pool in „Archivierte Aufträge“ /
  „Archivierte Auftraege“ liegen. Archiv-Kopien zählen beim Vergleich nicht; liegt eine Datei nur im
  Archiv, hat sie den Status „Nur im Archiv“ und erscheint nur dort. Archivierte Aufträge in „Mein Ordner“
  werden nicht durchsucht.

## 1.0.4
- Neu: _ALT-Ordner im Pool (Name ist „alt“ oder enthält „_ALT“, z. B. „alt.ildrw“, „408_ALT.ilcab“, auch als Pool-Ordner selbst) werden
  nicht mehr gepflegt: Kopien dort zählen beim Vergleich nicht. Liegt eine Datei im Pool nur in _ALT,
  bekommt sie den Status „Nur in _ALT“ und erscheint nur im Reiter „_ALT“ bzw. im Blatt „_ALT (n)“
  (eine Zeile je Datei mit _ALT-Ordner), nicht unter Alle/Abweichungen/Nicht im Pool.
- Behoben: Eigener Stand des Dokuments („Erstellt:am“) hat jetzt Vorrang vor der Anzeige in der
  Kopf-/Fußzeile („X:Datum“). QuickSilver schreibt dort beim Öffnen im Buch u. U. den Wert eines anderen
  Kapitels hinein (z. B. 15.06.12 statt 01.02.08). Abweichende Kopfzeilen-Daten stehen im Hinweis.
- Behoben: Der Name „Erstellt:am“ im Lisp-Text der Kopfzeile wurde als eigene Datumsstelle gezählt.
- Der Inhalt einer Datums-Komponente wird jetzt genau gelesen (bis zu ihrem Ende), statt in der Umgebung zu suchen.
- Behoben: Steht in einem Kopf-/Fußbereich „xx.xx.xx“, in einem anderen (z. B. zweite Seitenvorlage)
  aber noch ein altes Datum, wurde das alte Datum angezeigt. Jetzt: „Kein Datum gefunden“ mit Hinweis
  „… steht „xx.xx.xx“; an anderer Stelle steht noch 16.03.16“.

## 1.0.3
- Neu: „Listen kombinieren...“ – mehrere gespeicherte Listen (.xlsx, .csv, .ods) zusammenführen,
  ohne doppelte Dateien (neueste Liste zählt), mit Spalte „Quelle“. Im Programm werden zuerst die
  Abweichungen gezeigt; die gespeicherte Datei hat die Blätter „Unterschiede“, „Alle“ und „Übersicht“.
- Übersicht enthält jetzt auch die Anzahl der Abweichungen
- Doppelklick auf eine Datei, die auf diesem Rechner nicht erreichbar ist, zeigt einen Hinweis
- Neu: Status-Kacheln über der Tabelle (Anzahl je Status, Klick filtert); ersetzt „Nur Abweichungen zeigen“
- Neu: „Listen kombinieren → Ganzen Ordner mit Listen…“ kombiniert alle Listen eines Ordners auf einmal
- Neu: Gespeicherte .xlsx/.ods enthalten ein Arbeitsblatt je Status, z. B. „Pool ist neuer (12)“
- Neu: Dauer der Suche in der Statuszeile und im Blatt „Übersicht“ der gespeicherten Liste
- Neu: Beim Speichern steht der Auftrag im Dateinamen, z. B. „13301(M409008061)_PoolCheck_2026-12-15.xlsx“
  (Name der .ildrw-Datei im eigenen Ordner); außerdem Zeile „Auftrag“ in der Übersicht
- Behoben: Stand im Kopf-/Fußbereich nur ein Platzhalter (xx.xx.xx, TT.MM.JJ), wurde irgendein anderes
  Datum aus dem Text genommen (z. B. aus einer Änderungsliste) und als alter Datumsstand angezeigt.
  Jetzt: „Kein Datum gefunden“ mit Hinweis „kein Datum eingetragen, im Kopf-/Fußbereich steht „xx.xx.xx““.
- Behoben: Auftrag wurde nicht erkannt, wenn die .ildrw ein Ordner (Interleaf-Schublade) ist, z. B. „Mein Ordner“ = „13301(M409008061).ildrw“
- Behoben: Steht die Datums-Komponente am Ende des Satzes (Datum davor), wurde das Datum nicht gefunden.
  Jetzt wird zuerst hinter, dann vor der Komponente gesucht und notfalls im ganzen Dokument
  (Hinweis „Datum nicht an der Datums-Komponente, im Dokument gefunden“). Ein ausdrücklicher
  Platzhalter wie xx.xx.xx bleibt „kein Datum“.
- Behoben: Datum mit Formatwechseln zwischen den Ziffern (z. B. „0“ „8“ „.“ „0“ „1.2“ „5“) wurde nicht erkannt
- Neu: „PoolCheck Nightly“ als Testversion, neben PoolCheck installierbar, mit eigenem Update-Kanal

## 1.0.2
- „Pfad einfügen...“ entfernt; Pool-Ordner werden nur noch über „Hinzufügen...“ ausgewählt
- Behoben: Fehlermeldung bei „Nach Updates suchen“ führte zu einem Programmfehler
- Behoben: In .ods-Dateien stand bei „Erstellt am“ kein lesbares Datum
- Statuszeile läuft nicht mehr in die Formatauswahl hinein

## 1.0.1
- Mehrere Pool-Ordner angeben, damit nur gezielte Ordner durchsucht werden
- Liegt eine Datei in mehreren Pool-Ordnern, zählt der obere; Hinweis in der Tabelle
- Dateien ausschließen: Häkchen-Liste wie Excel-Filter oder Rechtsklick in der Tabelle (gilt bis Programmende)

## 1.0.0
- Erste Version als Python-Programm mit Fenster
- Datum aus den Feldern „X:Datum“ und „Erstellt:am“ (Kopf-/Fußbereich), auch mit markierten Zeichen
- Vergleich mit gleichnamigen Dateien im Pool, farbige Tabelle, Ladebalken mit Prozent, Abbrechen
- Liste speichern als Excel (.xlsx), CSV (.csv) oder OpenDocument (.ods, z. B. LibreOffice), mit Farben und Übersichtsblatt
- Update-Funktion über GitHub Releases
- Installer mit Inno Setup, kompiliert mit Nuitka
