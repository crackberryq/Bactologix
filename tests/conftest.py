import pytest


@pytest.fixture(autouse=True)
def isolate_native_wsl_registration(monkeypatch):
    """Tests that simulate WSL opt in with a fixture distro; never trim the host's live disk."""
    monkeypatch.delenv('WSL_DISTRO_NAME', raising=False)
