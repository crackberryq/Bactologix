"""Offline checks for the public release verifier."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify_public_dev.py"
spec = importlib.util.spec_from_file_location("verify_online", SCRIPT)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)

VERSION = "0.1.0a173.dev1"
TAG = "dev-v" + VERSION


@pytest.fixture
def release(monkeypatch):
    names = (f"Bactologix-Dev-{VERSION}.whl", *verify.WINDOWS)
    assets = [dict(id=i, name=name, state="uploaded", digest="sha256:" + "a" * 64, size=123,
                   browser_download_url=f"https://github.com/crackberryq/Bactologix/releases/download/{TAG}/{name}")
              for i, name in enumerate(names, 1)]
    row = dict(id=5, tag_name=TAG, draft=False, published_at="2026-12-02T12:15:22Z", assets=assets)

    def public_listing(path):
        assert path == "repos/crackberryq/Bactologix/releases"
        return [row]

    monkeypatch.setattr(verify.catalog, "pages", public_listing)
    return row


def test_listed(release, capsys):
    assert verify.main([VERSION]) == 0
    result = capsys.readouterr().out
    assert TAG in result and "No asset contents" in result


@pytest.mark.parametrize("changes", [
    {"tag_name": "v" + VERSION}, {"draft": True}, {"published_at": None}, {"assets": []},
])
def test_unavailable(release, changes):
    release.update(changes)
    assert verify.main([VERSION]) == 1


@pytest.mark.parametrize("changes", [
    {"digest": None}, {"state": "pending"}, {"browser_download_url": "https://example.org/"},
    {"name": "wrong.whl"}, {"size": 0}, {"size": 33 * 1024 * 1024}, {"id": None},
])
def test_uses_updater_acceptance_rules(release, changes):
    release["assets"][0].update(changes)
    assert verify.main([VERSION, "--app-only"]) == 1


def test_duplicate_windows_asset_and_explicit_app_only(release):
    release["assets"].append(release["assets"][-1])
    assert verify.main([VERSION]) == 1
    assert verify.main([VERSION, "--app-only"]) == 0


def test_outage_is_not_evidence_of_absence(monkeypatch, capsys):
    def unavailable(path):
        raise TimeoutError("timed out")

    monkeypatch.setattr(verify.catalog, "pages", unavailable)
    assert verify.main([VERSION]) == 2
    assert "unverified" in capsys.readouterr().err


def test_waits_for_public_listing_without_republishing(release, monkeypatch):
    expected = verify.check(VERSION)
    responses = iter([[], [release]])
    waits = []
    monkeypatch.setattr(verify.catalog, "pages", lambda _: next(responses))
    monkeypatch.setattr(verify.time, "sleep", waits.append)
    assert verify.confirm_publication(VERSION, expected, delays=(3,)) == expected
    assert waits == [3]


def test_mismatched_public_receipt(release):
    expected = dict(verify.check(VERSION), sha256="b" * 64)
    with pytest.raises(RuntimeError, match="differs from the publisher receipt"):
        verify.confirm_publication(VERSION, expected, delays=())


def test_no_contiguous_release_requirement(release, monkeypatch):
    previous = dict(release, tag_name="dev-v0.1.0a169.dev1")
    monkeypatch.setattr(verify.catalog, "pages", lambda _: [release, previous])
    assert verify.confirm_publication(VERSION, verify.check(VERSION), delays=())["tag"] == TAG
