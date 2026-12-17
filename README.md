# PoolCheck

Vergleicht das Datum im Kopf-/Fußbereich von Interleaf-/QuickSilver-Dateien (`*.ildoc`)
in deinem Ordner mit den gleichnamigen Dateien im Pool.

- Liest das Datum aus den Feldern **„X:Datum“** und **„Erstellt:am“** (z. B. `06.10.16`)
- Status-Kacheln zum Filtern mit einem Klick
- Ganzen Ordner mit Listen kombinieren, ein Excel-Arbeitsblatt je Status
- Dateien per Häkchen-Liste oder Rechtsklick ausschließen
- Mehrere Pool-Ordner möglich: nur die gewählten Ordner werden durchsucht
- Farbige Tabelle: grün = gleich, rot = Pool ist neuer, gelb = deine Datei ist neuer
- Ladebalken mit Prozentanzeige, Abbrechen jederzeit möglich
- Liste speichern als Excel (.xlsx), CSV (.csv) oder OpenDocument (.ods, z. B. LibreOffice), mit Farben und Übersichtsblatt
- Sucht beim Start nach Updates auf GitHub und installiert sie auf Wunsch

## Für Anwender

1. Unter **Releases** die neueste `PoolCheck_Setup_x.y.z.exe` herunterladen und ausführen.
   Es sind keine Administratorrechte nötig.
2. Programm starten und „Mein Ordner“ auswählen.
3. Unter „Pool-Ordner“ mit **Hinzufügen...** gezielt die Ordner wählen, die durchsucht werden sollen.
   Für jeden weiteren Ordner erneut **Hinzufügen...** klicken. Liegt eine Datei in mehreren
   Pool-Ordnern, zählt der obere Ordner; die Reihenfolge lässt sich mit **Nach oben/unten** ändern.
4. Auf **Vergleichen** klicken.
5. Ein Doppelklick auf eine Zeile öffnet den Ordner der Datei im Explorer.
   **Dateien ausschließen:** Mit **Dateien auswählen...** erscheint eine Liste mit Häkchen wie beim
   Filter in Excel; Haken weg = Datei wird nicht geprüft. Oder in der Tabelle Zeilen markieren und
   per Rechtsklick (oder Entf-Taste) **Ausschließen**. Ausgeschlossene Dateien werden beim nächsten
   Vergleich übersprungen und nicht exportiert. Das gilt nur bis zum Schließen des Programms.
6. Unten rechts das Format wählen (Excel, CSV oder OpenDocument) und auf **Liste speichern** klicken.
   Als Dateiname wird der **Auftrag** vorgeschlagen: der Name der `.ildrw`-Schublade ohne Endung,
   z. B. `13301(M409008061)_PoolCheck_2026-12-15.xlsx`. Gefunden wird sie, wenn „Mein Ordner“ selbst
   (oder ein übergeordneter Ordner) `….ildrw` heißt, sonst als Ordner oder Datei `….ildrw` darin
   (oberste Ebene zuerst, dann alphabetisch).
7. **Status-Kacheln** über der Tabelle zeigen die Anzahl je Status (Alle, Abweichungen, Pool ist neuer,
   …). Ein Klick auf eine Kachel zeigt nur diese Dateien, ein zweiter Klick wieder alle.
8. **Listen kombinieren** (unten, oder im Menü *Datei*):
   - **Ganzen Ordner mit Listen…**: alle PoolCheck-Listen (.xlsx, .csv, .ods) in einem Ordner auf einmal,
     z. B. einem gemeinsamen Ordner auf dem Netzlaufwerk. Bereits kombinierte Listen und fremde Dateien
     werden übersprungen. Der Ordner wird gemerkt.
   - **Einzelne Listen auswählen…**: bestimmte Listen anklicken.

   Jede Datei kommt nur einmal vor; steht sie in mehreren Listen, zählt die neueste (abweichende ältere
   Einträge stehen im Hinweis). Die Spalte „Quelle“ zeigt die Herkunft. Zuerst werden die Abweichungen
   gezeigt.
9. **Gespeicherte Excel-/ODS-Datei:** neben „Vergleich“ (bzw. „Unterschiede“ und „Alle“ bei kombinierten
   Listen) gibt es **ein Arbeitsblatt je Status** mit der Anzahl im Namen, z. B. „Pool ist neuer (12)“,
   , ein Blatt **„_ALT (n)“** mit den Dateien, die im Pool in einem _ALT-Ordner liegen (im Programm: Reiter „_ALT“; _ALT-Kopien zählen beim Vergleich nicht)
   und das Blatt „Übersicht“ (mit Ordnern, Anzahl je Status und **Dauer der Suche**). So muss man in
   Excel nicht filtern.

Updates: Beim Start prüft das Programm, ob es eine neuere Version gibt (abschaltbar unter
*Hilfe*). Manuell: *Hilfe → Nach Updates suchen*.

Einstellungen und Protokoll liegen in `%APPDATA%\PoolCheck`.

## Repository

Quellcode und Releases: https://github.com/plange-dev/PoolCheck

Das Repository muss **öffentlich** sein, sonst kann die Update-Funktion die Releases nicht abrufen.
Die Adresse steht an zwei Stellen und muss dort übereinstimmen:
`GITHUB_REPO` in `poolcheck/__init__.py` und `MyAppURL` in `installer/PoolCheck.iss`.

## Zweige

| Zweig | Zweck |
|---|---|
| `nightly` | Entwicklung: Neue Funktionen und Änderungen kommen hierher. Bei jedem Push laufen die Tests. |
| `main` | Stabiler Stand. `nightly` wird per Pull Request nach `main` gemergt, wenn es fertig ist. Releases werden nur von `main` gebaut. |

**Nightly testen:** Jeder Push auf `nightly` baut automatisch **PoolCheck Nightly** und stellt es
als Pre-Release unter https://github.com/plange-dev/PoolCheck/releases/tag/nightly bereit
(Setup `PoolCheck-Nightly_Setup_<Version>.exe`, z. B. 1.0.3.57 = nächste Version 1.0.3, Build 57).

- Wird **neben** PoolCheck installiert: eigener Ordner, eigene Verknüpfung „PoolCheck Nightly“
  (oranges Symbol), eigene Einstellungen (`%APPDATA%\PoolCheck Nightly`).
- Holt sich Updates **nur** aus dem Pre-Release „nightly“. PoolCheck holt sich Updates nur aus den
  normalen Releases. Beide stören sich nicht.
- Lokal bauen: `build.bat nightly` (normale Version: `build.bat`).

**Versionsnummern der Zweige:** `nightly` ist immer eine Nummer höher als das letzte Release
(z. B. letztes Release 1.0.4 → nightly 1.0.5). Das stellt GitHub automatisch ein
(`.github/workflows/nightly-version.yml`), bei jedem Push auf nightly und nach jedem Release.
Wird nightly nach main gemergt, bekommt das nächste Release genau diese Nummer. Nach einem
Release einmal `git pull` auf nightly ausführen, um die neue Nummer zu holen.

Ablauf:

```bat
git switch nightly
:: ... Änderungen machen ...
git commit -am "Neue Funktion"
git push
```

Wenn `nightly` fertig ist: auf GitHub **Pull requests → New pull request**, `base: main` ← `compare: nightly`,
Tests abwarten, **Merge**. Danach von `main` aus ein Release starten (siehe unten).

## Neue Version veröffentlichen

Versionsnummern laufen automatisch fortlaufend: 1.0.0 → 1.0.1 → … → 1.0.9 → **1.1.0** → 1.1.1 → …
→ 1.9.9 → **2.0.0**. Eine 10 gibt es an keiner Stelle.

1. Änderungen wie gewohnt committen und auf `main` hochladen (`git push`).
2. Auf GitHub: Reiter **Actions** → **Build** → **Run workflow** → Zweig `main` → **Run workflow**.

GitHub vergibt dann die nächste Versionsnummer, trägt sie in `poolcheck/__init__.py` ein,
kompiliert mit Nuitka, baut das Setup mit Inno Setup, setzt den Tag und veröffentlicht das Release.
Schlägt der Build fehl, wird keine Nummer verbraucht. Alle installierten Programme bieten danach
das Update an.

Die Nummer richtet sich nach dem höchsten vorhandenen Tag. Sie wird nur in das Release
geschrieben, nicht auf den Zweig `main`; dort darf `__version__` also auf einem älteren Stand
bleiben. Wer eine größere Nummer möchte (z. B. 2.0.0), trägt sie in `poolcheck/__init__.py` ein;
eine höhere Nummer in der Datei hat Vorrang.

Nächste Nummer lokal anzeigen: `python tools/version.py naechste`

## Lokal entwickeln und bauen

Voraussetzungen unter Windows:
- **Python 3.12** von python.org (nicht aus dem Microsoft Store, damit Nuitka und tkinter funktionieren)
- **Inno Setup 6**: https://jrsoftware.org/isdl.php
- Ein C-Compiler: Nuitka lädt beim ersten Lauf selbst einen herunter (MinGW), alternativ Visual Studio Build Tools.

```bat
python -m pip install -r requirements-dev.txt
python PoolCheck.py        :: aus dem Quellcode starten
python -m pytest                 :: Tests
build.bat                        :: exe + Setup bauen -> dist\
```

## Aufbau

```
PoolCheck.py              Startdatei (wird zur .exe kompiliert)
poolcheck/
  __init__.py                   Versionsnummer, GitHub-Repository
  core.py                       Datum lesen und Ordner vergleichen
  export.py                     Speichern als .xlsx, .csv oder .ods
  kombinieren.py                Gespeicherte Listen einlesen und zusammenführen
  updater.py                    Update über GitHub Releases
  gui.py                        Fenster (tkinter)
  einstellungen.py              Zuletzt benutzte Ordner merken
tests/                          Tests (pytest)
tools/version.py                Fortlaufende Versionsnummern
installer/PoolCheck.iss   Inno-Setup-Skript
assets/icon.ico                 Programmsymbol
build.bat                       Bauen: Nuitka + Inno Setup
.github/workflows/build.yml     Automatischer Build und Release
CONTRIBUTORS.md                 Mitwirkende
```

## Hinweise

- Echte `.ildoc`-Dateien werden per `.gitignore` nicht ins Repository übernommen.
- Mit Nuitka kompilierte Programme werden von Virenscannern manchmal fälschlich gemeldet.
  Abhilfe schafft eine Code-Signatur des Setups oder eine Freigabe durch die IT.

## Mitwirkende

- [@plange-dev](https://github.com/plange-dev): Projektleitung, Idee und Tests

Siehe auch [CONTRIBUTORS.md](CONTRIBUTORS.md).
