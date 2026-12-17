"""Fenster (tkinter) für den PoolCheck."""
from __future__ import annotations

import datetime as dt
import logging
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
import webbrowser
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from . import APP_NAME, AUTOR, GITHUB_REPO, KANAL, __version__, core, export, ist_kompiliert, kombinieren, updater
from .einstellungen import Einstellungen, daten_ordner

log = logging.getLogger(__name__)

FARBEN = {
    core.GLEICH: "#d4edda",
    core.POOL_NEUER: "#f8d7da",
    core.MEINE_NEUER: "#fff3cd",
    core.NICHT_IM_POOL: "#e9ecef",
    core.KEIN_DATUM: "#e9ecef",
    core.NUR_ALT: "#e2d9f3",
    core.NUR_ARCHIV: "#ead9c6",
}
SPALTEN = [
    ("datei", "Datei", 260),
    ("mein_datum", "Mein Datum", 90),
    ("pool_datum", "Pool-Datum", 90),
    ("status", "Status", 130),
    ("hinweis", "Hinweis", 380),
    ("quelle", "Quelle", 180),      # nur bei kombinierten Listen sichtbar
]
NORMALE_SPALTEN = [s[0] for s in SPALTEN if s[0] != "quelle"]

# Status-Kacheln über der Tabelle: (Filter, Beschriftung, Farbe). Klick zeigt nur diese Dateien.
ALLE, ABWEICHUNGEN, ALT, ARCHIV = "alle", "abweichungen", "_alt", "archiv"
KACHELN = [
    (ALLE, "Alle", "#ffffff"),
    (ABWEICHUNGEN, "Abweichungen", "#dfe7f1"),
    (core.POOL_NEUER, core.POOL_NEUER, "#f8d7da"),
    (core.MEINE_NEUER, core.MEINE_NEUER, "#fff3cd"),
    (core.NICHT_IM_POOL, core.NICHT_IM_POOL, "#e9ecef"),
    (core.KEIN_DATUM, core.KEIN_DATUM, "#e9ecef"),
    (core.GLEICH, core.GLEICH, "#d4edda"),
    (ALT, "_ALT", "#e2d9f3"),
    (ARCHIV, "Archiv", "#ead9c6"),   # Dateien in "Archivierte Aufträge" (eine Zeile je Datei)   # Dateien, die im Pool in einem _ALT-Ordner liegen (eine Zeile je Datei)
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
        self.geometry("1000x800")
        self.minsize(760, 560)
        icon = _ressource("icon.ico")
        if icon and os.name == "nt":
            try:
                self.iconbitmap(icon)
            except tk.TclError:
                pass

        self.einst = Einstellungen.laden()
        self.ergebnisse: list[core.Ergebnis] = []
        self._zeilen: list[core.Ergebnis] = []
        self.letzte_ordner: tuple[str, list[str]] = ("", [])
        # Ausgeschlossene Dateien (nur bis zum Schließen des Programms)
        self.ausgeschlossen: set[str] = set()
        self.letzte_anzahl_ausgeschlossen = 0
        # Namen der Listen, wenn die Tabelle aus mehreren gespeicherten Listen kombiniert wurde
        self.kombi_quellen: Optional[list[str]] = None
        self.filter = ALLE   # welche Kachel ausgewählt ist
        self.letzte_dauer: Optional[float] = None   # Dauer des letzten Vergleichs in Sekunden
        self.letzter_auftrag: Optional[str] = None  # Name der .ildrw-Datei im eigenen Ordner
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
        datei.add_command(label="Listen-Ordner kombinieren...", command=self.ordner_kombinieren)
        datei.add_command(label="Einzelne Listen kombinieren...", command=self.listen_kombinieren)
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
        ttk.Label(oben, text="Mein Ordner:").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(oben, textvariable=self.var_mein).grid(row=0, column=1, sticky="ew", padx=6, pady=3)
        ttk.Button(oben, text="Durchsuchen...", command=lambda: self._ordner_waehlen(self.var_mein)
                   ).grid(row=0, column=2, sticky="ew", pady=3)

        # Pool-Ordner: mehrere gezielte Ordner statt eines großen Oberordners
        ttk.Label(oben, text="Pool-Ordner:").grid(row=1, column=0, sticky="nw", pady=(6, 3))
        liste = ttk.Frame(oben)
        liste.grid(row=1, column=1, sticky="ew", padx=6, pady=3)
        liste.columnconfigure(0, weight=1)
        self.pool_liste = tk.Listbox(liste, height=4, selectmode="extended", activestyle="none",
                                     exportselection=False)
        self.pool_liste.grid(row=0, column=0, sticky="ew")
        pool_scroll = ttk.Scrollbar(liste, orient="vertical", command=self.pool_liste.yview)
        pool_scroll.grid(row=0, column=1, sticky="ns")
        self.pool_liste.configure(yscrollcommand=pool_scroll.set)
        for ordner in self.einst.pool_ordner:
            self.pool_liste.insert("end", ordner)
        self.pool_liste.bind("<Delete>", lambda _e: self._pool_entfernen())
        self.lbl_pool_info = ttk.Label(liste, foreground="#666")
        self.lbl_pool_info.grid(row=1, column=0, sticky="w")
        self._pool_info()

        knoepfe = ttk.Frame(oben)
        knoepfe.grid(row=1, column=2, sticky="new", pady=3)
        for text, befehl in [("Hinzufügen...", self._pool_hinzufuegen),
                             ("Entfernen", self._pool_entfernen), ("Nach oben", lambda: self._pool_verschieben(-1)),
                             ("Nach unten", lambda: self._pool_verschieben(1))]:
            ttk.Button(knoepfe, text=text, command=befehl).pack(fill="x", pady=(0, 2))

        auswahl = self.zeile_auswahl = ttk.Frame(oben)
        auswahl.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        ttk.Button(auswahl, text="Dateien auswählen...", command=self._dateien_auswaehlen).pack(side="left")
        self.lbl_ausgeschlossen = ttk.Label(auswahl)
        self.lbl_ausgeschlossen.pack(side="left", padx=8)
        self.btn_einschliessen = ttk.Button(auswahl, text="Alle wieder einschließen",
                                            command=self._alle_einschliessen)
        self._ausschluss_info()

        optionen = ttk.Frame(oben)
        optionen.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Label(optionen, text="Dateiendungen:").pack(side="left")
        self.var_endungen = tk.StringVar(value=self.einst.endungen)
        ttk.Entry(optionen, textvariable=self.var_endungen, width=22).pack(side="left", padx=6)
        ttk.Label(optionen, text="(z. B. *.ildoc;*.doc, * = alle)", foreground="#666").pack(side="left")

        self.var_unter = tk.BooleanVar(value=self.einst.unterordner)
        ttk.Checkbutton(optionen, text="Unterordner einbeziehen", variable=self.var_unter
                        ).pack(side="left", padx=(18, 0))

        self.btn_abbrechen = ttk.Button(self.zeile_auswahl, text="Abbrechen", command=self.abbrechen,
                                        state="disabled")
        self.btn_abbrechen.pack(side="right")
        self.btn_start = ttk.Button(self.zeile_auswahl, text="Vergleichen", style="Start.TButton",
                                    command=self.starten)
        self.btn_start.pack(side="right", padx=6)

        self.bind("<Return>", lambda _e: self.starten())

        # Tabelle
        # Status-Kacheln: Anzahl je Status, Klick filtert die Tabelle
        kacheln = tk.Frame(self, padx=12)
        kacheln.pack(fill="x", pady=(4, 0))
        self.kacheln: dict[str, tk.Label] = {}
        for schluessel, text, farbe in KACHELN:
            kachel = tk.Label(kacheln, text=f"{text}\n0", bg=farbe, fg="#222", justify="center",
                              font=("Segoe UI", 9), padx=10, pady=4, relief="groove", bd=1, cursor="hand2",
                              highlightthickness=2, highlightbackground=farbe, highlightcolor=farbe)
            kachel.pack(side="left", padx=(0, 6), fill="y")
            kachel.bind("<Button-1>", lambda _e, k=schluessel: self._filter_setzen(k))
            self.kacheln[schluessel] = kachel
        self._kacheln_zeigen()

        mitte = ttk.Frame(self, padding=(12, 6))
        mitte.pack(fill="both", expand=True)
        self.tabelle = ttk.Treeview(mitte, columns=[s[0] for s in SPALTEN], show="headings")
        for schluessel, titel, breite in SPALTEN:
            self.tabelle.heading(schluessel, text=titel, command=lambda s=schluessel: self._sortieren(s))
            self.tabelle.column(schluessel, width=breite, anchor="w", stretch=schluessel in ("datei", "hinweis"))
        self.tabelle.configure(displaycolumns=NORMALE_SPALTEN)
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
        self.kontext = tk.Menu(self, tearoff=False)
        self.tabelle.bind("<Button-3>", self._kontextmenue)
        self.tabelle.bind("<Delete>", lambda _e: self._zeilen_ausschliessen())

        # Ladebalken, Prozent, Status
        unten = ttk.Frame(self, padding=(12, 6, 12, 12))
        unten.pack(fill="x")
        unten.columnconfigure(0, weight=1)
        balken_zeile = ttk.Frame(unten)
        balken_zeile.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.balken = ttk.Progressbar(balken_zeile, mode="determinate", maximum=100)
        self.balken.pack(side="left", fill="x", expand=True, ipady=4)
        self.lbl_prozent = ttk.Label(balken_zeile, text="0 %", width=6, anchor="e", style="Prozent.TLabel")
        self.lbl_prozent.pack(side="left", padx=(8, 0))
        self.var_info = tk.StringVar(value="Ordner auswählen und auf „Vergleichen“ klicken.")
        # width=1: Der Text bekommt nur den freien Platz und wird notfalls abgeschnitten,
        # statt in „Format:“ hineinzulaufen.
        ttk.Label(unten, textvariable=self.var_info, width=1).grid(row=1, column=0, columnspan=2, sticky="ew",
                                                                   pady=(6, 0))
        speichern = ttk.Frame(unten)
        speichern.grid(row=2, column=0, columnspan=2, sticky="e", pady=(6, 0))
        # Listen laden/kombinieren und speichern liegen nebeneinander
        kombi = ttk.Menubutton(speichern, text="Listen kombinieren")
        kombi_menue = tk.Menu(kombi, tearoff=False)
        kombi_menue.add_command(label="Ganzen Ordner mit Listen...", command=self.ordner_kombinieren)
        kombi_menue.add_command(label="Einzelne Listen auswählen...", command=self.listen_kombinieren)
        kombi["menu"] = kombi_menue
        kombi.pack(side="left", padx=(0, 16))
        ttk.Label(speichern, text="Format:").pack(side="left")
        namen = [name for name, _ in export.FORMATE]
        vorgabe = next((n for n, e in export.FORMATE if e == self.einst.exportformat), namen[0])
        self.var_format = tk.StringVar(value=vorgabe)
        ttk.Combobox(speichern, textvariable=self.var_format, values=namen, state="readonly", width=26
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

    # ------------------------------------------------------------ Pool-Ordner
    def _pool_ordner(self) -> list[str]:
        return [str(p) for p in self.pool_liste.get(0, "end")]

    def _pool_info(self) -> None:
        anzahl = self.pool_liste.size()
        text = ("Noch kein Pool-Ordner. Mit „Hinzufügen...“ gezielt die Ordner wählen, die durchsucht werden sollen."
                if anzahl == 0 else
                f"{anzahl} Ordner. Liegt eine Datei in mehreren, zählt der obere Ordner.")
        self.lbl_pool_info.configure(text=text)

    def _pool_aufnehmen(self, pfade: list[str]) -> None:
        vorhanden = {os.path.normcase(p) for p in self._pool_ordner()}
        for pfad in pfade:
            pfad = os.path.normpath(pfad.strip().strip('"'))
            if pfad and pfad != "." and os.path.normcase(pfad) not in vorhanden:
                self.pool_liste.insert("end", pfad)
                vorhanden.add(os.path.normcase(pfad))
        self._pool_info()

    def _pool_hinzufuegen(self) -> None:
        letzte = self._pool_ordner()
        start = os.path.dirname(letzte[-1]) if letzte and os.path.isdir(os.path.dirname(letzte[-1])) else None
        ordner = filedialog.askdirectory(parent=self, initialdir=start, title="Pool-Ordner hinzufügen")
        if ordner:
            self._pool_aufnehmen([ordner])

    def _pool_entfernen(self) -> None:
        for index in reversed(self.pool_liste.curselection()):
            self.pool_liste.delete(index)
        self._pool_info()

    def _pool_verschieben(self, richtung: int) -> None:
        auswahl = list(self.pool_liste.curselection())
        if not auswahl:
            return
        if (richtung < 0 and auswahl[0] == 0) or (richtung > 0 and auswahl[-1] == self.pool_liste.size() - 1):
            return
        for index in (auswahl if richtung < 0 else reversed(auswahl)):
            text = self.pool_liste.get(index)
            self.pool_liste.delete(index)
            self.pool_liste.insert(index + richtung, text)
        self.pool_liste.selection_clear(0, "end")
        for index in auswahl:
            self.pool_liste.selection_set(index + richtung)

    def _einstellungen_merken(self) -> None:
        self.einst.mein_ordner = self.var_mein.get().strip()
        self.einst.pool_ordner = self._pool_ordner()
        self.einst.endungen = self.var_endungen.get().strip() or "*"
        self.einst.unterordner = self.var_unter.get()
        self.einst.auto_update = self.var_auto_update.get()
        self.einst.exportformat = self._gewaehltes_format()
        self.einst.speichern()

    def starten(self) -> None:
        if self.arbeiter and self.arbeiter.is_alive():
            return
        mein, pool = self.var_mein.get().strip(), self._pool_ordner()
        if not os.path.isdir(mein):
            messagebox.showwarning(APP_NAME, 'Bitte einen gültigen Ordner für "Mein Ordner" auswählen.', parent=self)
            return
        if not pool:
            messagebox.showwarning(APP_NAME, "Bitte mindestens einen Pool-Ordner hinzufügen.", parent=self)
            return
        fehlend = [p for p in pool if not os.path.isdir(p)]
        if fehlend:
            messagebox.showwarning(APP_NAME, "Diese Pool-Ordner gibt es nicht oder sie sind nicht erreichbar:\n\n"
                                   + "\n".join(fehlend), parent=self)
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
        self.kombi_quellen = None
        self.letzte_dauer = None
        self.letzter_auftrag = None
        self.filter = ALLE
        self.letzte_anzahl_ausgeschlossen = len(self.ausgeschlossen)
        muster = core.endungen_aus_text(self.var_endungen.get())
        rekursiv = self.var_unter.get()
        self.arbeiter = threading.Thread(target=self._arbeit, args=(mein, pool, muster, rekursiv), daemon=True)
        self.arbeiter.start()

    def _arbeit(self, mein: str, pool: list[str], muster: list[str], rekursiv: bool) -> None:
        ausschluss = set(self.ausgeschlossen)
        start = time.monotonic()
        try:
            ergebnis = core.vergleiche(
                mein, pool, muster, rekursiv,
                fortschritt=lambda a, g, t: self.nachrichten.put(("fortschritt", a, g, t)),
                abbruch=self.abbruch.is_set,
                ausschliessen=ausschluss,
            )
            dauer = time.monotonic() - start
            auftrag = core.auftrag_finden(mein)
            log.info("Vergleich fertig: %d Dateien in %s", len(ergebnis), core.dauer_text(dauer))
            self.nachrichten.put(("fertig", ergebnis, dauer, auftrag))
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
            self.letzte_dauer = n[2]
            self.letzter_auftrag = n[3]
            self.balken["value"] = 100
            self.lbl_prozent.configure(text="100 %")
            self._tabelle_fuellen()
            nur_alt = sum(e.status == core.NUR_ALT for e in self.ergebnisse)
            nur_archiv = sum(e.status == core.NUR_ARCHIV for e in self.ergebnisse)
            anzahl = len(self.ergebnisse) - nur_alt - nur_archiv
            gleich = sum(e.status == core.GLEICH for e in self.ergebnisse)
            neuer = sum(e.status == core.POOL_NEUER for e in self.ergebnisse)
            text = f"{gleich} von {anzahl} Dateien haben den gleichen Datumsstand."
            if neuer:
                text += f"  {neuer} Datei(en) sind im Pool neuer."
            if nur_alt:
                text += f"  {nur_alt} nur in _ALT (nicht verglichen)."
            if nur_archiv:
                text += f"  {nur_archiv} nur im Archiv (nicht verglichen)."
            text += f"  Dauer: {core.dauer_text(self.letzte_dauer)}."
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
        ist_alt = self.filter == ALT
        ist_archiv = self.filter == ARCHIV
        quelle = (core.alt_zeilen(self.ergebnisse) if ist_alt else
                  core.archiv_zeilen(self.ergebnisse) if ist_archiv else self.ergebnisse)
        zeilen = sorted(quelle, key=lambda e: (str(getattr(e, schluessel)).lower(), e.datei.lower()),
                        reverse=rueckwaerts)
        for i, e in enumerate(zeilen):
            if not self._passt_zum_filter(e):
                continue
            self.tabelle.insert("", "end", iid=str(i), tags=(e.status,),
                                values=(e.datei, e.mein_datum, e.pool_datum, e.status, e.hinweis, e.quelle))
        self.tabelle.heading("hinweis", text="_ALT-Ordner" if ist_alt else
                             "Archiv-Ordner" if ist_archiv else "Hinweis")
        self._zeilen = zeilen
        # Bei kombinierten Listen die Spalte "Quelle" zeigen und "Hinweis" dafür schmaler machen
        self.tabelle.configure(displaycolumns=list(NORMALE_SPALTEN) + (["quelle"] if self.kombi_quellen else []))
        self.tabelle.column("hinweis", width=200 if self.kombi_quellen else 380)
        self._kacheln_zeigen()

    # ------------------------------------------------------- Status-Kacheln
    def _passt_zum_filter(self, e: core.Ergebnis) -> bool:
        if self.filter in (ALT, ARCHIV):
            return True
        if e.status in core.NICHT_VERGLICHEN:      # nur in den Reitern "_ALT" bzw. "Archiv"
            return False
        if self.filter == ALLE:
            return True
        if self.filter == ABWEICHUNGEN:
            return e.status != core.GLEICH
        return e.status == self.filter

    def _filter_setzen(self, schluessel: str) -> None:
        # Nochmal auf die ausgewählte Kachel klicken = wieder alle zeigen
        self.filter = ALLE if (schluessel == self.filter and schluessel != ALLE) else schluessel
        self._tabelle_fuellen()

    def _kacheln_zeigen(self) -> None:
        anzahl = {s: 0 for s, _t, _f in KACHELN}
        anzahl[ALT] = sum(1 for e in self.ergebnisse if e.alt)
        anzahl[ARCHIV] = sum(1 for e in self.ergebnisse if e.archiv)
        for e in self.ergebnisse:
            if e.status in core.NICHT_VERGLICHEN:
                continue
            anzahl[ALLE] += 1
            if e.status != core.GLEICH:
                anzahl[ABWEICHUNGEN] += 1
            if e.status in anzahl:
                anzahl[e.status] += 1
        for schluessel, text, farbe in KACHELN:
            kachel = self.kacheln[schluessel]
            gewaehlt = schluessel == self.filter
            kachel.configure(
                text=f"{text}\n{anzahl[schluessel]}",
                fg="#222" if anzahl[schluessel] or schluessel == ALLE else "#999",
                font=("Segoe UI", 9, "bold") if gewaehlt else ("Segoe UI", 9),
                relief="sunken" if gewaehlt else "groove",
                highlightbackground="#1e5aa0" if gewaehlt else farbe,
                highlightcolor="#1e5aa0" if gewaehlt else farbe,
            )

    def _sortieren(self, schluessel: str) -> None:
        alt, rueckwaerts = self.sortierung
        self.sortierung = (schluessel, not rueckwaerts if alt == schluessel else False)
        self._tabelle_fuellen()

    # ------------------------------------------------------- Ausschließen
    def _ausschluss_info(self) -> None:
        anzahl = len(self.ausgeschlossen)
        if anzahl:
            self.lbl_ausgeschlossen.configure(
                text=f"{anzahl} Datei(en) ausgeschlossen – werden nicht geprüft.", foreground="#a15c00")
            self.btn_einschliessen.pack(side="left")
        else:
            self.lbl_ausgeschlossen.configure(
                text="Alle Dateien werden geprüft. Ausschließen: hier oder per Rechtsklick in der Tabelle.",
                foreground="#666")
            self.btn_einschliessen.pack_forget()

    def _alle_einschliessen(self) -> None:
        self.ausgeschlossen.clear()
        self._ausschluss_info()
        self.var_info.set("Alle Dateien sind wieder eingeschlossen. Zum Prüfen erneut auf „Vergleichen“ klicken.")

    def _dateien_auswaehlen(self) -> None:
        mein = self.var_mein.get().strip()
        if not os.path.isdir(mein):
            messagebox.showwarning(APP_NAME, 'Bitte zuerst einen gültigen Ordner für "Mein Ordner" auswählen.',
                                   parent=self)
            return
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            dateien = core.dateien_finden(mein, self.var_unter.get(),
                                          core.endungen_aus_text(self.var_endungen.get()))
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Ordner kann nicht gelesen werden:\n{e}", parent=self)
            return
        finally:
            self.configure(cursor="")
        if not dateien:
            messagebox.showinfo(APP_NAME, "In deinem Ordner wurden keine passenden Dateien gefunden.", parent=self)
            return
        dialog = DateiAuswahl(self, mein, dateien, self.ausgeschlossen)
        self.wait_window(dialog)
        if dialog.ergebnis is not None:
            # Ausschlüsse aus anderen Ordnern bleiben erhalten
            gezeigt = {core.pfad_schluessel(p) for p in dateien}
            wieder_drin = (self.ausgeschlossen & gezeigt) - dialog.ergebnis
            self.ausgeschlossen = (self.ausgeschlossen - gezeigt) | dialog.ergebnis
            self._ausschluss_info()
            self._ergebnisse_ohne_ausgeschlossene()
            if wieder_drin and self.ergebnisse:
                self.var_info.set(f"{len(wieder_drin)} Datei(en) wieder eingeschlossen. "
                                  "Zum Prüfen erneut auf „Vergleichen“ klicken.")

    def _ergebnisse_ohne_ausgeschlossene(self) -> None:
        """Entfernt ausgeschlossene Dateien aus dem aktuellen Ergebnis (Tabelle und Export)."""
        if not self.ergebnisse:
            return
        vorher = len(self.ergebnisse)
        self.ergebnisse = [e for e in self.ergebnisse if core.pfad_schluessel(e.pfad) not in self.ausgeschlossen]
        if len(self.ergebnisse) != vorher:
            self._tabelle_fuellen()
            self.var_info.set(f"{vorher - len(self.ergebnisse)} Datei(en) ausgeblendet und ausgeschlossen. "
                              f"{len(self.ergebnisse)} Datei(en) in der Liste.")

    def _ausgewaehlte_zeilen(self) -> list[core.Ergebnis]:
        return [self._zeilen[int(i)] for i in self.tabelle.selection()]

    def _kontextmenue(self, event: tk.Event) -> None:
        zeile = self.tabelle.identify_row(event.y)
        if not zeile:
            return
        if zeile not in self.tabelle.selection():
            self.tabelle.selection_set(zeile)
        self.tabelle.focus(zeile)
        anzahl = len(self.tabelle.selection())
        self.kontext.delete(0, "end")
        self.kontext.add_command(label=f"Ausschließen ({anzahl} Datei{'en' if anzahl > 1 else ''})",
                                 command=self._zeilen_ausschliessen)
        self.kontext.add_command(label="Ordner im Explorer öffnen", command=lambda: self._ordner_oeffnen(None))
        try:
            self.kontext.tk_popup(event.x_root, event.y_root)
        finally:
            self.kontext.grab_release()

    def _zeilen_ausschliessen(self) -> None:
        zeilen = self._ausgewaehlte_zeilen()
        if not zeilen:
            return
        self.ausgeschlossen |= {core.pfad_schluessel(e.pfad) for e in zeilen}
        self._ausschluss_info()
        self._ergebnisse_ohne_ausgeschlossene()

    def _ordner_oeffnen(self, _event: Optional[tk.Event]) -> None:
        auswahl = self.tabelle.focus()
        if not auswahl or os.name != "nt":
            return
        pfad = self._zeilen[int(auswahl)].pfad
        if not os.path.exists(pfad):
            messagebox.showinfo(APP_NAME, f"Die Datei ist auf diesem Rechner nicht erreichbar:\n{pfad}",
                                parent=self)
            return
        try:
            import subprocess
            subprocess.Popen(["explorer", "/select,", pfad])
        except OSError:
            pass

    # ------------------------------------------------------ Kombinieren
    def listen_kombinieren(self) -> None:
        """Mehrere gespeicherte Listen laden und zu einer zusammenführen (ohne doppelte Dateien)."""
        if self.arbeiter and self.arbeiter.is_alive():
            return
        pfade = filedialog.askopenfilenames(
            parent=self, title="Listen zum Kombinieren auswählen (mehrere mit Strg oder Umschalt)",
            filetypes=[("PoolCheck-Listen", "*.xlsx *.csv *.ods"), ("Excel-Datei", "*.xlsx"),
                       ("CSV-Datei", "*.csv"), ("OpenDocument-Tabelle", "*.ods")])
        if not pfade:
            return
        self.configure(cursor="watch")
        self.update_idletasks()
        listen, fehler = [], []
        try:
            for pfad in pfade:
                try:
                    listen.append(kombinieren.lese_liste(pfad))
                except kombinieren.ListenFehler as e:
                    fehler.append(str(e))
        finally:
            self.configure(cursor="")
        self._kombi_anzeigen(listen, fehler)

    def ordner_kombinieren(self) -> None:
        """Alle PoolCheck-Listen in einem Ordner kombinieren, ohne sie einzeln anzuklicken."""
        if self.arbeiter and self.arbeiter.is_alive():
            return
        start = self.einst.listen_ordner if os.path.isdir(self.einst.listen_ordner) else None
        ordner = filedialog.askdirectory(parent=self, initialdir=start, title="Ordner mit den Listen auswählen")
        if not ordner:
            return
        self.einst.listen_ordner = os.path.normpath(ordner)
        self.einst.speichern()
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            listen, fehler = kombinieren.listen_im_ordner(ordner)
        except kombinieren.ListenFehler as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)
            return
        finally:
            self.configure(cursor="")
        if not listen:
            messagebox.showinfo(APP_NAME, "In diesem Ordner wurden keine PoolCheck-Listen gefunden "
                                "(.xlsx, .csv, .ods).", parent=self)
            return
        self._kombi_anzeigen(listen, fehler, still=True)

    def _kombi_anzeigen(self, listen: list, fehler: list[str], still: bool = False) -> None:
        """Zeigt das kombinierte Ergebnis. still=True: übersprungene Dateien nur in der Statuszeile nennen."""
        if fehler and not still:
            messagebox.showwarning(APP_NAME, "Diese Listen wurden übersprungen:\n\n" + "\n".join(fehler),
                                   parent=self)
        if not listen:
            return
        for meldung in fehler:
            log.info("Kombinieren, übersprungen: %s", meldung)

        self.ergebnisse = kombinieren.kombiniere(listen)
        self.kombi_quellen = [l.name for l in listen]
        self.letzte_ordner = ("", [])
        self.letzte_anzahl_ausgeschlossen = 0
        self.filter = ABWEICHUNGEN       # übersichtlich: zuerst nur die Unterschiede
        self.letzte_dauer = None         # kombiniert: keine eigene Suche
        self.letzter_auftrag = None
        self.sortierung = ("status", False)
        self._tabelle_fuellen()
        self.balken["value"] = 0
        self.lbl_prozent.configure(text="")
        anzahl = len(self.ergebnisse)
        abw = sum(e.status != core.GLEICH for e in self.ergebnisse)
        text = f"{len(listen)} Listen kombiniert: {anzahl} Dateien, {abw} mit Abweichung."
        if fehler:
            text += f" {len(fehler)} Datei(en) übersprungen."
        self.var_info.set(text)
        self.btn_speichern.configure(state="normal" if anzahl else "disabled")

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
            initialfile=self._dateiname_vorschlag() + gewaehlt)
        if not pfad:
            return
        endung = os.path.splitext(pfad)[1].lower()
        if endung not in export.ENDUNGEN:
            endung = next((e for n, e in export.FORMATE if n == typ.get()), gewaehlt)
            pfad += endung
        self.var_format.set(next(n for n, e in export.FORMATE if e == endung))
        self._einstellungen_merken()
        try:
            export.exportiere(self.ergebnisse, pfad, *self.letzte_ordner,
                              ausgeschlossen=self.letzte_anzahl_ausgeschlossen, quellen=self.kombi_quellen,
                              dauer=self.letzte_dauer, auftrag=self.letzter_auftrag)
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

    def _dateiname_vorschlag(self) -> str:
        """z. B. "13301(M409008061)_PoolCheck_2026-12-15"; ohne .ildrw-Datei "PoolCheck_2026-12-15"."""
        datum = f"{dt.date.today():%Y-%m-%d}"
        if self.letzter_auftrag:
            return core.dateiname_sicher(f"{self.letzter_auftrag}_PoolCheck_{datum}")
        if self.kombi_quellen:
            return f"PoolCheck_kombiniert_{datum}"
        return f"PoolCheck_{datum}"

    def _gewaehltes_format(self) -> str:
        return next((e for n, e in export.FORMATE if n == self.var_format.get()), export.ENDUNGEN[0])

    # ---------------------------------------------------------------- Update
    def update_suchen(self, still: bool) -> None:
        def pruefen() -> None:
            try:
                info = updater.pruefe_update(__version__, GITHUB_REPO, KANAL)
                self.after(0, lambda: self._update_gefunden(info, still))
            except updater.UpdateFehler as e:
                log.info("Update-Prüfung: %s", e)
                text = str(e)   # e existiert nach dem except-Block nicht mehr
                if not still:
                    self.after(0, lambda: messagebox.showwarning(APP_NAME, text, parent=self))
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
            + ("Kanal: Nightly (Testversion, Updates aus dem Zweig nightly)\n\n" if KANAL == "nightly" else "")
            + f"Entwickelt von: {AUTOR}\nGitHub: https://github.com/{GITHUB_REPO}\nProtokoll: {os.path.join(daten_ordner(), 'protokoll.log')}",
            parent=self)

    def _beenden(self) -> None:
        self.abbruch.set()
        self._einstellungen_merken()
        self.destroy()

    def report_callback_exception(self, exc, val, tb) -> None:  # type: ignore[override]
        log.error("Unerwarteter Fehler:\n%s", "".join(traceback.format_exception(exc, val, tb)))
        messagebox.showerror(APP_NAME, f"Unerwarteter Fehler: {val}\n\nDetails stehen im Protokoll.", parent=self)


class DateiAuswahl(tk.Toplevel):
    """Liste aller Dateien mit Häkchen, wie der Filter in Excel. Haken weg = wird nicht geprüft."""

    AN, AUS = "☑", "☐"

    def __init__(self, app: App, basis: str, dateien: list[str], ausgeschlossen: set[str]) -> None:
        super().__init__(app)
        self.title("Dateien auswählen")
        self.geometry("760x560")
        self.minsize(520, 360)
        self.transient(app)
        self.grab_set()
        self.ergebnis: Optional[set[str]] = None

        # schluessel -> [pfad, angehakt, anzeige_name, unterordner]
        self.eintraege: dict[str, list] = {}
        for pfad in sorted(dateien, key=lambda p: os.path.basename(p).lower()):
            schluessel = core.pfad_schluessel(pfad)
            unter = os.path.relpath(os.path.dirname(pfad), basis)
            self.eintraege[schluessel] = [pfad, schluessel not in ausgeschlossen, os.path.basename(pfad),
                                          "" if unter == "." else unter]

        rahmen = ttk.Frame(self, padding=12)
        rahmen.pack(fill="both", expand=True)
        ttk.Label(rahmen, text="Haken entfernen = Datei wird nicht geprüft und nicht angezeigt.\n"
                               "Klick auf eine Zeile oder Leertaste schaltet um. "
                               "„Alle“, „Keine“, „Umkehren“ gelten für die Suchtreffer.").pack(anchor="w")

        suche = ttk.Frame(rahmen)
        suche.pack(fill="x", pady=(8, 4))
        ttk.Label(suche, text="Suchen:").pack(side="left")
        self.var_suche = tk.StringVar()
        eingabe = ttk.Entry(suche, textvariable=self.var_suche)
        eingabe.pack(side="left", fill="x", expand=True, padx=6)
        self.var_suche.trace_add("write", lambda *_: self._fuellen())
        for text, befehl in [("Alle", lambda: self._setzen(True)), ("Keine", lambda: self._setzen(False)),
                             ("Umkehren", lambda: self._setzen(None))]:
            ttk.Button(suche, text=text, command=befehl).pack(side="left", padx=(0, 4))

        liste = ttk.Frame(rahmen)
        liste.pack(fill="both", expand=True)
        self.baum = ttk.Treeview(liste, columns=("haken", "datei", "ordner"), show="headings", selectmode="extended")
        self.baum.heading("haken", text="")
        self.baum.heading("datei", text="Datei")
        self.baum.heading("ordner", text="Unterordner")
        self.baum.column("haken", width=34, stretch=False, anchor="center")
        self.baum.column("datei", width=330)
        self.baum.column("ordner", width=330)
        self.baum.tag_configure("aus", foreground="#999")
        scroll = ttk.Scrollbar(liste, orient="vertical", command=self.baum.yview)
        self.baum.configure(yscrollcommand=scroll.set)
        self.baum.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.baum.bind("<ButtonRelease-1>", self._klick)
        self.baum.bind("<space>", lambda _e: self._umschalten(self.baum.selection()))

        unten = ttk.Frame(rahmen)
        unten.pack(fill="x", pady=(8, 0))
        self.lbl_zaehler = ttk.Label(unten)
        self.lbl_zaehler.pack(side="left")
        ttk.Button(unten, text="Abbrechen", command=self.destroy).pack(side="right")
        ttk.Button(unten, text="OK", command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda _e: self.destroy())

        self._fuellen()
        eingabe.focus_set()

    def _sichtbar(self) -> list[str]:
        suche = self.var_suche.get().strip().lower()
        return [s for s, (_p, _a, name, unter) in self.eintraege.items()
                if not suche or suche in name.lower() or suche in unter.lower()]

    def _fuellen(self) -> None:
        self.baum.delete(*self.baum.get_children())
        for schluessel in self._sichtbar():
            _pfad, an, name, unter = self.eintraege[schluessel]
            self.baum.insert("", "end", iid=schluessel, values=(self.AN if an else self.AUS, name, unter),
                             tags=() if an else ("aus",))
        self._zaehler()

    def _zeile_zeigen(self, schluessel: str) -> None:
        _pfad, an, name, unter = self.eintraege[schluessel]
        if self.baum.exists(schluessel):
            self.baum.item(schluessel, values=(self.AN if an else self.AUS, name, unter),
                           tags=() if an else ("aus",))

    def _zaehler(self) -> None:
        aus = sum(1 for e in self.eintraege.values() if not e[1])
        self.lbl_zaehler.configure(text=f"{len(self.eintraege) - aus} von {len(self.eintraege)} Dateien "
                                        f"werden geprüft, {aus} ausgeschlossen.")

    def _umschalten(self, schluessel_liste) -> None:
        for schluessel in schluessel_liste:
            self.eintraege[schluessel][1] = not self.eintraege[schluessel][1]
            self._zeile_zeigen(schluessel)
        self._zaehler()

    def _klick(self, event: tk.Event) -> None:
        if self.baum.identify_region(event.x, event.y) != "cell":
            return
        zeile = self.baum.identify_row(event.y)
        # Mit Strg/Umschalt wird nur markiert, ein einfacher Klick schaltet um
        if zeile and not (event.state & 0x0005):
            self._umschalten([zeile])

    def _setzen(self, wert: Optional[bool]) -> None:
        """Wirkt nur auf die gerade sichtbaren (gefilterten) Dateien, wie in Excel."""
        for schluessel in self._sichtbar():
            eintrag = self.eintraege[schluessel]
            eintrag[1] = (not eintrag[1]) if wert is None else wert
            self._zeile_zeigen(schluessel)
        self._zaehler()

    def _ok(self) -> None:
        self.ergebnis = {s for s, e in self.eintraege.items() if not e[1]}
        self.destroy()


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
