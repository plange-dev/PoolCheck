"""Update-Kanäle stable und nightly (ohne Netz, GitHub-Antworten nachgebildet)."""
import io
import json

import pytest

from poolcheck import updater

RELEASES = {
    "https://api.github.com/repos/x/y/releases/latest": {
        "tag_name": "v1.0.2", "html_url": "s", "body": "",
        "assets": [{"name": "PoolCheck_Setup_1.0.2.exe", "browser_download_url": "u1", "size": 1}],
    },
    "https://api.github.com/repos/x/y/releases/tags/nightly": {
        "tag_name": "nightly", "html_url": "n", "body": "",
        "assets": [{"name": "PoolCheck-Nightly_Setup_1.0.3.57.exe", "browser_download_url": "u2", "size": 1}],
    },
}


@pytest.fixture(autouse=True)
def github(monkeypatch):
    def urlopen(anfrage, timeout=None):
        return io.BytesIO(json.dumps(RELEASES[anfrage.full_url]).encode())
    monkeypatch.setattr(updater.urllib.request, "urlopen", urlopen)


def test_stable_bekommt_nur_normale_releases():
    info = updater.pruefe_update("1.0.1", "x/y", "stable")
    assert (info.version, info.dateiname) == ("1.0.2", "PoolCheck_Setup_1.0.2.exe")
    assert updater.pruefe_update("1.0.2", "x/y", "stable") is None


def test_nightly_bekommt_nur_nightly_builds():
    info = updater.pruefe_update("1.0.3.56", "x/y", "nightly")
    assert (info.version, info.dateiname) == ("1.0.3.57", "PoolCheck-Nightly_Setup_1.0.3.57.exe")
    assert updater.pruefe_update("1.0.3.57", "x/y", "nightly") is None


def test_nach_stable_release_ist_neuer_nightly_build_neuer():
    assert updater.ist_neuer("1.0.4.60", "1.0.3.59")
    assert updater.ist_neuer("1.0.3.10", "1.0.3.9")
