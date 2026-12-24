"""Transactions that take the SQLite writer when they begin.

``transaction.atomic()`` on SQLite opens a deferred ``BEGIN``: the first read
pins a WAL snapshot and the first write upgrades it to the writer lock. If
another connection commits between the two, the upgrade fails at once with
``SQLITE_BUSY_SNAPSHOT`` ("database is locked"), and the busy timeout does not
apply. ``write_transaction()`` starts the outermost transaction with
``BEGIN IMMEDIATE`` instead, so a competing writer makes it wait for the busy
timeout and it never reads a snapshot that is stale by the time it writes.

Use it for a read-then-write block outside the schedule mutation executor,
which reserves the writer with its own first-statement ``UPDATE``. Do not use
it for read-only transactions: they must not reserve the writer.
"""

from contextlib import contextmanager

from django.db import DEFAULT_DB_ALIAS, connections, transaction


@contextmanager
def write_transaction(using=DEFAULT_DB_ALIAS):
    connection = connections[using]
    if connection.vendor != "sqlite" or connection.in_atomic_block:
        # A savepoint cannot change how its outer transaction began, and
        # other backends already lock rows with select_for_update().
        with transaction.atomic(using=using):
            yield
        return
    # transaction_mode is filled from OPTIONS when the connection opens, so a
    # fresh connection must be opened before the mode is read or replaced.
    connection.ensure_connection()
    # Django's SQLite backend issues "BEGIN <transaction_mode>" when the
    # outermost atomic() is entered; restore the configured mode right after,
    # and also when BEGIN itself fails.
    configured = connection.transaction_mode
    connection.transaction_mode = "IMMEDIATE"
    try:
        with transaction.atomic(using=using):
            connection.transaction_mode = configured
            yield
    finally:
        connection.transaction_mode = configured
