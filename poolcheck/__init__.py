"""PoolCheck: vergleicht den Datumsstand von Interleaf-/QuickSilver-Dateien
zwischen einem eigenen Ordner und einem Pool-Ordner."""

# Einzige Stelle für die Versionsnummer. Vor jedem Release erhöhen
# und denselben Wert als Git-Tag verwenden (z. B. v1.0.0).
__version__ = "1.0.4"

# Kanal: "stable" (Zweig main, normale Releases) oder "nightly" (Zweig nightly, Pre-Releases).
# Beim Bauen schreibt build.bat beides in _build_info.py (nicht im Repository).
KANAL = "stable"
try:
    from ._build_info import KANAL, VERSION as __version__  # type: ignore[no-redef]  # noqa: F401
except ImportError:
    pass

APP_NAME = "PoolCheck Nightly" if KANAL == "nightly" else "PoolCheck"
AUTOR = "plange-dev"

# GitHub-Repository im Format "besitzer/name". Hieraus holt die Update-Funktion
# die neueste Version (muss zu MyAppURL in installer/PoolCheck.iss passen).
GITHUB_REPO = "plange-dev/PoolCheck"


def ist_kompiliert() -> bool:
    """True, wenn das Programm als von Nuitka gebaute .exe läuft."""
    return "__compiled__" in globals()
