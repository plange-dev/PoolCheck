"""Fenster (tkinter) für den PoolCheck."""
from __future__ import annotations

import datetime as dt
import logging
import os
import queue
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from . import APP_NAME, GITHUB_REPO, __version__, core, export, ist_kompiliert, updater
from .einstellungen import Einstellungen, daten_ordner

log = logging.getLogger(__name__)

FARBEN = {
    core.GLEICH: "#d4edda",
    core.POOL_NEUER: "#f8d7da",
    core.MEINE_NEUER: "#fff3cd",
    core.NICHT_IM_POOL: "#e9ecef",
    core.KEIN_DATUM: "#e9ecef",
}
SPALTEN = [
    ("datei", "Datei", 260),
    ("mein_datum", "Mein Datum", 90),
    ("pool_datum", "Pool-Datum", 90),
    ("status", "Status", 130),
    ("hinweis", "Hinweis", 380),
]


def _ressource(name: str) -> str:
    """Pfad zu einer mitgelieferten Datei (Quellcode oder kompilierte .exe)."""
    kandidaten = [
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "assets", name),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", name),
    ]
    return next((p for p in kandidaten if os.path.exists(p)), "")


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} {__version__}: Meine Dateien gegen Pool")
        self.geometry("1000x680")
        self.minsize(760, 480)
        icon = _ressource("icon.ico")
        if icon and os.name == "nt":
            try:
                self.iconbitmap(icon)
            except tk.TclError:
                pass

        self.einst = Einstellungen.laden()
        self.ergebnisse: list[core.Ergebnis] = []
        self._zeilen: list[core.Ergebnis] = []
        self.letzte_ordner = ("", "")
        self.nachrichten: "queue.Queue[tuple]" = queue.Queue()
        self.abbruch = threading.Event()
        self.arbeiter: Optional[threading.Thread] = None
        self.sortierung = ("status", False)

        self._stil()
        self._menue()
        self._oberflaeche()
        self.protocol("WM_DELETE_WINDOW", self._beenden)
        self.after(100, self._nachrichten_abholen)
        if self.einst.auto_update:
            self.after(1500, lambda: self.update_suchen(still=True))

    # ------------------------------------------------------------------ Aufbau
    def _stil(self) -> None:
        stil = ttk.Style(self)
        if "vista" in stil.theme_names():
            stil.theme_use("vista")
        stil.configure("Start.TButton", font=("Segoe UI", 10, "bold"))
        stil.configure("Prozent.TLabel", font=("Segoe UI", 12, "bold"))
        stil.configure("Treeview", rowheight=22)

    def _menue(self) -> None:
        leiste = tk.Menu(self)
        datei = tk.Menu(leiste, tearoff=False)
        datei.add_command(label="Liste speichern...", command=self.liste_speichern)
        datei.add_separator()
        datei.add_command(label="Beenden", command=self._beenden)
        leiste.add_cascade(label="Datei", menu=datei)

        hilfe = tk.Menu(leiste, tearoff=False)
        hilfe.add_command(label="Nach Updates suchen...", command=lambda: self.update_suchen(still=False))
        self.var_auto_update = tk.BooleanVar(value=self.einst.auto_update)
        hilfe.add_checkbutton(label="Beim Start automatisch nach Updates suchen",
                              variable=self.var_auto_update, command=self._einstellungen_merken)
        hilfe.add_separator()
        hilfe.add_command(label="Über...", command=self._ueber)
        leiste.add_cascade(label="Hilfe", menu=hilfe)
        self.config(menu=leiste)

    def _oberflaeche(self) -> None:
        oben = ttk.Frame(self, padding=(12, 12, 12, 6))
        oben.pack(fill="x")
        oben.columnconfigure(1, weight=1)

        self.var_mein = tk.StringVar(value=self.einst.mein_ordner)
        self.var_pool = tk.StringVar(value=self.einst.pool_ordner)
        for zeile, (text, var) in enumerate([("Mein Ordner:", self.var_mein), ("Pool-Ordner:", self.var_pool)]):
            ttk.Label(oben, text=text).grid(row=zeile, column=0, sticky="w", pady=3)
            ttk.Entry(oben, textvariable=var).grid(row=zeile, column=1, sticky="ew", padx=6, pady=3)
            ttk.Button(oben, text="Durchsuchen...", command=lambda v=var: self._ordner_waehlen(v)
                       ).grid(row=zeile, column=2, pady=3)

        optionen = ttk.Frame(oben)
        optionen.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Label(optionen, text="Dateiendungen:").pack(side="left")
        self.var_endungen = tk.StringVar(value=self.einst.endungen)
        ttk.Entry(optionen, textvariable=self.var_endungen, width=22).pack(side="left", padx=6)
        ttk.Label(optionen, text="(z. B. *.ildoc;*.doc, * = alle)", foreground="#666").pack(side="left")

        self.var_unter = tk.BooleanVar(value=self.einst.unterordner)
        ttk.Checkbutton(optionen, text="Unterordner einbeziehen", variable=self.var_unter
                        ).pack(side="left", padx=(18, 0))
        self.var_nur_abw = tk.BooleanVar(value=self.einst.nur_abweichungen)
        ttk.Checkbutton(optionen, text="Nur Abweichungen zeigen", variable=self.var_nur_abw,
                        command=self._tabelle_fuellen).pack(side="left", padx=(12, 0))

        self.btn_abbrechen = ttk.Button(optionen, text="Abbrechen", command=self.abbrechen, state="disabled")
        self.btn_abbrechen.pack(side="right")
        self.btn_start = ttk.Button(optionen, text="Vergleichen", style="Start.TButton", command=self.starten)
        self.btn_start.pack(side="right", padx=6)
        self.bind("<Return>", lambda _e: self.starten())

        # Tabelle
        mitte = ttk.Frame(self, padding=(12, 6))
        mitte.pack(fill="both", expand=True)
        self.tabelle = ttk.Treeview(mitte, columns=[s[0] for s in SPALTEN], show="headings")
        for schluessel, titel, breite in SPALTEN:
            self.tabelle.heading(schluessel, text=titel, command=lambda s=schluessel: self._sortieren(s))
            self.tabelle.column(schluessel, width=breite, anchor="w", stretch=schluessel in ("datei", "hinweis"))
        for status, farbe in FARBEN.items():
            self.tabelle.tag_configure(status, background=farbe)
        sy = ttk.Scrollbar(mitte, orient="vertical", command=self.tabelle.yview)
        sx = ttk.Scrollbar(mitte, orient="horizontal", command=self.tabelle.xview)
        self.tabelle.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tabelle.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        mitte.rowconfigure(0, weight=1)
        mitte.columnconfigure(0, weight=1)
        self.tabelle.bind("<Double-1>", self._ordner_oeffnen)

        # Ladebalken, Prozent, Status
        unten = ttk.Frame(self, padding=(12, 6, 12, 12))
        unten.pack(fill="x")
        unten.columnconfigure(0, weight=1)
        self.balken = ttk.Progressbar(unten, mode="determinate", maximum=100)
        self.balken.grid(row=0, column=0, sticky="ew", ipady=4)
        self.lbl_prozent = ttk.Label(unten, text="0 %", width=6, anchor="e", style="Prozent.TLabel")
        self.lbl_prozent.grid(row=0, column=1, padx=(8, 0))
        self.var_info = tk.StringVar(value='Ordner auswählen und auf "Vergleichen" klicken. '
                                           "Doppelklick auf eine Zeile öffnet den Ordner der Datei.")
        ttk.Label(unten, textvariable=self.var_info).grid(row=1, column=0, sticky="w", pady=(6, 0))
        speichern = ttk.Frame(unten)
        speichern.grid(row=1, column=1, sticky="e", pady=(6, 0))
        ttk.Label(speichern, text="Format:").pack(side="left")
        namen = [name for name, _ in export.FORMATE]
        vorgabe = next((n for n, e in export.FORMATE if e == self.einst.exportformat), namen[0])
        self.var_format = tk.StringVar(value=vorgabe)
        ttk.Combobox(speichern, textvariable=self.var_format, values=namen, state="readonly", width=32
                     ).pack(side="left", padx=6)
        self.btn_speichern = ttk.Button(speichern, text="Liste speichern...", command=self.liste_speichern,
                                  state="disabled")
        self.btn_speichern.pack(side="left")

    # ------------------------------------------------------------- Vergleich
    def _ordner_waehlen(self, var: tk.StringVar) -> None:
        start = var.get() if os.path.isdir(var.get()) else None
        ordner = filedialog.askdirectory(parent=self, initialdir=start, title="Ordner auswählen")
        if ordner:
            var.set(os.path.normpath(ordner))

    def _einstellungen_merken(self) -> None:
        self.einst.mein_ordner = self.var_mein.get().strip()
        self.einst.pool_ordner = self.var_pool.get().strip()
        self.einst.endungen = self.var_endungen.get().strip() or "*"
        self.einst.unterordner = self.var_unter.get()
        self.einst.nur_abweichungen = self.var_nur_abw.get()
        self.einst.auto_update = self.var_auto_update.get()
        self.einst.exportformat = self._gewaehltes_format()
        self.einst.speichern()

    def starten(self) -> None:
        if self.arbeiter and self.arbeiter.is_alive():
            return
        mein, pool = self.var_mein.get().strip(), self.var_pool.get().strip()
        if not os.path.isdir(mein):
            messagebox.showwarning(APP_NAME, 'Bitte einen gültigen Ordner für "Mein Ordner" auswählen.', parent=self)
            return
        if not os.path.isdir(pool):
            messagebox.showwarning(APP_NAME, "Bitte einen gültigen Pool-Ordner auswählen.", parent=self)
            return
        self._einstellungen_merken()

        self.abbruch.clear()
        self.ergebnisse = []
        self.tabelle.delete(*self.tabelle.get_children())
        self.btn_start.configure(state="disabled")
        self.btn_abbrechen.configure(state="normal")
        self.btn_speichern.configure(state="disabled")
        self.configure(cursor="watch")

        self.letzte_ordner = (mein, pool)
        muster = core.endungen_aus_text(self.var_endungen.get())
        rekursiv = self.var_unter.get()
        self.arbeiter = threading.Thread(target=self._arbeit, args=(mein, pool, muster, rekursiv), daemon=True)
        self.arbeiter.start()

    def _arbeit(self, mein: str, pool: str, muster: list[str], rekursiv: bool) -> None:
        try:
            ergebnis = core.vergleiche(
                mein, pool, muster, rekursiv,
                fortschritt=lambda a, g, t: self.nachrichten.put(("fortschritt", a, g, t)),
                abbruch=self.abbruch.is_set,
            )
            self.nachrichten.put(("fertig", ergebnis))
        except core.Abgebrochen:
            self.nachrichten.put(("abgebrochen",))
        except Exception as e:  # noqa: BLE001 – jeder Fehler soll im Fenster sichtbar werden
            log.exception("Vergleich fehlgeschlagen")
            self.nachrichten.put(("fehler", str(e)))

    def abbrechen(self) -> None:
        self.abbruch.set()
        self.var_info.set("Breche ab ...")

    def _nachrichten_abholen(self) -> None:
        letzte_fortschritt = None
        try:
            while True:
                n = self.nachrichten.get_nowait()
                if n[0] == "fortschritt":
                    letzte_fortschritt = n   # nur die neueste anzeigen, spart Zeit
                else:
                    if letzte_fortschritt:
                        self._fortschritt(*letzte_fortschritt[1:])
                        letzte_fortschritt = None
                    self._nachricht(n)
        except queue.Empty:
            pass
        if letzte_fortschritt:
            self._fortschritt(*letzte_fortschritt[1:])
        self.after(80, self._nachrichten_abholen)

    def _fortschritt(self, aktuell: int, gesamt: int, text: str) -> None:
        if gesamt <= 0:
            if str(self.balken["mode"]) != "indeterminate":
                self.balken.configure(mode="indeterminate")
                self.balken.start(15)
            self.lbl_prozent.configure(text="...")
        else:
            if str(self.balken["mode"]) != "determinate":
                self.balken.stop()
                self.balken.configure(mode="determinate")
            prozent = int(100 * aktuell / gesamt)
            self.balken["value"] = prozent
            self.lbl_prozent.configure(text=f"{prozent} %")
        self.var_info.set(text)

    def _nachricht(self, n: tuple) -> None:
        art = n[0]
        if art in ("fertig", "abgebrochen", "fehler"):
            self.balken.stop()
            self.balken.configure(mode="determinate")
            self.btn_start.configure(state="normal")
            self.btn_abbrechen.configure(state="disabled")
            self.configure(cursor="")
        if art == "fertig":
            self.ergebnisse = n[1]
            self.balken["value"] = 100
            self.lbl_prozent.configure(text="100 %")
            self._tabelle_fuellen()
            anzahl = len(self.ergebnisse)
            gleich = sum(e.status == core.GLEICH for e in self.ergebnisse)
            neuer = sum(e.status == core.POOL_NEUER for e in self.ergebnisse)
            text = f"{gleich} von {anzahl} Dateien haben den gleichen Datumsstand."
            if neuer:
                text += f"  {neuer} Datei(en) sind im Pool neuer."
            self.var_info.set(text)
            self.btn_speichern.configure(state="normal" if anzahl else "disabled")
        elif art == "abgebrochen":
            self.balken["value"] = 0
            self.lbl_prozent.configure(text="0 %")
            self.var_info.set("Vergleich abgebrochen.")
        elif art == "fehler":
            self.var_info.set("Fehler beim Vergleich.")
            messagebox.showerror(APP_NAME, f"Fehler: {n[1]}", parent=self)

    # ---------------------------------------------------------------- Tabelle
    def _tabelle_fuellen(self) -> None:
        self.tabelle.delete(*self.tabelle.get_children())
        schluessel, rueckwaerts = self.sortierung
        zeilen = sorted(self.ergebnisse, key=lambda e: (str(getattr(e, schluessel)).lower(), e.datei.lower()),
                        reverse=rueckwaerts)
        for i, e in enumerate(zeilen):
            if self.var_nur_abw.get() and e.status == core.GLEICH:
                continue
            self.tabelle.insert("", "end", iid=str(i), tags=(e.status,),
                                values=(e.datei, e.mein_datum, e.pool_datum, e.status, e.hinweis))
        self._zeilen = zeilen

    def _sortieren(self, schluessel: str) -> None:
        alt, rueckwaerts = self.sortierung
        self.sortierung = (schluessel, not rueckwaerts if alt == schluessel else False)
        self._tabelle_fuellen()

    def _ordner_oeffnen(self, _event: tk.Event) -> None:
        auswahl = self.tabelle.focus()
        if not auswahl or os.name != "nt":
            return
        pfad = self._zeilen[int(auswahl)].pfad
        try:
            import subprocess
            subprocess.Popen(["explorer", "/select,", pfad])
        except OSError:
            pass

    def liste_speichern(self) -> None:
        if not self.ergebnisse:
            messagebox.showinfo(APP_NAME, "Es gibt noch kein Ergebnis zum Speichern.", parent=self)
            return
        # Gewähltes Format zuerst, damit es im Dialog vorausgewählt ist
        gewaehlt = self._gewaehltes_format()
        formate = [f for f in export.FORMATE if f[1] == gewaehlt] + [f for f in export.FORMATE if f[1] != gewaehlt]
        typ = tk.StringVar(value=formate[0][0])
        pfad = filedialog.asksaveasfilename(
            parent=self, title="Ergebnis speichern", defaultextension=gewaehlt, typevariable=typ,
            filetypes=[(name, "*" + endung) for name, endung in formate],
            initialfile=f"PoolCheck_{dt.date.today():%Y-%m-%d}{gewaehlt}")
        if not pfad:
            return
        endung = os.path.splitext(pfad)[1].lower()
        if endung not in export.ENDUNGEN:
            endung = next((e for n, e in export.FORMATE if n == typ.get()), gewaehlt)
            pfad += endung
        self.var_format.set(next(n for n, e in export.FORMATE if e == endung))
        self._einstellungen_merken()
        try:
            export.exportiere(self.ergebnisse, pfad, *self.letzte_ordner)
        except PermissionError:
            messagebox.showerror(APP_NAME, "Speichern fehlgeschlagen: Die Datei ist vermutlich noch in einem "
                                 "anderen Programm (z. B. Excel) geöffnet. Bitte dort schließen und erneut "
                                 "versuchen.", parent=self)
            return
        except (OSError, export.UnbekanntesFormat) as e:
            messagebox.showerror(APP_NAME, f"Speichern fehlgeschlagen:\n{e}", parent=self)
            return
        if messagebox.askyesno(APP_NAME, f"Gespeichert:\n{pfad}\n\nJetzt öffnen?", parent=self) \
                and os.name == "nt":
            try:
                os.startfile(pfad)  # type: ignore[attr-defined]
            except OSError:
                pass

    def _gewaehltes_format(self) -> str:
        return next((e for n, e in export.FORMATE if n == self.var_format.get()), export.ENDUNGEN[0])

    # ---------------------------------------------------------------- Update
    def update_suchen(self, still: bool) -> None:
        def pruefen() -> None:
            try:
                info = updater.pruefe_update(__version__, GITHUB_REPO)
                self.after(0, lambda: self._update_gefunden(info, still))
            except updater.UpdateFehler as e:
                log.info("Update-Prüfung: %s", e)
                if not still:
                    self.after(0, lambda: messagebox.showwarning(APP_NAME, str(e), parent=self))
        threading.Thread(target=pruefen, daemon=True).start()

    def _update_gefunden(self, info: Optional[updater.UpdateInfo], still: bool) -> None:
        if info is None:
            if not still:
                messagebox.showinfo(APP_NAME, f"Du hast die neueste Version ({__version__}).", parent=self)
            return
        notizen = info.notizen[:800] + ("..." if len(info.notizen) > 800 else "")
        frage = (f"Version {info.version} ist verfügbar (installiert: {__version__}).\n\n"
                 + (f"Neu:\n{notizen}\n\n" if notizen else "")
                 + "Jetzt herunterladen und installieren?\nDas Programm wird dafür kurz geschlossen.")
        if not messagebox.askyesno(f"{APP_NAME}: Update", frage, parent=self):
            return
        if not ist_kompiliert():
            messagebox.showinfo(APP_NAME, "Du startest das Programm aus dem Quellcode. Updates installieren "
                                "geht nur in der installierten Version.\nDie Release-Seite wird geöffnet.",
                                parent=self)
            if info.seite:
                webbrowser.open(info.seite)
            return
        UpdateDialog(self, info)

    def _ueber(self) -> None:
        messagebox.showinfo(
            f"Über {APP_NAME}",
            f"{APP_NAME} {__version__}\n\nVergleicht das Datum im Kopf-/Fußbereich von "
            f"Interleaf-/QuickSilver-Dateien mit den gleichnamigen Dateien im Pool.\n\n"
            f"GitHub: {GITHUB_REPO}\nProtokoll: {os.path.join(daten_ordner(), 'protokoll.log')}",
            parent=self)

    def _beenden(self) -> None:
        self.abbruch.set()
        self._einstellungen_merken()
        self.destroy()

    def report_callback_exception(self, exc, val, tb) -> None:  # type: ignore[override]
        log.error("Unerwarteter Fehler:\n%s", "".join(traceback.format_exception(exc, val, tb)))
        messagebox.showerror(APP_NAME, f"Unerwarteter Fehler: {val}\n\nDetails stehen im Protokoll.", parent=self)


class UpdateDialog(tk.Toplevel):
    """Zeigt den Download-Fortschritt und startet danach das Setup."""

    def __init__(self, app: App, info: updater.UpdateInfo) -> None:
        super().__init__(app)
        self.app, self.info = app, info
        self.title("Update wird heruntergeladen")
        self.resizable(False, False)
        self.transient(app)
        self.grab_set()
        self.abbruch = threading.Event()
        rahmen = ttk.Frame(self, padding=16)
        rahmen.pack(fill="both")
        ttk.Label(rahmen, text=f"Lade Version {info.version} herunter ...").pack(anchor="w")
        self.balken = ttk.Progressbar(rahmen, length=360, maximum=100)
        self.balken.pack(pady=8)
        self.var_text = tk.StringVar(value="0 %")
        ttk.Label(rahmen, textvariable=self.var_text).pack(anchor="w")
        ttk.Button(rahmen, text="Abbrechen", command=self.abbruch.set).pack(anchor="e", pady=(8, 0))
        self.protocol("WM_DELETE_WINDOW", self.abbruch.set)
        threading.Thread(target=self._laden, daemon=True).start()

    def _laden(self) -> None:
        def fortschritt(geladen: int, gesamt: int) -> None:
            self.after(0, self._anzeigen, geladen, gesamt)
        try:
            pfad = updater.lade_herunter(self.info, fortschritt, self.abbruch.is_set)
            self.after(0, self._installieren, pfad)
        except updater.UpdateFehler as e:
            self.after(0, self._fehler, str(e))

    def _anzeigen(self, geladen: int, gesamt: int) -> None:
        if gesamt:
            prozent = int(100 * geladen / gesamt)
            self.balken["value"] = prozent
            self.var_text.set(f"{prozent} %  ({geladen / 1048576:.1f} von {gesamt / 1048576:.1f} MB)")
        else:
            self.var_text.set(f"{geladen / 1048576:.1f} MB")

    def _installieren(self, pfad: str) -> None:
        try:
            updater.starte_installation(pfad)
        except (updater.UpdateFehler, OSError) as e:
            self._fehler(str(e))
            return
        self.app._beenden()

    def _fehler(self, text: str) -> None:
        self.grab_release()
        self.destroy()
        if "abgebrochen" not in text:
            messagebox.showerror(APP_NAME, text, parent=self.app)


def _protokoll_einrichten() -> None:
    logging.basicConfig(
        filename=os.path.join(daten_ordner(), "protokoll.log"),
        level=logging.INFO, encoding="utf-8",
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def main() -> None:
    _protokoll_einrichten()
    log.info("Start %s %s", APP_NAME, __version__)
    App().mainloop()
