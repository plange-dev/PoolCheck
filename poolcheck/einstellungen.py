"""Speichert die zuletzt benutzten Ordner und Optionen in %APPDATA%\\PoolCheck."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields

from . import APP_NAME


def daten_ordner() -> str:
    basis = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    ordner = os.path.join(basis, APP_NAME)
    os.makedirs(ordner, exist_ok=True)
    return ordner


@dataclass
class Einstellungen:
    mein_ordner: str = ""
    pool_ordner: str = ""
    endungen: str = "*.ildoc"
    unterordner: bool = True
    nur_abweichungen: bool = False
    auto_update: bool = True
    exportformat: str = ".xlsx"

    @classmethod
    def laden(cls) -> "Einstellungen":
        try:
            with open(os.path.join(daten_ordner(), "einstellungen.json"), encoding="utf-8") as f:
                roh = json.load(f)
        except (OSError, ValueError):
            return cls()
        bekannt = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in roh.items() if k in bekannt})

    def speichern(self) -> None:
        try:
            with open(os.path.join(daten_ordner(), "einstellungen.json"), "w", encoding="utf-8") as f:
                json.dump(asdict(self), f, indent=2, ensure_ascii=False)
        except OSError:
            pass
