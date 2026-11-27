"""Authentication, PBKDF2 password hashing, and role-based access control."""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .db import read_connection, transaction, utc_now_iso


@dataclass(frozen=True)
class UserContext:
    """Authenticated user identity passed across UI and services (never holds secrets/PII)."""

    id: int
    username: str
    full_name: str
    role: str
    department: str


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Hash a password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    if not password:
        raise ValueError("Password cannot be empty.")
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return digest.hex(), salt.hex()


def verify_password(password: str, stored_hash: str, salt_hex: str) -> bool:
    """Verify a password in constant time."""
    if not password or not stored_hash or not salt_hex:
        return False
    candidate_hash, _ = hash_password(password, salt_hex)
    return hmac.compare_digest(candidate_hash, stored_hash)


def authenticate(db_path: Path | str, username: str, password: str) -> UserContext | None:
    """Authenticate a user by username and password; return None on mismatch."""
    clean_user = username.strip()
    if not clean_user or not password:
        return None
    with read_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, username, full_name, role, department, password_hash, salt
            FROM users
            WHERE username = ?
            """,
            (clean_user,),
        ).fetchone()
        if row is None:
            return None
        if not verify_password(password, row["password_hash"], row["salt"]):
            return None
        return UserContext(
            id=int(row["id"]),
            username=row["username"],
            full_name=row["full_name"],
            role=row["role"],
            department=row["department"],
        )


def get_user_by_username(db_path: Path | str, username: str) -> UserContext | None:
    """Load public UserContext for quick demo switching."""
    with read_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, username, full_name, role, department
            FROM users
            WHERE username = ?
            """,
            (username,),
        ).fetchone()
        if row is None:
            return None
        return UserContext(
            id=int(row["id"]),
            username=row["username"],
            full_name=row["full_name"],
            role=row["role"],
            department=row["department"],
        )


def register_student(
    db_path: Path | str,
    username: str,
    full_name: str,
    department: str,
    phone: str,
    email: str,
    password: str,
) -> UserContext:
    """Create a new student account with salted PBKDF2 password hashing."""
    clean_user = username.strip().lower()
    if len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    pw_hash, salt = hash_password(password)
    now = utc_now_iso()
    with transaction(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO users (username, full_name, role, department, phone, email, password_hash, salt, created_at)
            VALUES (?, ?, 'student', ?, ?, ?, ?, ?, ?)
            """,
            (clean_user, full_name.strip(), department.strip(), phone.strip(), email.strip(), pw_hash, salt, now),
        )
        return UserContext(
            id=int(cur.lastrowid),
            username=clean_user,
            full_name=full_name.strip(),
            role="student",
            department=department.strip(),
        )


def require_role(user: UserContext | None, allowed_roles: Iterable[str]) -> UserContext:
    """Enforce least-privilege role authorization."""
    if user is None:
        raise PermissionError("Authentication required.")
    allowed = set(allowed_roles)
    if user.role not in allowed:
        raise PermissionError(f"Role '{user.role}' is not authorized; expected one of {sorted(allowed)}.")
    return user
