"""Searchable attendance records with edit, details, and confirmed deletion."""

from datetime import datetime
from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import QComboBox, QDateEdit, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from sam_core.attendance import AttendanceService
from sam_core.employees import EmployeeService
from sam_ui.styles import normalize_western_digits
from sam_ui.widgets import (
    BasePage, DataTable, FormDialog, amount_value, arabic_date, as_rows, button, button_row,
    confirm, details_text, filters_row, format_duration, format_money,
    format_number, friendly_error, get_value, inform, load_settings,
    metric_minutes, progress,
)
from sam_ui.attendance_page import AttendanceEditor


def display_time(value):
    if value is None:
        return "—"
    text = normalize_western_digits(value)
    try:
        parsed = datetime.strptime(text, "%H:%M")
    except ValueError:
        return text
    hour = parsed.hour % 12 or 12
    period = "مساءً" if parsed.hour >= 12 else "صباحاً"
    return f"{hour:02d}:{parsed.minute:02d} {period}"


class RecordDialog(FormDialog):
    def __init__(self, attendance_service, employees, record, parent=None):
        super().__init__("تعديل سجل التحضير", parent)
        self.editor = AttendanceEditor(attendance_service, employees, self)
        self.editor.set_record(record)
        self.editor.employee_combo.setEnabled(False)
        self.form.addWidget(self.editor)
        controls = QHBoxLayout()
        self.save_button = button("حفظ التعديلات", primary=True)
        self.cancel_button = button("إلغاء")
        self.save_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        controls.addWidget(self.save_button)
        controls.addWidget(self.cancel_button)
        controls.addStretch()
        self.form.addLayout(controls)


class RecordsPage(BasePage):
    page_title = "سجل العمليات"
    page_subtitle = "كل سجلات الحضور مع البحث والتصفية والترتيب والتعديل والحذف المؤكد"
    page_permission = "records.view"
    records_changed = Signal()

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.attendance_service = AttendanceService(db, self.audit) if self.audit else None
        self.employees_service = EmployeeService(db, self.audit) if self.audit else None
        self.settings = load_settings(db)
        self._records = []
        self._employees = []
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("بحث باسم الموظف أو الرقم أو الملاحظات...")
        self.from_date = QDateEdit()
        self.from_date.setCalendarPopup(True)
        self.from_date.setDisplayFormat("dd/MM/yyyy")
        self.from_date.setDate(QDate(2000, 1, 1))
        self.to_date = QDateEdit()
        self.to_date.setCalendarPopup(True)
        self.to_date.setDisplayFormat("dd/MM/yyyy")
        self.to_date.setDate(QDate(2100, 12, 31))
        self.day_filter = QComboBox()
        self.day_filter.addItem("جميع الأيام", None)
        for day, name in enumerate(("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")):
            self.day_filter.addItem(name, day)
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("الأحدث أولاً", "date_desc")
        self.sort_combo.addItem("الأقدم أولاً", "date_asc")
        self.sort_combo.addItem("الاسم", "name")
        self.sort_combo.addItem("المدة", "duration")
        self.sort_combo.addItem("المبلغ", "amount")
        self.body.addLayout(filters_row(self.search_edit, self.from_date, self.to_date, self.day_filter, self.sort_combo))
        self.refresh_button = button("تحديث السجلات")
        self.edit_button = button("تعديل")
        self.delete_button = button("حذف", danger=True)
        self.details_button = button("عرض التفاصيل")
        self.refresh_button.clicked.connect(self.load_records)
        self.edit_button.clicked.connect(self._edit)
        self.delete_button.clicked.connect(self._delete)
        self.details_button.clicked.connect(self._details)
        self.body.addLayout(button_row(self.refresh_button, self.edit_button, self.delete_button, self.details_button))
        self.table = DataTable((
            "الموظف", "التاريخ", "اليوم", "البداية", "النهاية", "المدة",
            "العادي", "الإضافي", "المبلغ", "الملاحظات",
        ))
        # Sorting is handled from raw minute/cent values below, not formatted
        # strings or the shared table's unavailable numeric sort role.
        self.table.setSortingEnabled(False)
        self.body.addWidget(self.table, 1)
        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        self.body.addWidget(self.count_label)
        self.search_edit.textChanged.connect(self._render)
        for widget in (self.from_date, self.to_date, self.day_filter, self.sort_combo):
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._render)
            else:
                widget.dateChanged.connect(self._render)
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        self._configure_permissions()
        self.load_records()

    def _configure_permissions(self):
        self.edit_button.setVisible(self.can("attendance.update"))
        self.delete_button.setVisible(self.can("attendance.delete"))

    def load_records(self):
        try:
            self._records = as_rows(self.attendance_service.list_records(), "records", "items")
            self._employees = as_rows(self.employees_service.list_employees(), "employees", "items")
            self._render()
            self.clear_error()
        except Exception as error:
            self.show_error(f"تعذر تحميل سجل العمليات. {friendly_error(error)}")

    @staticmethod
    def _record_date(record):
        value = get_value(record, "date", "work_date", "attendance_date")
        return QDate.fromString(str(value)[:10], "yyyy-MM-dd") if value else QDate()

    @staticmethod
    def _record_minutes(record):
        minutes = get_value(record, "duration_minutes")
        return float(minutes or 0) if minutes is not None else metric_minutes(record)

    @staticmethod
    def _record_amount(record):
        cents = get_value(record, "total_amount_cents")
        return float(cents or 0) / 100 if cents is not None else amount_value(record)

    @staticmethod
    def _record_hours(record, kind):
        hours = get_value(record, f"{kind}_hours")
        if hours is not None:
            return float(hours or 0)
        return float(get_value(record, f"{kind}_minutes", default=0) or 0) / 60

    def _render(self):
        query = self.search_edit.text().strip().lower()
        day_filter = self.day_filter.currentData()
        entries = []
        for record in self._records:
            record_date = self._record_date(record)
            if record_date.isValid() and (record_date < self.from_date.date() or record_date > self.to_date.date()):
                continue
            if day_filter is not None and record_date.dayOfWeek() - 1 != day_filter:
                continue
            employee_id = get_value(record, "employee_id", "employeeId", "id_employee")
            employee = next((e for e in self._employees if get_value(e, "id", "employee_id") == employee_id), None)
            employee_name = get_value(record, "employee_name", "full_name", default=get_value(employee, "full_name", "name", default="—"))
            notes = get_value(record, "notes", default="")
            searchable = f"{employee_name} {employee_id} {notes}".lower()
            if query and query not in searchable:
                continue
            minutes = self._record_minutes(record)
            amount = self._record_amount(record)
            date_text = record_date.toString("yyyy-MM-dd") if record_date.isValid() else "—"
            row = (
                employee_name,
                date_text,
                arabic_date(record_date) if record_date.isValid() else "—",
                display_time(get_value(record, "start_time", "start")),
                display_time(get_value(record, "end_time", "end")),
                format_duration(minutes),
                format_number(self._record_hours(record, "regular")),
                format_number(self._record_hours(record, "overtime")),
                format_money(amount, self.settings.get("currency", "")),
                notes or "—",
            )
            entries.append((
                row, get_value(record, "id", "record_id"), date_text,
                employee_name, minutes, amount,
            ))

        sort_key = self.sort_combo.currentData()
        if sort_key == "date_desc":
            entries.sort(key=lambda entry: (entry[2], entry[1] or 0), reverse=True)
        elif sort_key == "date_asc":
            entries.sort(key=lambda entry: (entry[2], entry[1] or 0))
        elif sort_key == "name":
            entries.sort(key=lambda entry: str(entry[3]).casefold())
        elif sort_key == "duration":
            entries.sort(key=lambda entry: entry[4])
        elif sort_key == "amount":
            entries.sort(key=lambda entry: entry[5])

        rows = [entry[0] for entry in entries]
        ids = [entry[1] for entry in entries]
        friday_rows = [
            index for index, row in enumerate(rows)
            if QDate.fromString(str(row[1]), "yyyy-MM-dd").dayOfWeek() == 5
        ]
        self.table.set_rows(rows, ids, friday_rows)
        if rows:
            self.table.setCurrentIndex(self.table.model().index(0, 0))
        self.count_label.setText(f"عرض {len(rows)} من {len(self._records)} سجلات")
        self._update_buttons()

    def _selected_record(self):
        record_id = self.table.selected_id()
        return next((r for r in self._records if get_value(r, "id", "record_id") == record_id), None)

    def _update_buttons(self):
        selected = self._selected_record() is not None
        self.edit_button.setEnabled(selected)
        self.delete_button.setEnabled(selected)
        self.details_button.setEnabled(selected)

    def _edit(self):
        record = self._selected_record()
        if not record or not self.can("attendance.update"):
            return
        dialog = RecordDialog(self.attendance_service, self._employees, record, self)
        if dialog.exec() != FormDialog.DialogCode.Accepted:
            return
        try:
            payload = dialog.editor.data()
            with progress(self, "جارٍ تحديث سجل التحضير..."):
                self.attendance_service.update_attendance(get_value(record, "id", "record_id"), payload, self.user)
            self.load_records()
            self.records_changed.emit()
            self.show_success("تم تعديل سجل التحضير بنجاح.")
        except Exception as error:
            self.show_error(f"تعذر تعديل السجل. {friendly_error(error)}")

    def _delete(self):
        record = self._selected_record()
        if not record or not self.can("attendance.delete"):
            return
        if not confirm(self, "تأكيد حذف السجل", "هل تريد حذف سجل التحضير المحدد؟ سيتم تسجيل العملية في سجل التدقيق.", danger=True):
            return
        try:
            with progress(self, "جارٍ حذف سجل التحضير..."):
                self.attendance_service.delete_attendance(get_value(record, "id", "record_id"), self.user)
            self.load_records()
            self.records_changed.emit()
            self.show_success("تم حذف سجل التحضير.")
        except Exception as error:
            self.show_error(f"تعذر حذف السجل. {friendly_error(error)}")

    def _details(self):
        record = self._selected_record()
        if not record:
            return
        pairs = (
            ("الموظف", get_value(record, "employee_name", "full_name", default="—")),
            ("التاريخ", arabic_date(self._record_date(record))),
            ("البداية", display_time(get_value(record, "start_time", "start"))),
            ("النهاية", display_time(get_value(record, "end_time", "end"))),
            ("المدة", format_duration(self._record_minutes(record))),
            ("الساعات العادية", format_number(self._record_hours(record, "regular"))),
            ("الساعات الإضافية", format_number(self._record_hours(record, "overtime"))),
            ("المبلغ", format_money(self._record_amount(record), self.settings.get("currency", ""))),
            ("الملاحظات", get_value(record, "notes", default="—")),
        )
        inform(self, "تفاصيل سجل التحضير", details_text("تفاصيل سجل التحضير", pairs))
