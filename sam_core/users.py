from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from collections.abc import Mapping
from typing import Any

from .audit import AuditService
from .database import Database
from .errors import ConflictError, NotFoundError, ValidationError
from .models import User
from .permissions import ROLES, require_permission

_PBKDF2_ITERATIONS = 600_000
_EASTERN_DIGITS = frozenset("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")
_USER_DATA_KEYS = frozenset({"full_name", "username", "password", "role", "is_active"})
_UPDATE_KEYS = frozenset({"full_name", "username", "role", "is_active"})


def _clean_text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text")
    text = value.strip()
    if not text:
        raise ValidationError(f"{field} is required")
    if len(text) > max_length:
        raise ValidationError(f"{field} is too long")
    if any(character in _EASTERN_DIGITS for character in text):
        raise ValidationError(f"{field} must use Western digits only")
    return text


def _validate_username(value: Any) -> str:
    username = _clean_text(value, "username", 50)
    if len(username) < 3 or re.fullmatch(r"[^\W]+(?:[._-][^\W]+)*", username, flags=re.UNICODE) is None:
        raise ValidationError("username must be at least 3 characters and contain only letters, digits, '.', '_' or '-'")
    return username


def _validate_password(value: Any) -> str:
    if not isinstance(value, str):
        raise ValidationError("password must be text")
    if len(value) < 8 or len(value) > 256 or not value.strip():
        raise ValidationError("password must be 8 to 256 non-blank characters")
    return value


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return "$".join(
        (
            "pbkdf2_sha256",
            str(_PBKDF2_ITERATIONS),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        )
    )


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations_text, salt_text, digest_text = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        if iterations < 100_000 or iterations > 2_000_000:
            return False
        salt = base64.b64decode(salt_text, validate=True)
        expected = base64.b64decode(digest_text, validate=True)
        if len(salt) < 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, base64.binascii.Error):
        return False


def _user_from_row(row: sqlite3.Row | Mapping[str, Any]) -> User:
    return User(
        id=int(row["id"]),
        username=str(row["username"]),
        full_name=str(row["full_name"]),
        role=str(row["role"]),
        is_active=bool(row["is_active"]),
    )


def _user_dict(row: sqlite3.Row | Mapping[str, Any]) -> dict:
    result = dict(row)
    result.pop("password_hash", None)
    result["is_active"] = bool(result["is_active"])
    return result


def _ensure_active_admin_remains(
    connection: sqlite3.Connection, existing: Mapping[str, Any], changes: Mapping[str, Any]
) -> None:
    was_active_admin = existing["role"] == "admin" and bool(existing["is_active"])
    remains_active_admin = (
        changes.get("role", existing["role"]) == "admin"
        and bool(changes.get("is_active", existing["is_active"]))
    )
    if was_active_admin and not remains_active_admin:
        active_admins = int(
            connection.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1").fetchone()[0]
        )
        if active_admins <= 1:
            raise ConflictError("at least one active administrator is required")


class UserService:
    def __init__(self, db: Database, audit: AuditService):
        self.db = db
        self.audit = audit

    def count_users(self) -> int:
        with self.db.connection() as connection:
            return int(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    def setup_first_admin(self, full_name: str, username: str, password: str) -> User:
        clean_name = _clean_text(full_name, "full_name", 200)
        clean_username = _validate_username(username)
        clean_password = _validate_password(password)
        password_hash = _hash_password(clean_password)
        try:
            with self.db.connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None:
                    raise ConflictError("first administrator has already been configured")
                cursor = connection.execute(
                    """
                    INSERT INTO users (username, full_name, role, is_active, password_hash)
                    VALUES (?, ?, 'admin', 1, ?)
                    """,
                    (clean_username, clean_name, password_hash),
                )
                user_id = int(cursor.lastrowid)
                self.audit._log_in_connection(
                    connection,
                    "setup",
                    "admin_setup",
                    "user",
                    user_id,
                    f"first administrator created: {clean_username}",
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("username already exists") from exc
        return User(user_id, clean_username, clean_name, "admin", True)

    def authenticate(self, username: str, password: str) -> User | None:
        if not isinstance(username, str) or not isinstance(password, str):
            return None
        clean_username = username.strip()
        with self.db.connection() as connection:
            row = connection.execute(
                "SELECT * FROM users WHERE username = ? COLLATE NOCASE", (clean_username,)
            ).fetchone()
        valid = row is not None and bool(row["is_active"]) and _verify_password(password, row["password_hash"])
        if not valid:
            self.audit.log(
                clean_username or "unknown",
                "login_failed",
                "user",
                row["id"] if row is not None else None,
                "invalid credentials or inactive account",
            )
            return None
        user = _user_from_row(row)
        with self.db.connection() as connection:
            connection.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?", (user.id,))
            self.audit._log_in_connection(connection, user, "login_success", "user", user.id, "login succeeded")
        return user

    def create_user(self, data: Mapping[str, Any], actor: Any) -> int:
        require_permission(actor, "users.manage", db=self.db)
        if not isinstance(data, Mapping):
            raise ValidationError("user data must be a mapping")
        unknown = set(data) - _USER_DATA_KEYS
        if unknown:
            raise ValidationError(f"unknown user fields: {', '.join(sorted(map(str, unknown)))}")
        for required in ("full_name", "username", "password", "role"):
            if required not in data:
                raise ValidationError(f"{required} is required")
        full_name = _clean_text(data["full_name"], "full_name", 200)
        username = _validate_username(data["username"])
        password = _validate_password(data["password"])
        role = data["role"]
        if role not in ROLES:
            raise ValidationError("invalid role")
        is_active = data.get("is_active", True)
        if not isinstance(is_active, bool):
            raise ValidationError("is_active must be a boolean")
        password_hash = _hash_password(password)
        try:
            with self.db.connection() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO users (username, full_name, role, is_active, password_hash)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (username, full_name, role, int(is_active), password_hash),
                )
                user_id = int(cursor.lastrowid)
                self.audit._log_in_connection(
                    connection,
                    actor,
                    "user_create",
                    "user",
                    user_id,
                    json.dumps({"username": username, "role": role, "is_active": is_active}, ensure_ascii=False),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("username already exists") from exc
        return user_id

    def update_user(self, id: int, data: Mapping[str, Any], actor: Any) -> None:
        require_permission(actor, "users.manage", db=self.db)
        user_id = id
        if not isinstance(data, Mapping):
            raise ValidationError("user data must be a mapping")
        unknown = set(data) - _UPDATE_KEYS
        if unknown:
            raise ValidationError(f"unknown or unsupported user fields: {', '.join(sorted(map(str, unknown)))}")
        if not data:
            raise ValidationError("no user changes supplied")
        values: dict[str, Any] = {}
        for key, value in data.items():
            if key == "full_name":
                values[key] = _clean_text(value, key, 200)
            elif key == "username":
                values[key] = _validate_username(value)
            elif key == "role":
                if value not in ROLES:
                    raise ValidationError("invalid role")
                values[key] = value
            elif key == "is_active":
                if not isinstance(value, bool):
                    raise ValidationError("is_active must be a boolean")
                values[key] = int(value)
        try:
            with self.db.connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                existing = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                if existing is None:
                    raise NotFoundError("user not found")
                _ensure_active_admin_remains(connection, existing, values)
                assignments = ", ".join(f"{key} = ?" for key in values)
                connection.execute(
                    f"UPDATE users SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (*values.values(), user_id),
                )
                changes = {key: {"old": existing[key], "new": value} for key, value in values.items()}
                self.audit._log_in_connection(
                    connection,
                    actor,
                    "user_update",
                    "user",
                    user_id,
                    json.dumps(changes, ensure_ascii=False, sort_keys=True),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("username already exists") from exc

    def set_password(self, id: int, new_password: str, actor: Any) -> None:
        require_permission(actor, "users.manage", db=self.db)
        user_id = id
        password_hash = _hash_password(_validate_password(new_password))
        with self.db.connection() as connection:
            existing = connection.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
            if existing is None:
                raise NotFoundError("user not found")
            connection.execute(
                "UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (password_hash, user_id),
            )
            self.audit._log_in_connection(connection, actor, "user_password_change", "user", user_id, "password reset")

    def set_active(self, id: int, is_active: bool, actor: Any) -> None:
        require_permission(actor, "users.manage", db=self.db)
        user_id = id
        if not isinstance(is_active, bool):
            raise ValidationError("is_active must be a boolean")
        with self.db.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if existing is None:
                raise NotFoundError("user not found")
            values = {"is_active": int(is_active)}
            _ensure_active_admin_remains(connection, existing, values)
            connection.execute(
                "UPDATE users SET is_active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (int(is_active), user_id),
            )
            self.audit._log_in_connection(
                connection, actor, "user_set_active", "user", user_id, f"is_active={is_active}"
            )

    def list_users(self) -> list[dict]:
        with self.db.connection() as connection:
            rows = connection.execute("SELECT * FROM users ORDER BY username COLLATE NOCASE, id").fetchall()
        return [_user_dict(row) for row in rows]

    def get_user(self, id: int) -> dict | None:
        user_id = id
        with self.db.connection() as connection:
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user_dict(row) if row is not None else None

    def logout(self, actor: Any) -> None:
        if isinstance(actor, Mapping):
            user_id = actor.get("id")
        else:
            user_id = getattr(actor, "id", None)
        self.audit.log(actor, "logout", "user", user_id, "logout")
