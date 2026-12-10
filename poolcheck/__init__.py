"""PoolCheck: vergleicht den Datumsstand von Interleaf-/QuickSilver-Dateien
zwischen einem eigenen Ordner und einem Pool-Ordner."""

# Einzige Stelle für die Versionsnummer. Vor jedem Release erhöhen
# und denselben Wert als Git-Tag verwenden (z. B. v1.0.0).
__version__ = "1.0.0"

APP_NAME = "PoolCheck"
AUTOR = "plange-dev"

# GitHub-Repository im Format "besitzer/name". Hieraus holt die Update-Funktion
# die neueste Version (muss zu MyAppURL in installer/PoolCheck.iss passen).
GITHUB_REPO = "plange-dev/PoolCheck"


def ist_kompiliert() -> bool:
    """True, wenn das Programm als von Nuitka gebaute .exe läuft."""
    return "__compiled__" in globals()
