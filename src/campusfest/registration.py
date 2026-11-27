"""Event registration, concurrency-safe last-seat booking, and FIFO waitlist promotion."""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .db import DatabaseUnavailableError, hash_actor_ref, read_connection, transaction, utc_now_iso
from .notifier import SQLiteNotifier


@dataclass(frozen=True)
class RegistrationResult:
    outcome: str  # confirmed | waitlisted | already_registered | cancelled | promoted | rejected_unapproved | not_found | service_unavailable
    message: str
    ticket_code: str = ""
    waitlist_position: int | None = None
    promoted_username: str | None = None


class NaiveEvent:
    """Intentionally non-atomic check-then-act implementation for race-condition demos."""

    def __init__(self, capacity: int = 100, delay_s: float = 0.005) -> None:
        self.capacity = capacity
        self.delay_s = delay_s
        self.registered: list[str] = []

    def register(self, student: str) -> bool:
        if len(self.registered) >= self.capacity:
            return False
        time.sleep(self.delay_s)  # Simulates DB round-trip gap between check and act
        self.registered.append(student)
        return True


class SafeEvent:
    """Thread-safe atomic in-memory seat + waitlist implementation."""

    def __init__(self, capacity: int = 100, delay_s: float = 0.005) -> None:
        self.capacity = capacity
        self.delay_s = delay_s
        self.registered: list[str] = []
        self.waitlist: list[str] = []
        self._lock = threading.Lock()

    def register(self, student: str) -> str:
        with self._lock:
            if student in self.registered or student in self.waitlist:
                return "already_registered"
            if len(self.registered) < self.capacity:
                time.sleep(self.delay_s)
                self.registered.append(student)
                return "confirmed"
            self.waitlist.append(student)
            return "waitlisted"

    def cancel(self, student: str) -> str | None:
        with self._lock:
            if student in self.registered:
                self.registered.remove(student)
                if self.waitlist:
                    promoted = self.waitlist.pop(0)
                    self.registered.append(promoted)
                    return promoted
                return None
            if student in self.waitlist:
                self.waitlist.remove(student)
            return None


def _generate_ticket_code(event_id: int) -> str:
    return f"CF-{event_id}-{secrets.token_hex(2).upper()}"


class RegistrationService:
    """SQLite-backed atomic registration & FIFO waitlist service."""

    def __init__(self, db_path: Path | str, notifier: SQLiteNotifier | None = None) -> None:
        self.db_path = db_path
        self.notifier = notifier or SQLiteNotifier(db_path)

    def register(self, event_id: int, student_id: int) -> RegistrationResult:
        """Atomically reserve a seat or enqueue on FIFO waitlist."""
        try:
            with transaction(self.db_path) as conn:
                event = conn.execute(
                    "SELECT id, title, capacity, status FROM events WHERE id = ?",
                    (event_id,),
                ).fetchone()
                if event is None:
                    return RegistrationResult("not_found", "Event does not exist.")
                if event["status"] != "approved":
                    return RegistrationResult(
                        "rejected_unapproved",
                        f"'{event['title']}' is {event['status']} and not open for registration.",
                    )

                student = conn.execute(
                    "SELECT id, username FROM users WHERE id = ? AND role = 'student'",
                    (student_id,),
                ).fetchone()
                if student is None:
                    return RegistrationResult("not_found", "Student account not found.")

                existing = conn.execute(
                    "SELECT id, status, ticket_code FROM registrations WHERE event_id = ? AND student_id = ?",
                    (event_id, student_id),
                ).fetchone()
                if existing and existing["status"] in ("confirmed", "waitlisted"):
                    return RegistrationResult(
                        "already_registered",
                        f"Already {existing['status']} for {event['title']}.",
                        ticket_code=existing["ticket_code"],
                    )

                confirmed_count = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM registrations WHERE event_id = ? AND status = 'confirmed'",
                        (event_id,),
                    ).fetchone()[0]
                )
                now = utc_now_iso()

                if confirmed_count < int(event["capacity"]):
                    ticket = _generate_ticket_code(event_id)
                    if existing:
                        conn.execute(
                            """
                            UPDATE registrations
                            SET status = 'confirmed', ticket_code = ?, created_at = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (ticket, now, now, existing["id"]),
                        )
                    else:
                        conn.execute(
                            """
                            INSERT INTO registrations (event_id, student_id, status, ticket_code, created_at, updated_at)
                            VALUES (?, ?, 'confirmed', ?, ?, ?)
                            """,
                            (event_id, student_id, ticket, now, now),
                        )
                    self.notifier.send_in_tx(
                        conn,
                        student["username"],
                        f"Seat confirmed for {event['title']}. Pass code: {ticket}.",
                    )
                    conn.execute(
                        """
                        INSERT INTO audit_logs (actor_role, actor_ref, action, target, outcome, created_at)
                        VALUES ('student', ?, 'REGISTER_SEAT', ?, 'confirmed', ?)
                        """,
                        (hash_actor_ref(student["username"]), f"event:{event_id}", now),
                    )
                    return RegistrationResult(
                        "confirmed",
                        f"Seat confirmed for {event['title']}.",
                        ticket_code=ticket,
                    )

                # Event is full -> place on FIFO waitlist
                if existing:
                    conn.execute(
                        """
                        UPDATE registrations
                        SET status = 'waitlisted', ticket_code = '', created_at = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (now, now, existing["id"]),
                    )
                    reg_id = int(existing["id"])
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO registrations (event_id, student_id, status, ticket_code, created_at, updated_at)
                        VALUES (?, ?, 'waitlisted', '', ?, ?)
                        """,
                        (event_id, student_id, now, now),
                    )
                    reg_id = int(cur.lastrowid)

                pos = int(
                    conn.execute(
                        """
                        SELECT COUNT(*) FROM registrations
                        WHERE event_id = ? AND status = 'waitlisted' AND id <= ?
                        """,
                        (event_id, reg_id),
                    ).fetchone()[0]
                )
                self.notifier.send_in_tx(
                    conn,
                    student["username"],
                    f"{event['title']} is full. Added to waitlist at position #{pos}.",
                )
                conn.execute(
                    """
                    INSERT INTO audit_logs (actor_role, actor_ref, action, target, outcome, created_at)
                    VALUES ('student', ?, 'JOIN_WAITLIST', ?, ?, ?)
                    """,
                    (hash_actor_ref(student["username"]), f"event:{event_id}", f"waitlisted:#{pos}", now),
                )
                return RegistrationResult(
                    "waitlisted",
                    f"Event full. Placed on waitlist at position #{pos}.",
                    waitlist_position=pos,
                )
        except DatabaseUnavailableError as exc:
            return RegistrationResult(
                "service_unavailable",
                f"Registration temporarily unavailable; no seat was lost or double-booked. ({exc})",
            )

    def cancel(self, event_id: int, student_id: int) -> RegistrationResult:
        """Cancel a registration and atomically promote the first waitlisted student if a seat opened."""
        try:
            with transaction(self.db_path) as conn:
                event = conn.execute(
                    "SELECT id, title FROM events WHERE id = ?",
                    (event_id,),
                ).fetchone()
                if event is None:
                    return RegistrationResult("not_found", "Event does not exist.")

                student = conn.execute(
                    "SELECT id, username FROM users WHERE id = ?",
                    (student_id,),
                ).fetchone()
                existing = conn.execute(
                    "SELECT id, status FROM registrations WHERE event_id = ? AND student_id = ?",
                    (event_id, student_id),
                ).fetchone()
                if existing is None or existing["status"] == "cancelled":
                    return RegistrationResult("not_found", "No active registration found to cancel.")

                prev_status = existing["status"]
                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE registrations
                    SET status = 'cancelled', ticket_code = '', updated_at = ?
                    WHERE id = ?
                    """,
                    (now, existing["id"]),
                )

                promoted_username: str | None = None
                if prev_status == "confirmed":
                    next_waiter = conn.execute(
                        """
                        SELECT r.id AS reg_id, u.username
                        FROM registrations r
                        JOIN users u ON u.id = r.student_id
                        WHERE r.event_id = ? AND r.status = 'waitlisted'
                        ORDER BY r.updated_at ASC, r.id ASC
                        LIMIT 1
                        """,
                        (event_id,),
                    ).fetchone()
                    if next_waiter is not None:
                        promoted_ticket = _generate_ticket_code(event_id)
                        conn.execute(
                            """
                            UPDATE registrations
                            SET status = 'confirmed', ticket_code = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (promoted_ticket, now, next_waiter["reg_id"]),
                        )
                        promoted_username = str(next_waiter["username"])
                        self.notifier.send_in_tx(
                            conn,
                            promoted_username,
                            f"Waitlist promotion: your seat for {event['title']} is now confirmed ({promoted_ticket}).",
                        )

                if student is not None:
                    self.notifier.send_in_tx(
                        conn,
                        student["username"],
                        f"Your registration for {event['title']} has been cancelled.",
                    )
                    conn.execute(
                        """
                        INSERT INTO audit_logs (actor_role, actor_ref, action, target, outcome, created_at)
                        VALUES ('student', ?, 'CANCEL_REGISTRATION', ?, ?, ?)
                        """,
                        (
                            hash_actor_ref(student["username"]),
                            f"event:{event_id}",
                            f"promoted:{hash_actor_ref(promoted_username)}" if promoted_username else "cancelled",
                            now,
                        ),
                    )

                msg = f"Cancelled registration for {event['title']}."
                if promoted_username:
                    msg += f" Promoted {promoted_username} from the waitlist."
                return RegistrationResult(
                    "cancelled",
                    msg,
                    promoted_username=promoted_username,
                )
        except DatabaseUnavailableError as exc:
            return RegistrationResult("service_unavailable", f"Cancellation unavailable: {exc}")

    def list_student_registrations(self, student_id: int) -> list[dict]:
        """Return active and waitlisted passes for a single student."""
        with read_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT r.event_id, e.title, e.category, e.venue, e.event_date,
                       r.status, r.ticket_code, r.updated_at, r.id AS reg_id
                FROM registrations r
                JOIN events e ON e.id = r.event_id
                WHERE r.student_id = ? AND r.status IN ('confirmed', 'waitlisted')
                ORDER BY e.event_date ASC
                """,
                (student_id,),
            ).fetchall()
            items: list[dict] = []
            for row in rows:
                pos = None
                if row["status"] == "waitlisted":
                    pos = int(
                        conn.execute(
                            """
                            SELECT COUNT(*) FROM registrations
                            WHERE event_id = ? AND status = 'waitlisted' AND id <= ?
                            """,
                            (row["event_id"], row["reg_id"]),
                        ).fetchone()[0]
                    )
                items.append(
                    {
                        "event_id": int(row["event_id"]),
                        "title": row["title"],
                        "category": row["category"],
                        "venue": row["venue"],
                        "event_date": row["event_date"],
                        "status": row["status"],
                        "ticket_code": row["ticket_code"],
                        "waitlist_position": pos,
                    }
                )
            return items
