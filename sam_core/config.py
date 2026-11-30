from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "SAM Preparation"
APP_VERSION = "1.0.0"


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _base_dir() -> Path:
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return Path(bundle_dir).resolve()
    return Path(__file__).resolve().parent.parent


BASE_DIR = _base_dir()
RESOURCE_DIR = BASE_DIR / "resources"


def data_dir() -> Path:
    """Return the writable data root, creating it when necessary.

    Source runs keep data beside the project. Frozen builds use LocalAppData
    unless the installer/user explicitly supplies SAM_DATA_DIR.
    """

    override = os.environ.get("SAM_DATA_DIR", "").strip()
    if override:
        path = Path(override).expanduser()
    elif _is_frozen():
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        root = Path(local_app_data).expanduser() if local_app_data else Path.home() / "AppData" / "Local"
        path = root / APP_NAME
    else:
        path = BASE_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


DB_PATH = data_dir() / "database" / "sam.db"
BACKUP_DIR = data_dir() / "backups"
EXPORT_DIR = data_dir() / "exports"
LOG_DIR = data_dir() / "logs"


def resource_path(rel: str | Path) -> Path:
    """Resolve a bundled resource path without depending on the process CWD."""

    candidate = Path(rel)
    if candidate.is_absolute():
        raise ValueError("resource path must be relative")
    return RESOURCE_DIR / candidate
