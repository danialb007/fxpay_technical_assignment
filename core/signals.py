"""Database signals for configuration."""

from django.db import connection


def enable_wal_mode(sender, **kwargs):
    """Enable WAL mode for SQLite to improve concurrency support."""
    if connection.vendor == "sqlite" and not connection.in_atomic_block:
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.close()


# Connect the signal to enable WAL mode
from django.db.models.signals import post_migrate

post_migrate.connect(enable_wal_mode)
