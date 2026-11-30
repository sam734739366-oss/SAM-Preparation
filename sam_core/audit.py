from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from typing import Any

from .database import Database
from .errors import ValidationError


class AuditService:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _actor_values(actor: Any, connection: sqlite3.Connection | None = None) -> tuple[str, int | None]:
        if actor is None:
            return "system", None
        if isinstance(actor, Mapping):
            user_id = actor.get("id")
            name = actor.get("username") or actor.get("full_name")
        elif isinstance(actor, int) and not isinstance(actor, bool):
            user_id = actor
            name = None
        else:
            user_id = getattr(actor, "id", None)
            name = getattr(actor, "username", None) or getattr(actor, "full_name", None)
            if name is None and isinstance(actor, str):
                name = actor
        if name is None and user_id is not None and connection is not None:
            row = connection.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
            name = row[0] if row else f"user:{user_id}"
        return str(name or user_id or "system"), user_id

    def _log_in_connection(
        self,
        connection: sqlite3.Connection,
        actor: Any,
        action: str,
        entity: str = "",
        entity_id: Any = None,
        details: str = "",
    ) -> int:
        if not isinstance(action, str) or not action.strip():
            raise ValidationError("audit action is required")
        actor_name, user_id = self._actor_values(actor, connection)
        cursor = connection.execute(
            """
            INSERT INTO audit_logs (user_id, actor, action, entity, entity_id, details)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                actor_name,
                action.strip(),
                str(entity or ""),
                None if entity_id is None else str(entity_id),
                str(details or ""),
            ),
        )
        return int(cursor.lastrowid)

    def log(
        self, actor: Any, action: str, entity: str = "", entity_id: Any = None, details: str = ""
    ) -> int:
        with self.db.connection() as connection:
            return self._log_in_connection(connection, actor, action, entity, entity_id, details)

    def list_logs(self, search: str = "", limit: int = 1000) -> list[dict]:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
            raise ValidationError("limit must be a positive integer")
        search = str(search or "").strip()
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        where = """
            WHERE actor LIKE ? ESCAPE '\\'
               OR action LIKE ? ESCAPE '\\'
               OR entity LIKE ? ESCAPE '\\'
               OR COALESCE(entity_id, '') LIKE ? ESCAPE '\\'
               OR details LIKE ? ESCAPE '\\'
        """ if search else ""
        parameters: list[Any] = [pattern] * 5 if search else []
        parameters.append(limit)
        with self.db.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT id, timestamp, user_id, actor, action, entity, entity_id, details
                FROM audit_logs
                {where}
                ORDER BY id DESC
                LIMIT ?
                """,
                parameters,
            ).fetchall()
        return [dict(row) for row in rows]
