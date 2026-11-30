"""Reusable RTL widgets, formatting, and service-boundary helpers."""

from contextlib import contextmanager
from datetime import date, datetime
import inspect
import json
from pathlib import Path

from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QBrush, QColor, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
    QProgressDialog, QPushButton, QTableView, QVBoxLayout, QWidget,
)

from sam_ui.styles import GOLD_DARK, MUTED, NAVY, normalize_western_digits

try:
    from sam_core.audit import AuditService
    from sam_core.permissions import has_permission
except ImportError:
    AuditService = None
    has_permission = None


WEEKDAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
MONTHS = (
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
)
DEFAULT_SETTINGS = {
    "organization_name": "SAM Preparation",
    "currency": "ج.م",
    "default_regular_rate": "0",
    "default_overtime_rate": "0",
    "backup_path": "",
    "appearance": "navy_gold",
    "sound_enabled": "1",
    "reduced_motion": "0",
    "auto_backup": "0",
}


def get_value(item, *names, default=None):
    if item is None:
        return default
    for name in names:
        if isinstance(item, dict) or hasattr(item, "keys"):
            try:
                if name in item.keys():
                    value = item[name]
                    if value is not None:
                        return value
            except (KeyError, TypeError, IndexError):
                pass
        if hasattr(item, name):
            value = getattr(item, name)
            if value is not None:
                return value
    return default


def as_rows(result, *keys):
    if result is None:
        return []
    if isinstance(result, (list, tuple)):
        return list(result)
    for key in keys:
        rows = get_value(result, key)
        if isinstance(rows, (list, tuple)):
            return list(rows)
    return []


def to_date(value):
    if isinstance(value, QDate):
        return value.toPython()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None or value == "":
        return date.today()
    text = str(value).strip()[:10]
    return date.fromisoformat(text)


def arabic_date(value):
    day = to_date(value)
    return normalize_western_digits(f"{WEEKDAYS[day.weekday()]}، {day.day} {MONTHS[day.month - 1]} {day.year}")


def arabic_datetime(value):
    if not value:
        return "—"
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return normalize_western_digits(
            f"{stamp.day} {MONTHS[stamp.month - 1]} {stamp.year} - {stamp:%H:%M:%S}"
        )
    except ValueError:
        return normalize_western_digits(value)


def format_number(value, decimals=2):
    try:
        return normalize_western_digits(f"{float(value):,.{decimals}f}")
    except (TypeError, ValueError):
        return normalize_western_digits(value or 0)


def format_hours(value):
    return f"{format_number(value, 2)} س"


def format_duration(minutes):
    try:
        total = max(0, int(round(float(minutes))))
    except (TypeError, ValueError):
        total = 0
    return normalize_western_digits(f"{total // 60} س {total % 60} د")


def format_money(value, currency=""):
    suffix = f" {currency}" if currency else ""
    return f"{format_number(value, 2)}{suffix}"


def setting_is_true(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on", "نعم"}


@contextmanager
def database_connection(db):
    """Accept both sqlite3 connections and Database.connection() managers."""
    connection = db.connection()
    if hasattr(connection, "__enter__") and hasattr(connection, "__exit__"):
        with connection as active_connection:
            yield active_connection
    else:
        yield connection


def load_settings(db):
    settings = dict(DEFAULT_SETTINGS)
    try:
        with database_connection(db) as connection:
            rows = connection.execute("SELECT key, value FROM settings").fetchall()
        for row in rows:
            key = get_value(row, "key")
            value = get_value(row, "value")
            if key:
                settings[str(key)] = str(value)
    except Exception:
        # Missing settings are represented by defaults; individual pages show
        # an Arabic error if a later save itself fails.
        pass
    return settings


def save_settings(db, values):
    with database_connection(db) as connection:
        for key, value in values.items():
            if isinstance(value, bool):
                value = "1" if value else "0"
            connection.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(key), str(value)),
            )


def friendly_error(error):
    text = str(error or "").strip()
    lowered = text.lower()
    if any(word in lowered for word in ("duplicate", "unique", "already exists")):
        return "السجل موجود مسبقاً. تحقق من الرقم الوظيفي أو اسم المستخدم ولا تكرر البيانات."
    if "locked" in lowered:
        return "قاعدة البيانات مشغولة حالياً. انتظر لحظة ثم أعد المحاولة."
    if any(word in lowered for word in ("inactive", "disabled", "معطل")):
        return "هذا الحساب معطل. تواصل مع مدير النظام."
    if any(word in lowered for word in ("invalid", "غير صالح", "قصيرة", "مطلوب")):
        return "البيانات المدخلة غير صالحة. راجع الحقول وحاول مرة أخرى."
    if any("\u0600" <= char <= "\u06ff" for char in text):
        return normalize_western_digits(text)
    return "تعذر إتمام العملية. تحقق من البيانات وحاول مرة أخرى."


def call_with_supported_kwargs(method, **kwargs):
    try:
        signature = inspect.signature(method)
    except (TypeError, ValueError):
        return method(**kwargs)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in signature.parameters.values()):
        return method(**kwargs)
    accepted = {key: val for key, val in kwargs.items() if key in signature.parameters}
    return method(**accepted)


def invoke_with_actor(method, actor, *args, **kwargs):
    """Adapt to core actor parameter names without weakening service checks."""
    try:
        parameters = inspect.signature(method).parameters
    except (TypeError, ValueError):
        return method(*args, **kwargs)
    for name in ("actor", "user", "actor_id", "user_id", "created_by"):
        if name in parameters:
            value = actor.id if name.endswith("_id") and hasattr(actor, "id") else actor
            kwargs[name] = value
            break
    return method(*args, **kwargs)


def audit_event(audit, user, action, details=""):
    if audit is None:
        return False
    try:
        parameters = inspect.signature(audit.log).parameters
        kwargs = {}
        for name, parameter in parameters.items():
            if name in {"actor", "user", "actor_id", "user_id", "username"}:
                kwargs[name] = user.id if name.endswith("_id") else (
                    user.username if name == "username" else user
                )
            elif name in {"action", "operation", "event", "type"}:
                kwargs[name] = action
            elif name in {"details", "description", "message", "details_json"}:
                kwargs[name] = details
        if kwargs:
            audit.log(**kwargs)
        else:
            audit.log(user, action, details)
        return True
    except Exception:
        return False


def metric_minutes(record):
    minutes = get_value(record, "duration_minutes", "minutes", "total_minutes")
    if minutes is None:
        minutes = float(get_value(record, "hours", "total_hours", default=0) or 0) * 60
    return float(minutes or 0)


def amount_value(record):
    amount = get_value(record, "amount", "total_amount", "total")
    if amount is None:
        amount = float(get_value(record, "total_amount_cents", default=0) or 0) / 100
    return float(amount or 0)


def employee_rate(employee, regular=True, settings=None):
    settings = settings or {}
    if regular:
        return float(get_value(employee, "regular_rate", "hourly_rate", default=settings.get("default_regular_rate", 0)) or 0)
    return float(get_value(employee, "overtime_rate", default=settings.get("default_overtime_rate", 0)) or 0)


def page_header(title, subtitle=""):
    frame = QFrame()
    frame.setObjectName("page-header")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(4, 2, 4, 2)
    title_label = QLabel(title)
    title_label.setObjectName("page-title")
    layout.addWidget(title_label)
    if subtitle:
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("page-subtitle")
        subtitle_label.setWordWrap(True)
        layout.addWidget(subtitle_label)
    return frame


class MetricCard(QFrame):
    def __init__(self, key, title, subtitle="", parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName(f"metric-{key}")
        layout = QVBoxLayout(self)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("metric-title")
        self.value_label = QLabel("0")
        self.value_label.setObjectName("metric-value")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("metric-subtitle")
        self.subtitle_label.setWordWrap(True)
        for widget in (self.title_label, self.value_label, self.subtitle_label):
            layout.addWidget(widget)

    def set_value(self, value):
        self.value_label.setText(normalize_western_digits(value))


class DataTable(QTableView):
    def __init__(self, headers, numeric_columns=(), parent=None):
        super().__init__(parent)
        self.headers = list(headers)
        self.numeric_columns = set(numeric_columns)
        self._model = QStandardItemModel(0, len(headers), self)
        self._model.setHorizontalHeaderLabels(headers)
        self.setModel(self._model)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.setEditTriggers(QTableView.EditTriggers.NoEditTriggers)
        self.setSortingEnabled(True)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def set_rows(self, rows, row_ids=None, friday_rows=()):
        self._model.setRowCount(0)
        friday_rows = set(friday_rows)
        for row_index, values in enumerate(rows):
            items = []
            for column, value in enumerate(values):
                item = QStandardItem(normalize_western_digits(value if value is not None else "—"))
                item.setEditable(False)
                if column in self.numeric_columns:
                    try:
                        item.setData(float(value), Qt.ItemDataRole.SortRole)
                    except (TypeError, ValueError):
                        pass
                if row_index in friday_rows:
                    item.setBackground(QBrush(QColor("#3A3527")))
                    item.setForeground(QBrush(QColor("#F2D99F")))
                items.append(item)
            if row_ids is not None:
                items[0].setData(row_ids[row_index], Qt.ItemDataRole.UserRole)
            self._model.appendRow(items)
        if self._model.rowCount():
            self.selectRow(0)

    def selected_id(self):
        index = self.currentIndex()
        if not index.isValid():
            return None
        return self._model.itemFromIndex(index.sibling(index.row(), 0)).data(Qt.ItemDataRole.UserRole)


class BasePage(QWidget):
    page_title = ""
    page_subtitle = ""
    page_permission = None

    def __init__(self, db, user, parent=None):
        super().__init__(parent)
        self.db = db
        self.user = user
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        try:
            self.audit = AuditService(db) if AuditService else None
        except Exception:
            self.audit = None
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)
        if self.page_title:
            root.addWidget(page_header(self.page_title, self.page_subtitle))
        self.error_label = QLabel()
        self.error_label.setObjectName("error-label")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)
        self.denied_label = QLabel("ليس لديك صلاحية لعرض هذه الصفحة. تواصل مع مدير النظام.")
        self.denied_label.setObjectName("error-label")
        self.denied_label.setWordWrap(True)
        self.denied_label.hide()
        root.addWidget(self.denied_label)
        self.content_widget = QWidget()
        self.body = QVBoxLayout(self.content_widget)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(13)
        root.addWidget(self.content_widget, 1)
        root.addStretch()
        if self.page_permission and not self.can(self.page_permission):
            self.content_widget.hide()
            self.denied_label.show()

    def can(self, permission):
        if has_permission is None:
            return False
        try:
            return bool(has_permission(self.user.role, permission))
        except Exception:
            return False

    def show_error(self, message):
        self.error_label.setText(normalize_western_digits(message))
        self.error_label.show()

    def clear_error(self):
        self.error_label.clear()
        self.error_label.hide()

    def show_success(self, message):
        self.clear_error()
        self.status_label = getattr(self, "status_label", None)
        if self.status_label is not None:
            self.status_label.setText(normalize_western_digits(message))
            self.status_label.setObjectName("success-label")
            self.status_label.show()


def button(text, primary=False, danger=False):
    widget = QPushButton(text)
    if primary:
        widget.setObjectName("primary-button")
    if danger:
        widget.setObjectName("danger-button")
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def button_row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for widget in widgets:
        layout.addWidget(widget)
    layout.addStretch()
    return layout


def filters_row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(9)
    for widget in widgets:
        layout.addWidget(widget, 1)
    return layout


@contextmanager
def progress(parent, message="جارٍ تنفيذ العملية، يرجى الانتظار..."):
    dialog = QProgressDialog(message, "", 0, 0, parent)
    dialog.setWindowTitle("SAM Preparation")
    dialog.setObjectName("operation-progress")
    dialog.setCancelButton(None)
    dialog.setMinimumDuration(0)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setAutoClose(True)
    dialog.show()
    QApplication.processEvents()
    try:
        yield dialog
    finally:
        dialog.close()


def confirm(parent, title, message, danger=False):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(message)
    box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
    yes = box.addButton("نعم", QMessageBox.ButtonRole.YesRole)
    box.addButton("لا", QMessageBox.ButtonRole.NoRole)
    box.setDefaultButton(yes)
    box.exec()
    return box.clickedButton() is yes


def inform(parent, title, message, error=False):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(normalize_western_digits(message))
    box.setIcon(QMessageBox.Icon.Critical if error else QMessageBox.Icon.Information)
    box.addButton("حسناً", QMessageBox.ButtonRole.AcceptRole)
    box.exec()


class FormDialog(QDialog):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(510)
        self.form = QVBoxLayout(self)


def details_text(title, pairs):
    lines = [title, "─" * 28]
    for label, value in pairs:
        lines.append(f"{label}: {normalize_western_digits(value if value not in (None, '') else '—')}")
    return "\n".join(lines)
