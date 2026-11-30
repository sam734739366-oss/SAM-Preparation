from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .audit import AuditService
from .database import BUSY_TIMEOUT_MS, SUPPORTED_SCHEMA_VERSION, Database
from .errors import ConflictError, ValidationError
from .permissions import require_permission

_EASTERN_DIGITS = frozenset("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")
_INVALID_FILENAME_CHARS = frozenset('<>:"/\\|?*')
_REQUIRED_TABLES = frozenset({"employees", "users", "attendance", "audit_logs", "settings"})


class BackupService:
    def __init__(self, db: Database, backup_dir: str | Path):
        self.db = db
        self.backup_dir = Path(backup_dir).expanduser().resolve()
        self.audit = AuditService(db)

    @staticmethod
    def _label(value: str) -> str:
        label = str(value or "").strip()
        if any(character in _EASTERN_DIGITS for character in label):
            raise ValidationError("backup labels must use Western digits only")
        label = "".join("_" if character in _INVALID_FILENAME_CHARS else character for character in label)
        label = label.strip(" ._")[:60]
        return label

    def _new_path(self, label: str) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        suffix = f"_{label}" if label else ""
        path = self.backup_dir / f"sam_backup_{timestamp}{suffix}.db"
        if path.exists():
            path = self.backup_dir / f"sam_backup_{timestamp}_{uuid.uuid4().hex}{suffix}.db"
        return path

    @staticmethod
    def _validate_connection(connection: sqlite3.Connection) -> bool:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if not 1 <= version <= SUPPORTED_SCHEMA_VERSION:
            return False
        tables = {
            str(row[0])
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if not _REQUIRED_TABLES <= tables:
            return False
        rows = connection.execute("PRAGMA integrity_check").fetchall()
        return (
            len(rows) == 1
            and str(rows[0][0]).lower() == "ok"
            and connection.execute("PRAGMA foreign_key_check").fetchone() is None
        )

    def create_backup(self, actor: Any, label: str = "") -> str:
        require_permission(actor, "backup.create", db=self.db)
        clean_label = self._label(label)
        path = self._new_path(clean_label)
        try:
            with self.db.connection() as source:
                destination = sqlite3.connect(str(path))
                try:
                    source.backup(destination)
                finally:
                    destination.close()
            if not self.verify_backup(str(path)):
                raise ConflictError("SQLite did not create a valid backup")
        except Exception:
            path.unlink(missing_ok=True)
            raise
        self.audit.log(
            actor,
            "backup_create",
            "backup",
            None,
            f"path={path}; label={clean_label}",
        )
        return str(path)

    def list_backups(self) -> list[dict]:
        if not self.backup_dir.exists():
            return []
        items = []
        for path in self.backup_dir.glob("sam_backup_*.db"):
            if not path.is_file():
                continue
            stat = path.stat()
            items.append(
                {
                    "name": path.name,
                    "path": str(path.resolve()),
                    "size_bytes": stat.st_size,
                    "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                }
            )
        return sorted(items, key=lambda item: item["created_at"], reverse=True)

    def verify_backup(self, path: str | Path) -> bool:
        candidate = Path(path).expanduser()
        if not candidate.is_file():
            return False
        try:
            connection = sqlite3.connect(f"{candidate.resolve().as_uri()}?mode=ro", uri=True)
            try:
                return self._validate_connection(connection)
            finally:
                connection.close()
        except sqlite3.Error:
            return False

    def restore_backup(self, path: str | Path, actor: Any) -> str:
        require_permission(actor, "backup.restore", db=self.db)
        source = Path(path).expanduser().resolve()
        if not self.verify_backup(source):
            raise ValidationError("backup failed SQLite integrity validation")

        pre_restore_path = self.create_backup(actor, label="before_restore")

        source_connection = sqlite3.connect(
            f"{source.as_uri()}?mode=ro", uri=True, timeout=BUSY_TIMEOUT_MS / 1000
        )
        try:
            source_connection.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
            with self.db.connection() as connection:
                connection.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
                source_connection.backup(connection)
                if not self._validate_connection(connection):
                    raise ValidationError("restored database failed SQLite validation")
        finally:
            source_connection.close()

        self.audit.log(
            actor,
            "backup_restore",
            "backup",
            None,
            f"source={source}; pre_restore_backup={pre_restore_path}",
        )
        return str(self.db.path)
