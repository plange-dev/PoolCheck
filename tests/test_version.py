from tools.version import naechste_version


def test_fortlaufend():
    assert naechste_version("1.0.0") == "1.0.1"
    assert naechste_version("1.0.8") == "1.0.9"


def test_umspringen_statt_zehn():
    assert naechste_version("1.0.9") == "1.1.0"
    assert naechste_version("1.4.9") == "1.5.0"
    assert naechste_version("1.9.9") == "2.0.0"
