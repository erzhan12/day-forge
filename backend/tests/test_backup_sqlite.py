"""Scheduled SQLite backups: online copy, verification, rotation, restore (#223)."""

import datetime
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

from scripts import backup_sqlite as backup

UTC = datetime.UTC
COMPOSE = Path(__file__).resolve().parents[2] / "deployment" / "docker" / "docker-compose.yml"


def _live_database(path):
    """A WAL database whose newest commit is still only in the -wal file."""
    writer = sqlite3.connect(path, isolation_level=None)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("PRAGMA wal_autocheckpoint=0")
    writer.execute("CREATE TABLE django_migrations (id INTEGER PRIMARY KEY, name TEXT)")
    writer.execute("CREATE TABLE block (id INTEGER PRIMARY KEY, title TEXT)")
    writer.execute("INSERT INTO block (title) VALUES ('checkpointed')")
    writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    writer.execute("INSERT INTO block (title) VALUES ('only in wal')")
    return writer


def _titles(path):
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("SELECT title FROM block ORDER BY id")]
    finally:
        connection.close()


def _touch_backup(directory, moment):
    path = directory / backup.backup_name(moment)
    shutil.copy(directory.parent / "seed.sqlite3", path)
    return path


@pytest.fixture
def seed(tmp_path):
    connection = sqlite3.connect(tmp_path / "seed.sqlite3")
    connection.execute("CREATE TABLE django_migrations (id INTEGER PRIMARY KEY)")
    connection.commit()
    connection.close()
    (tmp_path / "backups").mkdir()
    return tmp_path / "backups"


def test_backup_includes_commits_still_in_the_wal_and_restores(tmp_path):
    source = tmp_path / "day_forge.db"
    writer = _live_database(source)
    try:
        assert (tmp_path / "day_forge.db-wal").stat().st_size > 0
        # A plain copy of the main file misses the WAL-only commit.
        shutil.copy(source, tmp_path / "naive.db")
        assert _titles(tmp_path / "naive.db") == ["checkpointed"]

        path = backup.create_backup(source, tmp_path / "backups")
    finally:
        writer.close()

    assert path.name.startswith("day_forge-") and path.suffix == ".sqlite3"
    assert path.stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "backups").stat().st_mode & 0o777 == 0o700
    assert not list((tmp_path / "backups").glob("*.partial"))
    connection = sqlite3.connect(path)
    assert connection.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    connection.close()

    # Restore drill: verify, copy into place, open as the app would.
    backup.verify(path)
    restored = tmp_path / "restored" / "day_forge.db"
    restored.parent.mkdir()
    shutil.copy(path, restored)
    assert _titles(restored) == ["checkpointed", "only in wal"]


def test_backup_does_not_block_a_writer_afterwards(tmp_path):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    backup.create_backup(source, tmp_path / "backups")
    writer = sqlite3.connect(source, timeout=0.1)
    writer.execute("INSERT INTO block (title) VALUES ('after backup')")
    writer.commit()
    writer.close()


def test_failed_verification_leaves_no_backup(tmp_path, monkeypatch):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()

    def corrupt(path):
        raise backup.BackupError("integrity_check failed")

    monkeypatch.setattr(backup, "verify", corrupt)
    with pytest.raises(backup.BackupError):
        backup.create_backup(source, tmp_path / "backups")
    assert list((tmp_path / "backups").iterdir()) == []


def test_missing_source_is_an_error(tmp_path):
    with pytest.raises(backup.BackupError, match="does not exist"):
        backup.create_backup(tmp_path / "absent.db", tmp_path / "backups")


def test_verify_rejects_a_non_database_and_a_foreign_database(tmp_path):
    garbage = tmp_path / "garbage.sqlite3"
    garbage.write_bytes(b"not a database" * 100)
    with pytest.raises(backup.BackupError, match="not a readable"):
        backup.verify(garbage)
    foreign = tmp_path / "foreign.sqlite3"
    connection = sqlite3.connect(foreign)
    connection.execute("CREATE TABLE other (id INTEGER)")
    connection.commit()
    connection.close()
    with pytest.raises(backup.BackupError, match="django_migrations"):
        backup.verify(foreign)


def test_prune_keeps_the_newest_and_removes_partials(seed):
    base = datetime.datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    paths = [_touch_backup(seed, base + datetime.timedelta(days=day)) for day in range(5)]
    stale = seed / (backup.backup_name(base) + ".11" + backup.PARTIAL)
    stale.write_bytes(b"")
    fresh = seed / (backup.backup_name(base) + ".12" + backup.PARTIAL)
    fresh.write_bytes(b"")
    hour_ago = time.time() - 2 * 3600
    os.utime(stale, (hour_ago, hour_ago))
    unrelated = seed / "notes.txt"
    unrelated.write_text("keep me")

    removed = backup.prune(seed, keep=3)

    assert backup.list_backups(seed) == paths[2:]
    assert set(removed) == {paths[0], paths[1], stale}
    # A partial younger than an hour may be another run still in progress.
    assert fresh.exists()
    assert unrelated.exists()


def test_next_due_and_freshness(seed):
    interval = datetime.timedelta(hours=24)
    now = datetime.datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    assert backup.next_due(seed, interval, now) == now
    assert not backup.is_fresh(seed, interval, now)

    newest = now - datetime.timedelta(hours=5)
    _touch_backup(seed, newest)
    assert backup.next_due(seed, interval, now) == newest + interval
    assert backup.is_fresh(seed, interval, now)
    assert not backup.is_fresh(seed, interval, now + datetime.timedelta(hours=22))


def test_daemon_backs_up_when_due_and_retries_failures(tmp_path):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    config = backup.Config({
        "BACKUP_SOURCE": str(source), "BACKUP_DIR": str(tmp_path / "backups"),
        "BACKUP_INTERVAL_HOURS": "24", "BACKUP_KEEP": "2",
    })
    clock = [datetime.datetime(2026, 12, 16, 3, 0, tzinfo=UTC)]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += datetime.timedelta(seconds=seconds)

    backup.run_daemon(config, sleep=sleep, now=lambda: clock[0], stop=lambda: len(sleeps) >= 1)
    assert len(backup.list_backups(config.directory)) == 1
    assert sleeps == [3600]  # the next backup is a day away: sleep in hour steps

    source.unlink()
    clock[0] += datetime.timedelta(days=1)
    sleeps.clear()
    backup.run_daemon(config, sleep=sleep, now=lambda: clock[0], stop=lambda: len(sleeps) >= 1)
    assert sleeps == [3600]  # failed attempt, retried after an hour
    assert len(backup.list_backups(config.directory)) == 1


@pytest.mark.parametrize("environ, message", [
    ({"BACKUP_INTERVAL_HOURS": "0"}, "BACKUP_INTERVAL_HOURS"),
    ({"BACKUP_KEEP": "0"}, "BACKUP_KEEP"),
])
def test_config_rejects_invalid_values(environ, message):
    with pytest.raises(ValueError, match=message):
        backup.Config(environ)


def test_cli_once_check_and_verify(tmp_path, capsys):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    environ = {"BACKUP_SOURCE": str(source), "BACKUP_DIR": str(tmp_path / "backups")}
    assert backup.main(["check"], environ) == 1
    assert backup.main(["once"], environ) == 0
    assert backup.main(["check"], environ) == 0
    [path] = backup.list_backups(tmp_path / "backups")
    assert backup.main(["verify", str(path)], environ) == 0
    assert backup.main(["verify", str(source.with_name("missing.db"))], environ) == 1
    assert "wrote day_forge-" in capsys.readouterr().out


def test_compose_backup_service_skips_the_web_entrypoint():
    service = yaml.safe_load(COMPOSE.read_text())["services"]["backup"]
    web = yaml.safe_load(COMPOSE.read_text())["services"]["web"]
    # The web entrypoint runs migrate and collectstatic; the backup must not.
    assert service["entrypoint"] == ["python", "scripts/backup_sqlite.py"]
    assert service["command"] == ["daemon"]
    assert service["image"] == web["image"]
    assert "./data:/app/db" in service["volumes"]
    assert service["healthcheck"]["test"] == ["CMD", "python", "scripts/backup_sqlite.py", "check"]


def test_hand_placed_files_are_ignored(seed):
    manual = seed / "day_forge-manual.sqlite3"
    shutil.copy(seed.parent / "seed.sqlite3", manual)
    interval = datetime.timedelta(hours=24)
    now = datetime.datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    assert backup.list_backups(seed) == []
    assert backup.next_due(seed, interval, now) == now
    assert not backup.is_fresh(seed, interval, now)
    real = _touch_backup(seed, now)
    assert backup.prune(seed, keep=1) == []
    assert manual.exists() and real.exists()


def test_cli_once_reports_an_unwritable_directory(tmp_path, capsys):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the backup directory should be")
    environ = {"BACKUP_SOURCE": str(source), "BACKUP_DIR": str(blocked / "backups")}
    assert backup.main(["once"], environ) == 1
    assert "[backup] failed:" in capsys.readouterr().err


# ---- Follow-ups from #388 ---------------------------------------------------


def _partial_name(moment, pid=11):
    return f"{backup.backup_name(moment)}.{pid}{backup.PARTIAL}"


def _age(path, hours):
    then = time.time() - hours * 3600
    os.utime(path, (then, then))


@pytest.mark.parametrize("error", [backup.BackupError("bad copy"), SystemExit(0)])
def test_interrupted_backup_removes_the_partial_and_its_sidecars(tmp_path, monkeypatch, error):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()

    def interrupt(path):
        # SQLite removes its own files on a Python exception, so plant them.
        for suffix in ("-journal", "-wal", "-shm"):
            path.with_name(path.name + suffix).write_bytes(b"")
        raise error

    monkeypatch.setattr(backup, "verify", interrupt)
    with pytest.raises(type(error)):
        backup.create_backup(source, tmp_path / "backups")
    assert list((tmp_path / "backups").iterdir()) == []


def test_prune_of_a_missing_directory_removes_nothing(tmp_path):
    assert backup.prune(tmp_path / "missing", keep=3) == []


def test_prune_removes_stale_sidecars_and_nothing_else(seed):
    base = datetime.datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    finished = _touch_backup(seed, base)
    stale = [seed / (_partial_name(base) + suffix) for suffix in ("", "-journal", "-wal", "-shm")]
    orphan = seed / (_partial_name(base, pid=12) + "-journal")
    kept = [
        seed / "day_forge-manual.sqlite3",
        seed / (_partial_name(base) + ".keep"),
        seed / (_partial_name(base) + "-notes"),
        seed / f"day_forge-manual.sqlite3.11{backup.PARTIAL}",
    ]
    for path in [*stale, orphan, *kept]:
        path.write_bytes(b"")
    for path in [finished, *stale, orphan, *kept]:
        _age(path, hours=2)

    removed = backup.prune(seed, keep=1)

    assert set(removed) == {*stale, orphan}
    assert set(seed.iterdir()) == {finished, *kept}


def test_prune_keeps_the_old_journal_of_a_running_backup(seed):
    base = datetime.datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    partial = seed / _partial_name(base)
    journal = seed / (_partial_name(base) + "-journal")
    partial.write_bytes(b"")
    journal.write_bytes(b"")
    # A long copy keeps writing the partial but touches the journal only once.
    _age(journal, hours=2)

    assert backup.prune(seed, keep=1) == []
    assert partial.exists() and journal.exists()


def test_one_undeletable_entry_does_not_stop_the_rest_or_fail_the_backup(tmp_path, capsys):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    directory = tmp_path / "backups"
    directory.mkdir()
    base = datetime.datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    stuck = directory / backup.backup_name(base)
    stuck.mkdir()  # unlink() fails on a directory, also for root
    old = directory / backup.backup_name(base + datetime.timedelta(days=1))
    old.write_bytes(b"")
    stale = directory / _partial_name(base)
    stale.write_bytes(b"")
    _age(stale, hours=2)
    environ = {
        "BACKUP_SOURCE": str(source), "BACKUP_DIR": str(directory), "BACKUP_KEEP": "1",
    }

    assert backup.main(["once"], environ) == 0

    assert stuck.exists() and not old.exists() and not stale.exists()
    captured = capsys.readouterr()
    assert "[backup] wrote day_forge-" in captured.out
    assert "removed 2 old file(s)" in captured.out
    assert f"[backup] prune failed: {stuck.name}:" in captured.err
    assert "[backup] failed:" not in captured.err


def test_prune_error_is_not_a_failed_backup(tmp_path, monkeypatch, capsys):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    environ = {"BACKUP_SOURCE": str(source), "BACKUP_DIR": str(tmp_path / "backups")}

    def refuse(directory, keep):
        raise PermissionError("cannot list")

    monkeypatch.setattr(backup, "prune", refuse)
    assert backup.main(["once"], environ) == 0
    captured = capsys.readouterr()
    assert "[backup] wrote day_forge-" in captured.out
    assert "[backup] prune failed: cannot list" in captured.err


def test_copy_rotated_away_during_prune_is_still_a_success(tmp_path, monkeypatch):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    environ = {"BACKUP_SOURCE": str(source), "BACKUP_DIR": str(tmp_path / "backups")}

    def rotate_everything(directory, keep):
        removed = backup.list_backups(directory)
        for path in removed:
            path.unlink()
        return removed

    monkeypatch.setattr(backup, "prune", rotate_everything)
    assert backup.main(["once"], environ) == 0


@pytest.mark.parametrize("name", ["a?b.sqlite3", "a#b.sqlite3", "a%41b.sqlite3", "a b.sqlite3"])
def test_verify_opens_names_with_uri_characters(seed, monkeypatch, name):
    shutil.copy(seed.parent / "seed.sqlite3", seed / name)
    backup.verify(seed / name)
    monkeypatch.chdir(seed)
    backup.verify(name)


def test_copy_that_stays_in_wal_mode_is_rejected(tmp_path, monkeypatch):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()

    class KeepsWal(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == "PRAGMA journal_mode=DELETE":
                sql = "PRAGMA journal_mode"
            return super().execute(sql, *args)

    connect = sqlite3.connect
    monkeypatch.setattr(
        backup.sqlite3, "connect",
        lambda *args, **kwargs: connect(*args, factory=KeepsWal, **kwargs),
    )
    with pytest.raises(backup.BackupError, match="journal_mode"):
        backup.create_backup(source, tmp_path / "backups")
    assert list((tmp_path / "backups").iterdir()) == []


def test_daemon_exits_cleanly_on_sigterm(tmp_path):
    source = tmp_path / "day_forge.db"
    _live_database(source).close()
    daemon = subprocess.Popen(
        [sys.executable, backup.__file__, "daemon"],
        env={**os.environ, "BACKUP_SOURCE": str(source), "BACKUP_DIR": str(tmp_path / "backups")},
        stdout=subprocess.PIPE, text=True,
    )
    watchdog = threading.Timer(30, daemon.kill)
    watchdog.start()
    try:
        for line in daemon.stdout:
            if line.startswith("[backup] wrote"):
                break
        daemon.terminate()
        assert daemon.wait() == 0
    finally:
        watchdog.cancel()
        daemon.kill()
        daemon.wait()
        daemon.stdout.close()
    assert len(backup.list_backups(tmp_path / "backups")) == 1
