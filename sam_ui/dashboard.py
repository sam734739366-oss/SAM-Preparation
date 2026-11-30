"""Operational dashboard with live service-derived Arabic summaries."""

from datetime import date
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sam_core.attendance import AttendanceService
from sam_core.employees import EmployeeService
from sam_ui.styles import normalize_western_digits
from sam_ui.widgets import (
    BasePage, DataTable, MetricCard, amount_value, arabic_date, arabic_datetime, as_rows,
    call_with_supported_kwargs, employee_rate, format_duration, format_hours,
    format_money, get_value, load_settings, metric_minutes,
)


class DashboardPage(BasePage):
    page_title = "لوحة التحكم"
    page_subtitle = "ملخص الحضور والتحضير والمستحقات لليوم الحالي"
    page_permission = "dashboard.view"
    action_labels = {
        "login_success": "تسجيل الدخول",
        "login_failed": "محاولة دخول فاشلة",
        "logout": "تسجيل الخروج",
        "admin_setup": "إعداد حساب المدير",
        "employee_add": "إضافة موظف",
        "employee_update": "تعديل موظف",
        "employee_set_active": "تغيير حالة موظف",
        "employee_delete": "حذف موظف",
        "attendance_add": "إضافة تحضير",
        "attendance_update": "تعديل تحضير",
        "attendance_delete": "حذف تحضير",
        "user_create": "إضافة مستخدم",
        "user_update": "تعديل مستخدم",
        "user_password_change": "إعادة تعيين كلمة المرور",
        "user_set_active": "تغيير حالة مستخدم",
        "backup_create": "إنشاء نسخة احتياطية",
        "backup_restore": "استعادة نسخة احتياطية",
    }

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.employees_service = EmployeeService(db, self.audit) if self.audit else None
        self.attendance_service = AttendanceService(db, self.audit) if self.audit else None
        self.settings = load_settings(db)
        self.cards = {}
        titles = (
            ("employees", "إجمالي الموظفين", "جميع الموظفين المسجلين"),
            ("present", "المسجلون اليوم", "سجلات حضور فريدة"),
            ("preparation", "ساعات التحضير", "الساعات الفعلية المسجلة"),
            ("regular", "الساعات العادية", "بعد تطبيق قاعدة الجمعة"),
            ("overtime", "الساعات الإضافية", "فوق الدوام النظامي"),
            ("dues", "إجمالي المستحقات", "العادية والإضافية معاً"),
        )
        grid = QGridLayout()
        grid.setSpacing(13)
        for index, (key, title, subtitle) in enumerate(titles):
            card = MetricCard(key, title, subtitle)
            self.cards[key] = card
            grid.addWidget(card, index // 3, index % 3)
        self.body.addLayout(grid)
        self.summary_label = QLabel()
        self.summary_label.setObjectName("page-subtitle")
        self.summary_label.setWordWrap(True)
        self.body.addWidget(self.summary_label)
        recent_header = QHBoxLayout()
        recent_title = QLabel("آخر العمليات")
        recent_title.setObjectName("page-title")
        recent_header.addWidget(recent_title)
        recent_header.addStretch()
        self.body.addLayout(recent_header)
        self.recent_table = DataTable(("التاريخ والوقت", "المستخدم", "العملية", "التفاصيل"))
        self.body.addWidget(self.recent_table, 1)
        self.refresh()

    def refresh(self, day=None):
        try:
            employees = as_rows(self.employees_service.list_employees(), "employees", "items")
            records = as_rows(self.attendance_service.list_records(), "records", "items")
            today = day or date.today()
            today_records = [record for record in records if self._record_date(record) == today]
            active_employees = [employee for employee in employees if get_value(employee, "is_active", "active", default=True)]
            present_ids = {
                get_value(record, "employee_id", "employeeId", "id_employee")
                for record in today_records
            }
            present_ids.discard(None)
            preparation_minutes = sum(self._record_minutes(record) for record in today_records)
            regular_minutes = 0.0
            overtime_minutes = 0.0
            dues = 0.0
            recorded_employee_ids = set()
            for record in today_records:
                employee_id = get_value(record, "employee_id", "employeeId", "id_employee")
                recorded_employee_ids.add(employee_id)
                record_regular = get_value(record, "regular_minutes")
                if record_regular is None:
                    record_regular = float(get_value(record, "regular_hours", default=0) or 0) * 60
                record_overtime = get_value(record, "overtime_minutes")
                if record_overtime is None:
                    record_overtime = float(get_value(record, "overtime_hours", default=0) or 0) * 60
                regular_minutes += float(record_regular or 0)
                overtime_minutes += float(record_overtime or 0)
                dues += self._record_amount(record)
            # Friday is a paid regular day even without an attendance row.
            if today.weekday() == 4:
                for employee in active_employees:
                    employee_id = get_value(employee, "id", "employee_id")
                    if employee_id not in recorded_employee_ids:
                        regular_minutes += 8 * 60
                        dues += 8 * employee_rate(employee, True, self.settings)
            currency = self.settings.get("currency", "")
            self.cards["employees"].set_value(str(len(employees)))
            self.cards["present"].set_value(str(len(present_ids)))
            self.cards["preparation"].set_value(format_duration(preparation_minutes))
            self.cards["regular"].set_value(format_duration(regular_minutes))
            self.cards["overtime"].set_value(format_duration(overtime_minutes))
            self.cards["dues"].set_value(format_money(dues, currency))
            self.summary_label.setText(
                f"{arabic_date(today)} - يوجد {len(active_employees)} موظفين نشطين، "
                f"وسُجل {len(today_records)} عمليات حضور اليوم. "
                "تُحتسب الجمعة 8 ساعات عادية تلقائياً لكل موظف."
            )
            self._load_recent_operations()
            self.clear_error()
        except Exception as error:
            from sam_ui.widgets import friendly_error
            self.show_error(f"تعذر تحميل مؤشرات لوحة التحكم. {friendly_error(error)}")

    @staticmethod
    def _record_minutes(record):
        minutes = get_value(record, "duration_minutes")
        return float(minutes or 0) if minutes is not None else metric_minutes(record)

    @staticmethod
    def _record_amount(record):
        cents = get_value(record, "total_amount_cents")
        return float(cents or 0) / 100 if cents is not None else amount_value(record)

    @staticmethod
    def _record_date(record):
        value = get_value(record, "date", "work_date", "attendance_date")
        if value is None:
            return None
        return date.fromisoformat(str(value)[:10])

    @classmethod
    def _action_label(cls, action):
        text = str(action or "—")
        return cls.action_labels.get(text, text.replace("_", " "))

    def _friendly_details(self, log):
        action = str(get_value(log, "action", default=""))
        raw = str(get_value(log, "details", "description", "message", default="—") or "—")
        data = None
        if raw.startswith("{"):
            try:
                data = json.loads(raw)
            except (ValueError, TypeError):
                data = None
        if isinstance(data, dict):
            if action in {"attendance_add", "attendance_update"}:
                parts = []
                if data.get("employee_id") is not None:
                    parts.append(f"الموظف #{data['employee_id']}")
                if data.get("work_date"):
                    parts.append(str(data["work_date"]))
                if data.get("duration_minutes") is not None:
                    parts.append(format_duration(data["duration_minutes"]))
                if data.get("total_amount_cents") is not None:
                    parts.append(format_money(float(data["total_amount_cents"]) / 100, self.settings.get("currency", "")))
                return " - ".join(parts) or "تم تحديث سجل التحضير"
            if action == "user_create":
                role_labels = {"admin": "مدير النظام", "manager": "مسؤول", "user": "مستخدم عادي", "viewer": "عرض فقط"}
                username = data.get("username", "—")
                role = role_labels.get(data.get("role"), data.get("role", "—"))
                return f"المستخدم {username} - الصلاحية {role}"
            if action == "user_update":
                return "تم تحديث بيانات المستخدم والصلاحيات"
        if action == "login_failed":
            return "بيانات الدخول غير صحيحة أو الحساب معطل"
        if action == "login_success":
            return "تم تسجيل الدخول بنجاح"
        if action == "logout":
            return "تم تسجيل الخروج"
        if action == "admin_setup" and ":" in raw:
            return f"تم إنشاء حساب المدير {raw.split(':', 1)[1].strip()}"
        if action == "employee_add":
            return raw.replace("employee_no=", "الرقم الوظيفي=").replace("full_name=", "الاسم=")
        if action in {"backup_create", "backup_restore"}:
            if "path=" in raw:
                return f"الملف: {Path(raw.split('path=', 1)[1].split(';', 1)[0]).name}"
            if "source=" in raw:
                source = raw.split("source=", 1)[1].split(";", 1)[0]
                return f"الملف: {Path(source).name}"
        return normalize_western_digits(raw)

    def _load_recent_operations(self):
        try:
            logs = as_rows(call_with_supported_kwargs(self.audit.list_logs, limit=10), "logs", "items")
            rows = []
            for log in logs:
                rows.append((
                    arabic_datetime(get_value(log, "created_at", "timestamp", "date")),
                    get_value(log, "actor", "username", "user_name", "full_name", default="—"),
                    self._action_label(get_value(log, "action", "operation", "event", default="—")),
                    self._friendly_details(log),
                ))
            self.recent_table.set_rows(rows)
        except Exception:
            self.recent_table.set_rows([("—", "—", "تعذر تحميل سجل التدقيق", "—")])
