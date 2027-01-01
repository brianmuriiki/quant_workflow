import pytest


@pytest.fixture(autouse=True)
def _ignore_developer_dry_run_setting(monkeypatch):
    """Keep a local .env with BRAIN_DRY_RUN=true from changing results."""
    monkeypatch.setenv("BRAIN_DRY_RUN", "false")
