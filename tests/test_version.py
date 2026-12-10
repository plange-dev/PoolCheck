from tools.version import naechste_version, nightly_version, release_version


def test_fortlaufend():
    assert naechste_version("1.0.0") == "1.0.1"
    assert naechste_version("1.0.8") == "1.0.9"


def test_umspringen_statt_zehn():
    assert naechste_version("1.0.9") == "1.1.0"
    assert naechste_version("1.4.9") == "1.5.0"
    assert naechste_version("1.9.9") == "2.0.0"


def test_release_nach_hoechstem_tag():
    assert release_version("1.0.0", []) == "1.0.0"                       # erstes Release
    assert release_version("1.0.0", ["1.0.0"]) == "1.0.1"
    assert release_version("1.0.0", ["1.0.0", "1.0.1"]) == "1.0.2"        # Datei bleibt auf main alt
    assert release_version("1.0.0", ["1.0.9", "1.0.0"]) == "1.1.0"
    assert release_version("2.0.0", ["1.0.3"]) == "2.0.0"                 # bewusst höher gesetzt


def test_nightly_eine_nummer_hoeher_als_release():
    assert nightly_version("1.0.0", ["1.0.0"]) == "1.0.1"
    assert nightly_version("1.0.1", ["1.0.0", "1.0.1"]) == "1.0.2"        # nach Release weiterzählen
    assert nightly_version("1.0.0", ["1.0.9"]) == "1.1.0"
    assert nightly_version("2.0.0", ["1.0.3"]) == "2.0.0"                 # bewusst höher: bleibt
    assert nightly_version("1.0.0", []) == "1.0.1"
