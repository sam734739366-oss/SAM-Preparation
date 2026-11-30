"""Strictly read-only Arabic audit log viewer."""

import json
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDateEdit, QLabel, QLineEdit

from sam_ui.widgets import (
    BasePage, DataTable, arabic_datetime, as_rows, button, button_row,
    call_with_supported_kwargs, filters_row, friendly_error, get_value,
)


class AuditPage(BasePage):
    page_title = "سجل التدقيق"
    page_subtitle = "سجل للقراءة فقط يوضح المستخدم والوقت والعملية وتفاصيلها"
    page_permission = "audit.view"

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("بحث في المستخدم أو العملية أو التفاصيل...")
        self.from_date = QDateEdit()
        self.from_date.setCalendarPopup(True)
        self.from_date.setDisplayFormat("dd/MM/yyyy")
        self.from_date.setDate(QDate(2000, 1, 1))
        self.to_date = QDateEdit()
        self.to_date.setCalendarPopup(True)
        self.to_date.setDisplayFormat("dd/MM/yyyy")
        self.to_date.setDate(QDate(2100, 12, 31))
        self.body.addLayout(filters_row(self.search_edit, self.from_date, self.to_date))
        self.refresh_button = button("تحديث السجل")
        self.refresh_button.clicked.connect(self.load_logs)
        self.body.addLayout(button_row(self.refresh_button))
        self.table = DataTable(("التاريخ والوقت", "المستخدم", "نوع العملية", "التفاصيل"))
        self.body.addWidget(self.table, 1)
        self.count_label = QLabel("لا يسمح لأي مستخدم بتعديل أو حذف سجل التدقيق من الواجهة.")
        self.count_label.setObjectName("muted")
        self.body.addWidget(self.count_label)
        self.search_edit.textChanged.connect(self.load_logs)
        self.from_date.dateChanged.connect(self.load_logs)
        self.to_date.dateChanged.connect(self.load_logs)
        self.load_logs()

    def load_logs(self):
        if not self.can("audit.view"):
            return
        try:
            logs = as_rows(call_with_supported_kwargs(self.audit.list_logs, limit=1000), "logs", "items")
            query = self.search_edit.text().strip().lower()
            rows = []
            for log in logs:
                stamp = get_value(log, "created_at", "timestamp", "date", default="")
                date_text = str(stamp)[:10]
                if date_text:
                    log_date = QDate.fromString(date_text, "yyyy-MM-dd")
                    if log_date.isValid() and (log_date < self.from_date.date() or log_date > self.to_date.date()):
                        continue
                actor = get_value(log, "actor", "username", "user_name", "full_name", "user", default="—")
                action = get_value(log, "action", "operation", "event", "type", default="—")
                details = get_value(log, "details", "description", "message", default="—")
                if isinstance(details, (dict, list)):
                    details = json.dumps(details, ensure_ascii=False)
                searchable = f"{actor} {action} {details} {stamp}".lower()
                if query and query not in searchable:
                    continue
                rows.append((arabic_datetime(stamp), actor, action, details))
            self.table.set_rows(rows)
            self.count_label.setText(f"عرض {len(rows)} من {len(logs)} عملية - السجل للقراءة فقط.")
            self.clear_error()
        except Exception as error:
            self.show_error(f"تعذر تحميل سجل التدقيق. {friendly_error(error)}")
