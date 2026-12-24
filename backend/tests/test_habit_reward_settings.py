"""habit-reward settings and deploy wiring (feature 0131)."""

import re
from pathlib import Path

import pytest

from tests.test_settings_validation import _exec_settings

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _production_build(monkeypatch, frontend_build):
    monkeypatch.setenv("FRONTEND_BUILD_DIR", str(frontend_build))


def test_defaults_keep_the_feature_off(monkeypatch):
    for name in ("ENCRYPTION_KEY", "BASE_URL", "REQUEST_TIMEOUT"):
        monkeypatch.delenv(f"HABIT_REWARD_{name}", raising=False)
    ns = _exec_settings(monkeypatch)
    assert ns["HABIT_REWARD_ENCRYPTION_KEY"] == ""
    assert ns["HABIT_REWARD_BASE_URL"] == "https://habitreward.org"
    assert ns["HABIT_REWARD_REQUEST_TIMEOUT"] == 10.0


@pytest.mark.parametrize(
    ("name", "value"),
    [("HABIT_REWARD_REQUEST_TIMEOUT", "0"), ("HABIT_REWARD_BASE_URL", "http://habitreward.org")],
)
def test_unsafe_values_raise_at_import(monkeypatch, name, value):
    with pytest.raises(ValueError, match=name):
        _exec_settings(monkeypatch, **{name: value})


def test_encryption_key_reaches_the_server_only_as_optional():
    name = "HABIT_REWARD_ENCRYPTION_KEY"
    deploy = (REPO_ROOT / ".github" / "workflows" / "deploy.yml").read_text()
    assert f"{name}: ${{{{ secrets.{name} }}}}" in deploy
    assert f'optional("{name}")' in deploy
    assert f'require("{name}")' not in deploy
    assert re.search(rf"^{name}=$", (REPO_ROOT / ".env.example").read_text(), re.MULTILINE)
