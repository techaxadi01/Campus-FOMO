"""Sponsor reporting and DPDP Act 2023 privacy-preserving aggregates."""

from __future__ import annotations

from pathlib import Path

from .auth import UserContext, require_role
from .db import read_connection


class SponsorshipService:
    """Provides sponsor metrics with zero exposure of student phone numbers or emails."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = db_path

    def get_sponsor_summary(self, actor: UserContext) -> list[dict]:
        """Return anonymized event reach and sponsorship tier data."""
        require_role(actor, {"sponsor", "dean"})
        params: tuple = ()
        filter_sql = ""
        if actor.role == "sponsor":
            filter_sql = "WHERE s.sponsor_id = ?"
            params = (actor.id,)

        with read_connection(self.db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT e.id AS event_id, e.title, e.category, e.event_date, e.capacity,
                       s.tier, s.amount_inr,
                       SUM(CASE WHEN r.status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed_count,
                       SUM(CASE WHEN r.status = 'waitlisted' THEN 1 ELSE 0 END) AS waitlist_count
                FROM sponsorships s
                JOIN events e ON e.id = s.event_id
                LEFT JOIN registrations r ON r.event_id = e.id
                {filter_sql}
                GROUP BY s.id
                ORDER BY s.amount_inr DESC
                """,
                params,
            ).fetchall()

            results: list[dict] = []
            for row in rows:
                dept_rows = conn.execute(
                    """
                    SELECT u.department, COUNT(*) AS count
                    FROM registrations r
                    JOIN users u ON u.id = r.student_id
                    WHERE r.event_id = ? AND r.status = 'confirmed'
                    GROUP BY u.department
                    ORDER BY count DESC
                    """,
                    (row["event_id"],),
                ).fetchall()
                results.append(
                    {
                        "event_id": int(row["event_id"]),
                        "title": row["title"],
                        "category": row["category"],
                        "event_date": row["event_date"],
                        "capacity": int(row["capacity"]),
                        "tier": row["tier"],
                        "amount_inr": int(row["amount_inr"]),
                        "confirmed_count": int(row["confirmed_count"] or 0),
                        "waitlist_count": int(row["waitlist_count"] or 0),
                        "department_breakdown": {r["department"]: int(r["count"]) for r in dept_rows},
                    }
                )
        return results

    def get_audit_logs(self, actor: UserContext, limit: int = 50) -> list[dict]:
        """Dean-only view of anonymized system audit trail."""
        require_role(actor, {"dean"})
        with read_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT id, actor_role, actor_ref, action, target, outcome, created_at
                FROM audit_logs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
