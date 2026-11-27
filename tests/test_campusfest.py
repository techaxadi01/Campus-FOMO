"""Verification suite covering normal, boundary, waitlist, concurrency, failure, RBAC, and privacy."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from campusfest.approval import ApprovalService
from campusfest.auth import authenticate, get_user_by_username, register_student
from campusfest.db import init_db, set_simulated_outage, transaction, utc_now_iso
from campusfest.estimation import brooks_communication_paths, cocomo2_estimate
from campusfest.notifier import SQLiteNotifier
from campusfest.registration import RegistrationService, SafeEvent
from campusfest.sponsorship import SponsorshipService


class CampusFestTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_campusfest.db"
        set_simulated_outage(False)
        init_db(self.db_path)
        self.notifier = SQLiteNotifier(self.db_path)
        self.reg_svc = RegistrationService(self.db_path, notifier=self.notifier)
        self.approval_svc = ApprovalService(self.db_path, notifier=self.notifier)
        self.sponsor_svc = SponsorshipService(self.db_path)

        # Seed minimal actors directly via auth/db helpers
        self.faculty = self._create_user("prof_a", "Prof A", "faculty", "MCA", "9999900001", "profa@campus.edu")
        self.other_faculty = self._create_user("prof_b", "Prof B", "faculty", "CSE", "9999900002", "profb@campus.edu")
        self.dean = self._create_user("dean_1", "Dean One", "dean", "Admin", "9999900003", "dean@campus.edu")
        self.sponsor = self._create_user("sponsor_1", "Acme Corp", "sponsor", "External", "9999900004", "hr@acme.in")

        self.students = [
            register_student(
                self.db_path,
                f"stu_{i:02d}",
                f"Student {i:02d}",
                "MCA" if i % 2 == 0 else "CSE",
                f"+91-90000-{i:05d}",
                f"stu{i:02d}@campus.edu",
                "secret123",
            )
            for i in range(1, 6)
        ]

    def tearDown(self) -> None:
        set_simulated_outage(False)
        self._tmp.cleanup()

    def _create_user(
        self, username: str, full_name: str, role: str, dept: str, phone: str, email: str
    ):
        from campusfest.auth import hash_password

        pw_hash, salt = hash_password("secret123")
        with transaction(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO users (username, full_name, role, department, phone, email, password_hash, salt, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (username, full_name, role, dept, phone, email, pw_hash, salt, utc_now_iso()),
            )
        return get_user_by_username(self.db_path, username)

    def _create_approved_event(self, capacity: int = 100) -> int:
        ev_id = self.approval_svc.propose_event(
            actor=self.faculty,
            title="Hackathon Finals",
            category="Coding",
            venue="Auditorium",
            event_date="2026-12-10 09:00",
            capacity=capacity,
            description="24h sprint",
            sponsor_name="Acme Corp",
        )
        self.approval_svc.review_event(self.dean, ev_id, "approved")
        return ev_id

    def test_normal_registration_and_ticket(self) -> None:
        ev_id = self._create_approved_event(capacity=20)
        res = self.reg_svc.register(ev_id, self.students[0].id)
        self.assertEqual(res.outcome, "confirmed")
        self.assertTrue(res.ticket_code.startswith(f"CF-{ev_id}-"))

    def test_boundary_last_seat_and_waitlist(self) -> None:
        ev_id = self._create_approved_event(capacity=2)
        r1 = self.reg_svc.register(ev_id, self.students[0].id)
        r2 = self.reg_svc.register(ev_id, self.students[1].id)
        r3 = self.reg_svc.register(ev_id, self.students[2].id)
        self.assertEqual(r1.outcome, "confirmed")
        self.assertEqual(r2.outcome, "confirmed")
        self.assertEqual(r3.outcome, "waitlisted")
        self.assertEqual(r3.waitlist_position, 1)

    def test_cancel_promotes_first_waitlisted_student(self) -> None:
        ev_id = self._create_approved_event(capacity=1)
        r1 = self.reg_svc.register(ev_id, self.students[0].id)
        r2 = self.reg_svc.register(ev_id, self.students[1].id)
        r3 = self.reg_svc.register(ev_id, self.students[2].id)
        self.assertEqual(r1.outcome, "confirmed")
        self.assertEqual(r2.waitlist_position, 1)
        self.assertEqual(r3.waitlist_position, 2)

        cancel_res = self.reg_svc.cancel(ev_id, self.students[0].id)
        self.assertEqual(cancel_res.outcome, "cancelled")
        self.assertEqual(cancel_res.promoted_username, self.students[1].username)

        passes_s2 = self.reg_svc.list_student_registrations(self.students[1].id)
        self.assertEqual(passes_s2[0]["status"], "confirmed")
        notes_s2 = self.notifier.list_for_user(self.students[1].username)
        self.assertTrue(any("Waitlist promotion" in n.message for n in notes_s2))

    def test_concurrent_last_seat_race_prevented(self) -> None:
        # 50 threads racing for 1 remaining seat in SQLite atomic transaction
        extra_students = [
            register_student(
                self.db_path,
                f"stu_{i:02d}",
                f"Student {i:02d}",
                "MCA" if i % 2 == 0 else "CSE",
                f"+91-90000-{i:05d}",
                f"stu{i:02d}@campus.edu",
                "secret123",
            )
            for i in range(6, 56)
        ]
        all_students = self.students + extra_students
        ev_id = self._create_approved_event(capacity=5)
        for i in range(4):
            self.reg_svc.register(ev_id, all_students[i].id)

        racers = all_students[4:54]  # 50 students
        barrier = threading.Barrier(len(racers))
        outcomes: list[str] = []
        lock = threading.Lock()

        def attempt(stu_id: int) -> None:
            barrier.wait()
            res = self.reg_svc.register(ev_id, stu_id)
            with lock:
                outcomes.append(res.outcome)

        threads = [threading.Thread(target=attempt, args=(s.id,)) for s in racers]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(outcomes.count("confirmed"), 1)
        self.assertEqual(outcomes.count("waitlisted"), 49)

        # Also verify in-memory SafeEvent invariant
        safe = SafeEvent(capacity=100, delay_s=0.001)
        for i in range(99):
            safe.register(f"pre_{i}")
        b2 = threading.Barrier(50)

        def hit_safe(idx: int) -> None:
            b2.wait()
            safe.register(f"race_{idx}")

        t_safe = [threading.Thread(target=hit_safe, args=(i,)) for i in range(50)]
        for t in t_safe:
            t.start()
        for t in t_safe:
            t.join()
        self.assertEqual(len(safe.registered), 100)
        self.assertEqual(len(safe.waitlist), 49)

    def test_database_outage_degrades_gracefully(self) -> None:
        ev_id = self._create_approved_event(capacity=10)
        set_simulated_outage(True)
        res = self.reg_svc.register(ev_id, self.students[0].id)
        self.assertEqual(res.outcome, "service_unavailable")

    def test_rbac_approval_and_password_hashing(self) -> None:
        # Authentication works and rejects wrong password
        self.assertIsNotNone(authenticate(self.db_path, self.students[0].username, "secret123"))
        self.assertIsNone(authenticate(self.db_path, self.students[0].username, "wrongpass"))

        # Unapproved event blocks registration
        pending_id = self.approval_svc.propose_event(
            actor=self.faculty,
            title="Pending Summit",
            category="Academic",
            venue="Hall 2",
            event_date="2026-12-15 11:00",
            capacity=30,
            description="Pending review",
        )
        res = self.reg_svc.register(pending_id, self.students[0].id)
        self.assertEqual(res.outcome, "rejected_unapproved")

        # Faculty cannot approve events or read another faculty's roster
        with self.assertRaises(PermissionError):
            self.approval_svc.review_event(self.faculty, pending_id, "approved")
        with self.assertRaises(PermissionError):
            self.approval_svc.get_coordinator_roster(self.other_faculty, pending_id)

    def test_dpdp_privacy_sponsor_and_audit_logs(self) -> None:
        ev_id = self._create_approved_event(capacity=10)
        self.reg_svc.register(ev_id, self.students[0].id)
        with transaction(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO sponsorships (sponsor_id, event_id, tier, amount_inr, created_at)
                VALUES (?, ?, 'Title', 100000, ?)
                """,
                (self.sponsor.id, ev_id, utc_now_iso()),
            )
        summary = self.sponsor_svc.get_sponsor_summary(self.sponsor)
        serialized = str(summary)
        self.assertNotIn("+91-90000", serialized)
        self.assertNotIn("@campus.edu", serialized)

        logs = self.sponsor_svc.get_audit_logs(self.dean)
        log_blob = str(logs)
        self.assertNotIn("+91-90000", log_blob)
        self.assertNotIn("stu_01", log_blob)

    def test_cocomo2_and_brooks_math(self) -> None:
        est = cocomo2_estimate(3.0)
        self.assertAlmostEqual(est.effort_person_months, 10.68, places=1)
        self.assertAlmostEqual(est.schedule_months, 7.8, places=1)
        self.assertEqual(brooks_communication_paths(4), 6)
        self.assertEqual(brooks_communication_paths(10), 45)


if __name__ == "__main__":
    unittest.main()
