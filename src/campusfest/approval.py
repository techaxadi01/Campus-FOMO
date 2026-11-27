"""Faculty event proposals and Dean approval workflow."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

from .auth import UserContext, require_role
from .db import hash_actor_ref, read_connection, transaction, utc_now_iso
from .notifier import SQLiteNotifier


def _validate_iso_datetime(value: str) -> str:
    clean = value.strip()
    datetime.strptime(clean, "%Y-%m-%d %H:%M")
    return clean


class ApprovalService:
    """Manages event lifecycle from faculty proposal through Dean sign-off."""

    def __init__(self, db_path: Path | str, notifier: SQLiteNotifier | None = None) -> None:
        self.db_path = db_path
        self.notifier = notifier or SQLiteNotifier(db_path)

    def propose_event(
        self,
        actor: UserContext,
        title: str,
        category: str,
        venue: str,
        event_date: str,
        capacity: int,
        description: str,
        sponsor_name: str = "",
    ) -> int:
        """Create a pending event proposal (faculty or dean only)."""
        require_role(actor, {"faculty", "dean"})
        if not title.strip() or not venue.strip():
            raise ValueError("Event title and venue are required.")
        if capacity <= 0:
            raise ValueError("Capacity must be a positive integer.")
        formatted_date = _validate_iso_datetime(event_date)
        now = utc_now_iso()

        with transaction(self.db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO events (title, category, venue, event_date, capacity, status, coordinator_id, sponsor_name, description, created_at)
                VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
                """,
                (
                    title.strip(),
                    category.strip(),
                    venue.strip(),
                    formatted_date,
                    int(capacity),
                    actor.id,
                    sponsor_name.strip(),
                    description.strip(),
                    now,
                ),
            )
            event_id = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO audit_logs (actor_role, actor_ref, action, target, outcome, created_at)
                VALUES (?, ?, 'EVENT_PROPOSED', ?, 'pending', ?)
                """,
                (actor.role, hash_actor_ref(actor.username), f"event:{event_id}", now),
            )
            return event_id

    def review_event(
        self,
        actor: UserContext,
        event_id: int,
        decision: Literal["approved", "rejected"],
        reason: str = "",
    ) -> None:
        """Approve or reject a pending event (Dean only)."""
        require_role(actor, {"dean"})
        if decision not in ("approved", "rejected"):
            raise ValueError("Decision must be 'approved' or 'rejected'.")
        now = utc_now_iso()

        with transaction(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT e.id, e.title, u.username AS coordinator_username
                FROM events e
                JOIN users u ON u.id = e.coordinator_id
                WHERE e.id = ?
                """,
                (event_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Event {event_id} not found.")

            conn.execute(
                "UPDATE events SET status = ?, decision_note = ? WHERE id = ?",
                (decision, reason.strip(), event_id),
            )
            note_suffix = f" Note: {reason.strip()}" if reason.strip() else ""
            self.notifier.send_in_tx(
                conn,
                row["coordinator_username"],
                f"Dean marked '{row['title']}' as {decision.upper()}.{note_suffix}",
            )
            conn.execute(
                """
                INSERT INTO audit_logs (actor_role, actor_ref, action, target, outcome, created_at)
                VALUES ('dean', ?, 'EVENT_REVIEWED', ?, ?, ?)
                """,
                (hash_actor_ref(actor.username), f"event:{event_id}", decision, now),
            )

    def list_events(self, include_unapproved: bool = False) -> list[dict]:
        """List events with live confirmed and waitlisted counts."""
        where_clause = "" if include_unapproved else "WHERE e.status = 'approved'"
        with read_connection(self.db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT e.id, e.title, e.category, e.venue, e.event_date, e.capacity,
                       e.status, e.coordinator_id, u.full_name AS coordinator_name,
                       e.sponsor_name, e.description, e.decision_note,
                       SUM(CASE WHEN r.status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed_count,
                       SUM(CASE WHEN r.status = 'waitlisted' THEN 1 ELSE 0 END) AS waitlist_count
                FROM events e
                JOIN users u ON u.id = e.coordinator_id
                LEFT JOIN registrations r ON r.event_id = e.id
                {where_clause}
                GROUP BY e.id
                ORDER BY e.event_date ASC, e.id ASC
                """
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "title": r["title"],
                "category": r["category"],
                "venue": r["venue"],
                "event_date": r["event_date"],
                "capacity": int(r["capacity"]),
                "status": r["status"],
                "coordinator_id": int(r["coordinator_id"]),
                "coordinator_name": r["coordinator_name"],
                "sponsor_name": r["sponsor_name"],
                "description": r["description"],
                "decision_note": r["decision_note"],
                "confirmed_count": int(r["confirmed_count"] or 0),
                "waitlist_count": int(r["waitlist_count"] or 0),
            }
            for r in rows
        ]

    def get_coordinator_roster(self, actor: UserContext, event_id: int) -> list[dict]:
        """Return confirmed/waitlisted students for an event owned by the faculty coordinator (or Dean)."""
        require_role(actor, {"faculty", "dean"})
        with read_connection(self.db_path) as conn:
            ev = conn.execute("SELECT coordinator_id FROM events WHERE id = ?", (event_id,)).fetchone()
            if ev is None:
                return []
            if actor.role == "faculty" and int(ev["coordinator_id"]) != actor.id:
                raise PermissionError("Coordinators may only view rosters for their own events.")
            rows = conn.execute(
                """
                SELECT u.username, u.full_name, u.department, r.status, r.ticket_code, r.updated_at
                FROM registrations r
                JOIN users u ON u.id = r.student_id
                WHERE r.event_id = ? AND r.status IN ('confirmed', 'waitlisted')
                ORDER BY CASE r.status WHEN 'confirmed' THEN 0 ELSE 1 END, r.id ASC
                """,
                (event_id,),
            ).fetchall()
        return [dict(r) for r in rows]
