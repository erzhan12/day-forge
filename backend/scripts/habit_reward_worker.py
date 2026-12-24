"""Run ``manage.py sync_habit_reward`` every few minutes (feature 0131).

For the production ``habit_reward`` service. Standard library only: Django is
loaded by the child process, so its memory is free again between runs.

    python scripts/habit_reward_worker.py daemon
    python scripts/habit_reward_worker.py check    # exit 1 if runs are failing

``HABIT_REWARD_INTERVAL_SECONDS`` (300) sets the pause between runs. Without
``HABIT_REWARD_ENCRYPTION_KEY`` the feature is off and nothing is started.
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

COMMAND = [sys.executable, str(Path(__file__).resolve().parents[1] / "manage.py")]
HEARTBEAT = Path("/tmp/habit_reward_worker.ok")
# Far above any normal run; a hung child must not stop the loop for good.
RUN_TIMEOUT_SECONDS = 1800


def interval(environ):
    seconds = int(environ.get("HABIT_REWARD_INTERVAL_SECONDS", "300"))
    if seconds < 60:
        raise ValueError("HABIT_REWARD_INTERVAL_SECONDS must be at least 60")
    return seconds


def run_once(environ, heartbeat=HEARTBEAT, run=subprocess.run):
    """One run. The heartbeat moves only when it succeeded or the feature is off."""
    if environ.get("HABIT_REWARD_ENCRYPTION_KEY"):
        try:
            code = run([*COMMAND, "sync_habit_reward"], timeout=RUN_TIMEOUT_SECONDS).returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"[habit-reward] {type(exc).__name__}", file=sys.stderr, flush=True)
            return False
        if code != 0:
            print(f"[habit-reward] run failed with exit code {code}", file=sys.stderr, flush=True)
            return False
    heartbeat.touch()
    return True


def is_healthy(seconds, heartbeat=HEARTBEAT, now=time.time):
    """A run succeeded within the last three intervals."""
    try:
        return now() - heartbeat.stat().st_mtime <= 3 * seconds
    except FileNotFoundError:
        return False


def _exit_on_sigterm(signum, frame):
    # As PID 1 in a container the default SIGTERM action is ignored.
    raise SystemExit(0)


def main(argv=None, environ=None):
    argv = sys.argv[1:] if argv is None else argv
    environ = os.environ if environ is None else environ
    if argv not in (["daemon"], ["check"]):
        print("usage: habit_reward_worker.py daemon|check", file=sys.stderr)
        return 2
    seconds = interval(environ)
    if argv == ["check"]:
        return 0 if is_healthy(seconds) else 1
    signal.signal(signal.SIGTERM, _exit_on_sigterm)
    state = "every" if environ.get("HABIT_REWARD_ENCRYPTION_KEY") else "disabled, checking every"
    print(f"[habit-reward] {state} {seconds} s", flush=True)
    while True:
        run_once(environ)
        time.sleep(seconds)


if __name__ == "__main__":
    sys.exit(main())
