"""Notification abstraction (information hiding for delivery channels)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .db import read_connection, transaction, utc_now_iso


@dataclass(frozen=True)
class NotificationRecord:
    id: int
    recipient_username: str
    channel: str
    message: str
    created_at: str


class Notifier(Protocol):
    """Interface hiding whether alerts go to in-app feed, SMS, or WhatsApp."""

    def send(self, recipient_username: str, message: str) -> None:
        ...


class SQLiteNotifier:
    """Persists user notifications in SQLite under a configurable channel label."""

    def __init__(self, db_path: Path | str, channel: str = "in-app") -> None:
        self.db_path = db_path
        self.channel = channel

    def send(self, recipient_username: str, message: str) -> None:
        with transaction(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO notifications (recipient_username, channel, message, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (recipient_username, self.channel, message, utc_now_iso()),
            )

    def send_in_tx(self, conn, recipient_username: str, message: str) -> None:
        """Write notification inside an existing atomic transaction."""
        conn.execute(
            """
            INSERT INTO notifications (recipient_username, channel, message, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (recipient_username, self.channel, message, utc_now_iso()),
        )

    def list_for_user(self, recipient_username: str, limit: int = 20) -> list[NotificationRecord]:
        with read_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, recipient_username, channel, message, created_at
                FROM notifications
                WHERE recipient_username = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (recipient_username, limit),
            ).fetchall()
        return [
            NotificationRecord(
                id=int(r["id"]),
                recipient_username=r["recipient_username"],
                channel=r["channel"],
                message=r["message"],
                created_at=r["created_at"],
            )
            for r in rows
        ]


class InMemoryNotifier:
    """Lightweight notifier for isolated unit tests."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def send(self, recipient_username: str, message: str) -> None:
        self.messages.append((recipient_username, message))
