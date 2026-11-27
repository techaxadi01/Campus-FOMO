"""SQLite persistence, schema setup, transaction helpers, and demo seeding."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "campusfest.db"

_SIMULATE_OUTAGE = False


class DatabaseUnavailableError(RuntimeError):
    """Raised when the database cannot be reached or is in simulated outage mode."""


def set_simulated_outage(enabled: bool) -> None:
    """Toggle simulated database outage for failure-mode testing."""
    global _SIMULATE_OUTAGE
    _SIMULATE_OUTAGE = enabled


def is_simulated_outage() -> bool:
    """Return whether simulated database outage is active."""
    return _SIMULATE_OUTAGE


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted consistently as ISO-8601."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def hash_actor_ref(username: str) -> str:
    """Create a short non-reversible identifier for audit logs (no PII stored)."""
    digest = hashlib.sha256(username.encode("utf-8")).hexdigest()[:10]
    return f"usr_{digest}"


def _connect(db_path: Path | str) -> sqlite3.Connection:
    if _SIMULATE_OUTAGE:
        raise DatabaseUnavailableError("Database connection unavailable (simulated outage).")
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        if str(db_path) != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn
    except sqlite3.Error as exc:
        raise DatabaseUnavailableError(f"Database connection failed: {exc}") from exc


@contextmanager
def transaction(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    """Open an atomic IMMEDIATE transaction to prevent check-then-act races."""
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        if conn.in_transaction:
            conn.execute("COMMIT;")
    except DatabaseUnavailableError:
        raise
    except Exception:
        if conn.in_transaction:
            try:
                conn.execute("ROLLBACK;")
            except sqlite3.Error:
                pass
        raise
    finally:
        conn.close()


@contextmanager
def read_connection(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    """Open a read-only style connection (still enforces outage check)."""
    conn = _connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Create all tables and constraints if they do not already exist."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    conn = _connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('student', 'faculty', 'dean', 'sponsor')),
                department TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                venue TEXT NOT NULL,
                event_date TEXT NOT NULL,
                capacity INTEGER NOT NULL CHECK (capacity > 0),
                status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
                coordinator_id INTEGER NOT NULL REFERENCES users(id),
                sponsor_name TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL,
                decision_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS registrations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                status TEXT NOT NULL CHECK (status IN ('confirmed', 'waitlisted', 'cancelled')),
                ticket_code TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (event_id, student_id)
            );

            CREATE TABLE IF NOT EXISTS sponsorships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sponsor_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                tier TEXT NOT NULL CHECK (tier IN ('Title', 'Gold', 'Silver')),
                amount_inr INTEGER NOT NULL CHECK (amount_inr >= 0),
                created_at TEXT NOT NULL,
                UNIQUE (sponsor_id, event_id)
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_username TEXT NOT NULL,
                channel TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_role TEXT NOT NULL,
                actor_ref TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT NOT NULL,
                outcome TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
    finally:
        conn.close()


def _hash_pw(password: str) -> tuple[str, str]:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return digest.hex(), salt.hex()


def seed_demo_data(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Populate realistic CampusFest data once if the database is empty."""
    init_db(db_path)
    with transaction(db_path) as conn:
        existing = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if existing > 0:
            return

        now = utc_now_iso()
        demo_users = [
            ("aarav", "Aarav Kulkarni", "student", "MCA", "+91-98201-11201", "aarav.k@campus.edu"),
            ("meera", "Meera Nair", "student", "CSE", "+91-98201-11202", "meera.n@campus.edu"),
            ("ravi", "Ravi Deshmukh", "student", "MCA", "+91-98201-11203", "ravi.d@campus.edu"),
            ("asha", "Asha Iyer", "student", "IT", "+91-98201-11204", "asha.i@campus.edu"),
            ("prof_sharma", "Dr. Kavita Sharma", "faculty", "MCA", "+91-98201-20001", "k.sharma@campus.edu"),
            ("prof_menon", "Prof. Arvind Menon", "faculty", "ECE", "+91-98201-20002", "a.menon@campus.edu"),
            ("dean_rao", "Dr. Suresh Rao", "dean", "Administration", "+91-98201-30001", "dean@campus.edu"),
            ("techcorp", "Kiran Bhat (TechCorp)", "sponsor", "External", "+91-98201-40001", "kiran@techcorp.in"),
        ]

        user_ids: dict[str, int] = {}
        for username, full_name, role, dept, phone, email in demo_users:
            pw_hash, salt = _hash_pw("campusfest")
            cur = conn.execute(
                """
                INSERT INTO users (username, full_name, role, department, phone, email, password_hash, salt, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (username, full_name, role, dept, phone, email, pw_hash, salt, now),
            )
            user_ids[username] = int(cur.lastrowid)

        # Create realistic campus events, including a nearly full Hackathon (9/10 seats)
        # so the last-seat + waitlist promotion flow works immediately out of the box.
        events = [
            (
                "24-Hour Campus Hackathon",
                "Coding",
                "Main Auditorium",
                "2026-11-30 09:00",
                10,
                "approved",
                user_ids["prof_sharma"],
                "TechCorp",
                "Team build sprint on campus civic and academic tools. Strict 10-seat demo cap to showcase last-seat contention and waitlist promotion.",
            ),
            (
                "RoboWars Prelims",
                "Robotics",
                "Quadrangle Arena",
                "2026-12-01 14:00",
                40,
                "approved",
                user_ids["prof_menon"],
                "TechCorp",
                "3kg wired and wireless bot combat brackets. Safety inspection begins 60 minutes prior.",
            ),
            (
                "Systems & SE Paper Colloquium",
                "Academic",
                "Seminar Hall B",
                "2026-12-02 10:30",
                30,
                "approved",
                user_ids["prof_sharma"],
                "",
                "Student paper presentations on distributed systems, software reliability, and empirical engineering.",
            ),
            (
                "AI Governance & DPDP Workshop",
                "Workshop",
                "Lab 302",
                "2026-12-03 11:00",
                25,
                "pending",
                user_ids["prof_sharma"],
                "TechCorp",
                "Hands-on privacy audit clinic covering India's DPDP Act 2023 and secure dependency hygiene. Awaiting Dean sign-off.",
            ),
        ]

        event_ids: list[int] = []
        for ev in events:
            cur = conn.execute(
                """
                INSERT INTO events (title, category, venue, event_date, capacity, status, coordinator_id, sponsor_name, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (*ev, now),
            )
            event_ids.append(int(cur.lastrowid))

        # Pre-fill 9 out of 10 seats on the Hackathon using synthetic demo students
        # so 1 seat remains before waitlist triggers!
        filler_depts = ["CSE", "MCA", "IT", "ECE", "CSE", "IT", "MCA", "ECE", "CSE"]
        for idx, dept in enumerate(filler_depts, start=1):
            uname = f"student_{idx:02d}"
            pw_hash, salt = _hash_pw("campusfest")
            cur = conn.execute(
                """
                INSERT INTO users (username, full_name, role, department, phone, email, password_hash, salt, created_at)
                VALUES (?, ?, 'student', ?, ?, ?, ?, ?, ?)
                """,
                (
                    uname,
                    f"Demo Student {idx:02d}",
                    dept,
                    f"+91-98000-00{idx:03d}",
                    f"{uname}@campus.edu",
                    pw_hash,
                    salt,
                    now,
                ),
            )
            sid = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO registrations (event_id, student_id, status, ticket_code, created_at, updated_at)
                VALUES (?, ?, 'confirmed', ?, ?, ?)
                """,
                (event_ids[0], sid, f"CF-{event_ids[0]}-{idx:04d}", now, now),
            )

        # Pre-register Asha on RoboWars and Ravi on Systems Colloquium
        conn.execute(
            """
            INSERT INTO registrations (event_id, student_id, status, ticket_code, created_at, updated_at)
            VALUES (?, ?, 'confirmed', ?, ?, ?)
            """,
            (event_ids[1], user_ids["asha"], f"CF-{event_ids[1]}-0001", now, now),
        )
        conn.execute(
            """
            INSERT INTO registrations (event_id, student_id, status, ticket_code, created_at, updated_at)
            VALUES (?, ?, 'confirmed', ?, ?, ?)
            """,
            (event_ids[2], user_ids["ravi"], f"CF-{event_ids[2]}-0001", now, now),
        )

        # Sponsor records
        conn.execute(
            """
            INSERT INTO sponsorships (sponsor_id, event_id, tier, amount_inr, created_at)
            VALUES (?, ?, 'Title', 150000, ?)
            """,
            (user_ids["techcorp"], event_ids[0], now),
        )
        conn.execute(
            """
            INSERT INTO sponsorships (sponsor_id, event_id, tier, amount_inr, created_at)
            VALUES (?, ?, 'Gold', 75000, ?)
            """,
            (user_ids["techcorp"], event_ids[1], now),
        )

        # Initial audit entry (non-PII)
        conn.execute(
            """
            INSERT INTO audit_logs (actor_role, actor_ref, action, target, outcome, created_at)
            VALUES ('dean', ?, 'EVENT_APPROVED', 'event:1,2,3', 'success', ?)
            """,
            (hash_actor_ref("dean_rao"), now),
        )
