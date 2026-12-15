"""Persistência local do histórico de conciliação (SQLite)."""

from .sqlite_repo import SqliteRepository

__all__ = [
    "SqliteRepository",
]
