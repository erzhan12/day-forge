"""Loop of ``scripts/habit_reward_worker.py`` and its compose service (feature 0131)."""

import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "backend/scripts/habit_reward_worker.py"
ENABLED = {"HABIT_REWARD_ENCRYPTION_KEY": "set"}

spec = importlib.util.spec_from_file_location("habit_reward_worker", SCRIPT)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


@pytest.fixture
def heartbeat(tmp_path):
    return tmp_path / "ok"


def test_a_good_run_moves_the_heartbeat(heartbeat):
    calls = []

    def run(command, timeout):
        calls.append(command)
        return SimpleNamespace(returncode=0)

    assert worker.run_once(ENABLED, heartbeat, run) is True
    assert calls[0][-1] == "sync_habit_reward"
    assert Path(calls[0][-2]) == ROOT / "backend/manage.py"
    assert worker.is_healthy(300, heartbeat)


def test_without_a_key_nothing_starts_and_the_service_is_healthy(heartbeat):
    def run(command, timeout):
        pytest.fail("started a process")

    assert worker.run_once({}, heartbeat, run) is True
    assert worker.is_healthy(300, heartbeat)


@pytest.mark.parametrize("error", [None, OSError(), subprocess.TimeoutExpired("x", 1)])
def test_a_failed_run_is_reported_and_does_not_raise(heartbeat, error, capsys):
    def run(command, timeout):
        if error:
            raise error
        return SimpleNamespace(returncode=1)

    assert worker.run_once(ENABLED, heartbeat, run) is False
    assert "[habit-reward]" in capsys.readouterr().err
    assert not worker.is_healthy(300, heartbeat)


def test_unhealthy_after_three_intervals(heartbeat):
    heartbeat.touch()
    touched = heartbeat.stat().st_mtime
    assert worker.is_healthy(300, heartbeat, now=lambda: touched + 900)
    assert not worker.is_healthy(300, heartbeat, now=lambda: touched + 901)


def test_interval_and_usage(capsys):
    assert worker.interval({}) == 300
    with pytest.raises(ValueError):
        worker.interval({"HABIT_REWARD_INTERVAL_SECONDS": "5"})
    assert worker.main([], {}) == 2


def test_compose_service_shares_webs_database_and_skips_its_entrypoint():
    services = yaml.safe_load((ROOT / "deployment/docker/docker-compose.yml").read_text())[
        "services"
    ]
    service, web = services["habit_reward"], services["web"]
    assert service["image"] == web["image"]
    assert service["entrypoint"] == ["python", "scripts/habit_reward_worker.py"]
    assert service["environment"]["REDIS_URL"] == web["environment"]["REDIS_URL"]
    assert set(service["volumes"]) <= set(web["volumes"])
    assert service["depends_on"]["web"] == {"condition": "service_healthy"}
    assert "ports" not in service
