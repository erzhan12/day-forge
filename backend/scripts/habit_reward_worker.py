"""Run ``manage.py sync_habit_reward`` every 5 minutes (feature 0131).

For the production ``habit_reward`` service. Standard library only: Django is
loaded by the child process, so its memory is free again between runs.

    python scripts/habit_reward_worker.py daemon
    python scripts/habit_reward_worker.py check    # exit 1 if runs are failing

Without ``HABIT_REWARD_ENCRYPTION_KEY`` the feature is off and nothing is started.
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

COMMAND = [sys.executable, str(Path(__file__).resolve().parents[1] / "manage.py")]
HEARTBEAT = Path("/tmp/habit_reward_worker.ok")
# Fixed: ``sync.py::FRESH_FOR``, the runbook and the Settings text rely on it.
INTERVAL_SECONDS = 300
# Far above any normal run; a hung child must not stop the loop for good.
RUN_TIMEOUT_SECONDS = 1800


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


def is_healthy(heartbeat=HEARTBEAT, now=time.time):
    """A run succeeded within the last three intervals."""
    try:
        return now() - heartbeat.stat().st_mtime <= 3 * INTERVAL_SECONDS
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
    if argv == ["check"]:
        return 0 if is_healthy() else 1
    signal.signal(signal.SIGTERM, _exit_on_sigterm)
    state = "every" if environ.get("HABIT_REWARD_ENCRYPTION_KEY") else "disabled, checking every"
    print(f"[habit-reward] {state} {INTERVAL_SECONDS} s", flush=True)
    while True:
        started = time.monotonic()
        run_once(environ)
        time.sleep(max(0, INTERVAL_SECONDS - (time.monotonic() - started)))


if __name__ == "__main__":
    sys.exit(main())
