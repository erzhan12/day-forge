"""Online SQLite backups with rotation, for the production ``backup`` service.

Standard library only, so the long-running service does not import Django.
Copies go through SQLite's backup API, which includes committed pages that
still sit in the ``-wal`` file; a plain ``cp`` of the live database can miss
them or copy a torn file. Each copy is written to a ``.partial`` file, checked
with ``PRAGMA integrity_check`` and only then renamed into place.

    python scripts/backup_sqlite.py once      # one backup now, then prune
    python scripts/backup_sqlite.py daemon    # back up whenever one is due
    python scripts/backup_sqlite.py check     # exit 1 if the newest is stale
    python scripts/backup_sqlite.py verify FILE

Settings come from the environment: ``BACKUP_SOURCE`` (default
``/app/db/day_forge.db``), ``BACKUP_DIR`` (``/app/db/backups``),
``BACKUP_INTERVAL_HOURS`` (24) and ``BACKUP_KEEP`` (14).
"""

import argparse
import datetime
import os
import re
import signal
import sqlite3
import sys
import time
from pathlib import Path

PREFIX = "day_forge-"
SUFFIX = ".sqlite3"
PARTIAL = ".partial"
STAMP = "%Y%m%dT%H%M%SZ"
NAME = re.compile(r"^day_forge-\d{8}T\d{6}Z\.sqlite3$")
# Files SQLite keeps next to a database; a killed run can leave them behind.
SIDECARS = ("-journal", "-wal", "-shm")
PARTIAL_NAME = re.compile(
    r"(?P<partial>day_forge-\d{8}T\d{6}Z\.sqlite3\.\d+\.partial)(-journal|-wal|-shm)?"
)


class BackupError(Exception):
    pass


def _utcnow():
    return datetime.datetime.now(datetime.UTC)


def backup_name(moment):
    return f"{PREFIX}{moment.strftime(STAMP)}{SUFFIX}"


def list_backups(directory):
    """Finished backups, oldest first (names sort by UTC time)."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    # Only names this script writes: a hand-placed "day_forge-manual.sqlite3"
    # is never rotated away and never read as a timestamp.
    return sorted(path for path in directory.iterdir() if NAME.match(path.name))


def backup_time(path):
    stamp = path.name[len(PREFIX):-len(SUFFIX)]
    return datetime.datetime.strptime(stamp, STAMP).replace(tzinfo=datetime.UTC)


def verify(path):
    """Raise BackupError unless the file is an intact Day Forge database."""
    try:
        # as_uri() quotes "?", "#" and "%", which would change the target.
        connection = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise BackupError(f"cannot open {path}: {exc}") from exc
    try:
        result = connection.execute("PRAGMA integrity_check").fetchall()
        if result != [("ok",)]:
            raise BackupError(f"integrity_check failed for {path}: {result[:3]}")
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'django_migrations'"
        ).fetchone()
        if table is None:
            raise BackupError(f"{path} has no django_migrations table")
    except sqlite3.DatabaseError as exc:
        raise BackupError(f"{path} is not a readable SQLite database: {exc}") from exc
    finally:
        connection.close()


def create_backup(source, directory, moment=None):
    """Write one verified backup of ``source`` into ``directory``."""
    source = Path(source)
    if not source.is_file():
        raise BackupError(f"source database {source} does not exist")
    directory = Path(directory)
    # The copy holds every user's data and encrypted credentials.
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    final = directory / backup_name(moment or _utcnow())
    # The pid keeps a manual "once" and the daemon off each other's files.
    partial = final.with_name(f"{final.name}.{os.getpid()}{PARTIAL}")
    try:
        # A short busy timeout: the backup only reads, and the web app's
        # writers must not wait on it.
        src = sqlite3.connect(source, timeout=5)
        try:
            dst = sqlite3.connect(partial)
            try:
                src.backup(dst)
                # The copy inherits WAL mode; make it one self-contained file.
                mode = dst.execute("PRAGMA journal_mode=DELETE").fetchone()
                if mode != ("delete",):
                    raise BackupError(f"journal_mode of {partial} is {mode}, not delete")
            finally:
                dst.close()
        finally:
            src.close()
        verify(partial)
        os.chmod(partial, 0o600)
        with open(partial, "rb") as handle:
            os.fsync(handle.fileno())
        partial.replace(final)
        # Persist the rename too: this copy is the recovery path.
        handle = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
    except BaseException:
        for suffix in ("", *SIDECARS):
            partial.with_name(partial.name + suffix).unlink(missing_ok=True)
        raise
    return final


STALE_PARTIAL = datetime.timedelta(hours=1)


def prune(directory, keep, now=None):
    """Keep the newest ``keep`` backups; remove older ones and stale partials.

    A partial file younger than an hour may belong to a run still in
    progress, so it and its sidecars are left alone. A file that cannot be
    removed is logged and does not stop the rest.
    """
    if keep < 1:
        raise ValueError("keep must be at least 1")
    directory = Path(directory)
    if not directory.is_dir():
        return []
    now = now or _utcnow()
    # Collect everything first: a sidecar's age depends on its partial file.
    expired = list_backups(directory)[:-keep]
    expired += [
        path for path in sorted(directory.iterdir()) if _is_stale_partial(path, now)
    ]
    removed = []
    for path in expired:
        try:
            # A manual "once" and the daemon can prune at the same time: a file
            # the other process already removed is not an error.
            path.unlink(missing_ok=True)
        except OSError as exc:
            _log_prune_failure(f"{path.name}: {exc}")
        else:
            removed.append(path)
    return removed


def _is_stale_partial(path, now):
    match = PARTIAL_NAME.fullmatch(path.name)
    if match is None:
        return False
    # A long copy keeps writing its partial file but may touch the journal only
    # once, so a sidecar is as old as its partial while that file exists.
    for candidate in (path.with_name(match["partial"]), path):
        try:
            mtime = candidate.stat().st_mtime
        except FileNotFoundError:
            continue
        return now - datetime.datetime.fromtimestamp(mtime, datetime.UTC) > STALE_PARTIAL
    return False


def _log_prune_failure(message):
    print(f"[backup] prune failed: {message}", file=sys.stderr, flush=True)


def next_due(directory, interval, now=None):
    """When the next backup is due: now if there is none or the newest is old."""
    now = now or _utcnow()
    backups = list_backups(directory)
    if not backups:
        return now
    return max(now, backup_time(backups[-1]) + interval)


def is_fresh(directory, interval, now=None):
    """The newest backup is younger than the interval plus two hours of slack."""
    now = now or _utcnow()
    backups = list_backups(directory)
    if not backups:
        return False
    return now - backup_time(backups[-1]) <= interval + datetime.timedelta(hours=2)


def run_once(config):
    path = create_backup(config.source, config.directory)
    print(f"[backup] wrote {path.name} ({path.stat().st_size} bytes)", flush=True)
    # The copy is good at this point: a prune error is logged, not reported as
    # a failed backup. Pruning runs again with the next backup.
    try:
        removed = prune(config.directory, config.keep)
    except OSError as exc:
        _log_prune_failure(exc)
    else:
        print(f"[backup] removed {len(removed)} old file(s)", flush=True)
    return path


def run_daemon(config, sleep=time.sleep, now=_utcnow, stop=lambda: False):
    """Back up whenever one is due. A failed attempt is retried after an hour."""
    retry = datetime.timedelta(hours=1)
    while not stop():
        due = next_due(config.directory, config.interval, now())
        wait = (due - now()).total_seconds()
        if wait > 0:
            sleep(min(wait, 3600))
            continue
        try:
            run_once(config)
        except Exception as exc:  # noqa: BLE001 — log and retry, never a restart loop
            print(f"[backup] failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            sleep(retry.total_seconds())


class Config:
    def __init__(self, environ):
        self.source = Path(environ.get("BACKUP_SOURCE", "/app/db/day_forge.db"))
        self.directory = Path(environ.get("BACKUP_DIR", "/app/db/backups"))
        hours = float(environ.get("BACKUP_INTERVAL_HOURS", "24"))
        self.keep = int(environ.get("BACKUP_KEEP", "14"))
        if hours <= 0:
            raise ValueError("BACKUP_INTERVAL_HOURS must be positive")
        if self.keep < 1:
            raise ValueError("BACKUP_KEEP must be at least 1")
        self.interval = datetime.timedelta(hours=hours)


def _exit_on_sigterm(signum, frame):
    # As PID 1 in a container the default SIGTERM action is ignored.
    raise SystemExit(0)


def main(argv=None, environ=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["once", "daemon", "check", "verify"])
    parser.add_argument("file", nargs="?")
    args = parser.parse_args(argv)
    config = Config(os.environ if environ is None else environ)

    if args.command == "verify":
        if not args.file:
            parser.error("verify needs a backup file")
        try:
            verify(args.file)
        except BackupError as exc:
            print(f"[backup] {exc}", file=sys.stderr)
            return 1
        print(f"[backup] {args.file} is intact")
        return 0
    if args.command == "check":
        return 0 if is_fresh(config.directory, config.interval) else 1
    if args.command == "once":
        try:
            run_once(config)
        except (BackupError, OSError, sqlite3.Error) as exc:
            print(f"[backup] failed: {exc}", file=sys.stderr)
            return 1
        return 0
    signal.signal(signal.SIGTERM, _exit_on_sigterm)
    print(
        f"[backup] every {config.interval} into {config.directory}, keeping {config.keep}",
        flush=True,
    )
    run_daemon(config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
