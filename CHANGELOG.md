# Änderungen

## Nächste Version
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
