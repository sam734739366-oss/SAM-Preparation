"""12-hour attendance entry with live overnight and pay previews."""

from datetime import datetime
import re
from PySide6.QtCore import QDate, Qt, QRegularExpression, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDateEdit, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QTextEdit, QVBoxLayout, QWidget,
)

from sam_core.attendance import AttendanceService
from sam_core.employees import EmployeeService
from sam_ui.styles import normalize_western_digits
from sam_ui.widgets import (
    BasePage, arabic_date, as_rows, button, button_row, format_duration,
    format_money, format_number, friendly_error, get_value, load_settings,
    progress,
)


class AttendanceEditor(QWidget):
    def __init__(self, attendance_service, employees, parent=None):
        super().__init__(parent)
        self.attendance_service = attendance_service
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.preview_values = {}
        self._payload = None
        root = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(11)
        self.employee_combo = QComboBox()
        self.employee_combo.setObjectName("attendance-employee")
        self.employee_combo.setEditable(True)
        self.employee_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.employee_combo.setPlaceholderText("ابحث بالاسم أو الرقم الوظيفي واختر الموظف")
        self.employee_combo.setMinimumWidth(330)
        self.completer = QCompleter(self.employee_combo.model(), self)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.employee_combo.setCompleter(self.completer)
        self.date_edit = QDateEdit()
        self.date_edit.setObjectName("attendance-date")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd/MM/yyyy")
        self.date_edit.setDate(QDate.currentDate())
        self.day_label = QLabel()
        self.day_label.setObjectName("muted")
        self.start_time_edit = QLineEdit("10:00")
        self.start_time_edit.setObjectName("attendance-start")
        self.end_time_edit = QLineEdit("07:00")
        self.end_time_edit.setObjectName("attendance-end")
        validator = QRegularExpressionValidator(QRegularExpression(r"^(0?[1-9]|1[0-2]):[0-5][0-9]$"), self)
        self.start_time_edit.setValidator(validator)
        self.end_time_edit.setValidator(validator)
        self.start_time_edit.setPlaceholderText("10:00")
        self.end_time_edit.setPlaceholderText("07:00")
        self.start_period = QComboBox()
        self.start_period.addItem("صباحاً", "AM")
        self.start_period.addItem("مساءً", "PM")
        self.end_period = QComboBox()
        self.end_period.addItem("صباحاً", "AM")
        self.end_period.addItem("مساءً", "PM")
        start_row = QHBoxLayout()
        start_row.addWidget(self.start_time_edit, 1)
        start_row.addWidget(self.start_period)
        end_row = QHBoxLayout()
        end_row.addWidget(self.end_time_edit, 1)
        end_row.addWidget(self.end_period)
        form.addRow("الموظف", self.employee_combo)
        form.addRow("تاريخ التحضير", self.date_edit)
        form.addRow("", self.day_label)
        form.addRow("وقت البداية - 12 ساعة", start_row)
        form.addRow("وقت النهاية - 12 ساعة", end_row)
        root.addLayout(form)
        preview_panel = QFrame()
        preview_panel.setObjectName("panel")
        preview_layout = QVBoxLayout(preview_panel)
        title = QLabel("المعاينة الحية")
        title.setObjectName("page-title")
        preview_layout.addWidget(title)
        preview_grid = QHBoxLayout()
        for key, label in (
            ("hours", "المدة"), ("regular", "الساعات العادية"),
            ("overtime", "الساعات الإضافية"), ("amount", "المبلغ المستحق"),
        ):
            wrapper = QVBoxLayout()
            caption = QLabel(label)
            caption.setObjectName("metric-title")
            value_label = QLabel("0")
            value_label.setObjectName("metric-value")
            self.preview_values[key] = value_label
            wrapper.addWidget(caption)
            wrapper.addWidget(value_label)
            preview_grid.addLayout(wrapper, 1)
        preview_layout.addLayout(preview_grid)
        self.preview_hint = QLabel("اختر موظفاً لعرض المعاينة.")
        self.preview_hint.setObjectName("muted")
        preview_layout.addWidget(self.preview_hint)
        root.addWidget(preview_panel)
        notes_label = QLabel("ملاحظات")
        root.addWidget(notes_label)
        self.notes_edit = QTextEdit()
        self.notes_edit.setObjectName("attendance-notes")
        self.notes_edit.setMaximumHeight(75)
        root.addWidget(self.notes_edit)
        self.error_label = QLabel()
        self.error_label.setObjectName("error-label")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)
        self.set_employees(employees)
        self.date_edit.dateChanged.connect(self._changed)
        for widget in (self.employee_combo, self.start_time_edit, self.end_time_edit, self.start_period, self.end_period):
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._changed)
            else:
                widget.textChanged.connect(self._changed)
        self.day_label.setText(arabic_date(self.date_edit.date()))
        self.preview()

    def set_employees(self, employees):
        selected_id = self.employee_combo.currentData()
        self.employee_combo.blockSignals(True)
        self.employee_combo.clear()
        for employee in employees:
            if not get_value(employee, "is_active", "active", default=True):
                continue
            name = get_value(employee, "full_name", "name", default="موظف")
            number = get_value(employee, "employee_no", "employee_number", "employee_code", default="")
            label = f"{name} - {number}" if number else str(name)
            self.employee_combo.addItem(label, get_value(employee, "id", "employee_id"))
        index = self.employee_combo.findData(selected_id)
        if index >= 0:
            self.employee_combo.setCurrentIndex(index)
        self.employee_combo.blockSignals(False)
        self.completer.setModel(self.employee_combo.model())

    def _changed(self, *_):
        self.day_label.setText(arabic_date(self.date_edit.date()))
        self.preview()

    @staticmethod
    def _time_to_24(text, period):
        text = normalize_western_digits(text).strip()
        match = re.fullmatch(r"(0?[1-9]|1[0-2]):([0-5][0-9])", text)
        if not match:
            raise ValueError("أدخل الوقت بنظام 12 ساعة، مثال: 10:00.")
        hour = int(match.group(1)) % 12
        if period == "PM":
            hour += 12
        return f"{hour:02d}:{match.group(2)}"

    def _selected_employee(self):
        employee_id = self.employee_combo.currentData()
        for index in range(self.employee_combo.count()):
            if self.employee_combo.itemData(index) == employee_id:
                return index, employee_id
        return None, None

    def data(self):
        _, employee_id = self._selected_employee()
        if employee_id is None:
            raise ValueError("اختر موظفاً من القائمة قبل حفظ التحضير.")
        start = self._time_to_24(self.start_time_edit.text(), self.start_period.currentData())
        end = self._time_to_24(self.end_time_edit.text(), self.end_period.currentData())
        if start == end:
            raise ValueError("وقت البداية والنهاية متطابقان. أدخل مدة تحضير صحيحة.")
        self._payload = {
            "employee_id": employee_id,
            "work_date": self.date_edit.date().toString("yyyy-MM-dd"),
            "start_time": start,
            "end_time": end,
            "period": self.start_period.currentText(),
            "notes": self.notes_edit.toPlainText().strip(),
        }
        return dict(self._payload)

    def preview(self):
        self.error_label.hide()
        try:
            payload = self.data()
        except ValueError as error:
            self._payload = None
            self.preview_hint.setText(str(error))
            for label in self.preview_values.values():
                label.setText("0")
            return None
        try:
            result = self.attendance_service.preview(payload)
            minutes = get_value(result, "duration_minutes", "minutes", "total_minutes")
            if minutes is None:
                minutes = float(get_value(result, "hours", "total_hours", default=0) or 0) * 60
            regular = get_value(result, "regular_hours")
            if regular is None:
                regular = float(get_value(result, "regular_minutes", default=0) or 0) / 60
            overtime = get_value(result, "overtime_hours")
            if overtime is None:
                overtime = float(get_value(result, "overtime_minutes", default=0) or 0) / 60
            amount_cents = get_value(result, "total_amount_cents")
            if amount_cents is not None:
                amount = float(amount_cents or 0) / 100
            else:
                amount = get_value(result, "amount", "total_amount", "total", default=0)
            self.preview_values["hours"].setText(format_duration(minutes))
            self.preview_values["regular"].setText(format_number(regular))
            self.preview_values["overtime"].setText(format_number(overtime))
            self.preview_values["amount"].setText(format_number(amount))
            overnight = payload["end_time"] <= payload["start_time"]
            hint = "تم دعم الانتقال عبر منتصف الليل تلقائياً." if overnight else "الحساب مباشر ويتبع قاعدة يوم العمل."
            if self.date_edit.date().dayOfWeek() == 5:
                hint += " الجمعة: 8 ساعات عادية، وكل ساعات التحضير إضافية."
            self.preview_hint.setText(hint)
            self._payload = payload
            return result
        except Exception as error:
            self._payload = None
            self.preview_hint.setText(f"تعذر حساب المعاينة. {friendly_error(error)}")
            for label in self.preview_values.values():
                label.setText("0")
            return None

    def set_record(self, record):
        employee_id = get_value(record, "employee_id", "employeeId", "id_employee")
        index = self.employee_combo.findData(employee_id)
        if index >= 0:
            self.employee_combo.setCurrentIndex(index)
        work_date = get_value(record, "date", "work_date", "attendance_date")
        if work_date:
            self.date_edit.setDate(QDate.fromString(str(work_date)[:10], "yyyy-MM-dd"))
        self._set_time(self.start_time_edit, self.start_period, get_value(record, "start_time", "start"))
        self._set_time(self.end_time_edit, self.end_period, get_value(record, "end_time", "end"))
        self.notes_edit.setPlainText(str(get_value(record, "notes", default="")))
        self.preview()

    @staticmethod
    def _set_time(time_edit, period_combo, value):
        text = normalize_western_digits(value)
        try:
            parsed = None
            for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p"):
                try:
                    parsed = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
            if parsed is None and hasattr(value, "hour"):
                parsed = datetime(2000, 1, 1, value.hour, value.minute)
            if parsed is not None:
                time_edit.setText(f"{parsed.hour % 12 or 12:02d}:{parsed.minute:02d}")
                period_combo.setCurrentIndex(1 if parsed.hour >= 12 else 0)
        except (TypeError, ValueError):
            pass


class AttendancePage(BasePage):
    page_title = "تسجيل التحضير"
    page_subtitle = "اختيار الموظف وإدخال وقت البداية والنهاية بنظام 12 ساعة مع معاينة فورية"
    page_permission = "attendance.view"
    attendance_saved = Signal()

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.attendance_service = AttendanceService(db, self.audit) if self.audit else None
        self.employees_service = EmployeeService(db, self.audit) if self.audit else None
        self.editor = AttendanceEditor(self.attendance_service, [], self)
        # Stable page-level handles for keyboard navigation, automation, and
        # integration with the records editor.
        for name in (
            "employee_combo", "date_edit", "day_label", "start_time_edit",
            "start_period", "end_time_edit", "end_period", "notes_edit", "preview_values",
        ):
            setattr(self, name, getattr(self.editor, name))
        self.body.addWidget(self.editor)
        self.save_button = button("حفظ التحضير", primary=True)
        self.save_button.setObjectName("save-button")
        self.refresh_button = button("تحديث قائمة الموظفين")
        self.save_button.clicked.connect(self._save)
        self.refresh_button.clicked.connect(self.load_employees)
        self.body.addLayout(button_row(self.save_button, self.refresh_button))
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.body.addWidget(self.status_label)
        allowed = self.can("attendance.create") or self.can("attendance.manage")
        self.save_button.setVisible(allowed)
        self.save_button.setEnabled(allowed)
        self.load_employees()

    def load_employees(self):
        try:
            employees = as_rows(self.employees_service.list_employees(), "employees", "items")
            self.editor.set_employees(employees)
            self.editor.preview()
            self.clear_error()
        except Exception as error:
            self.show_error(f"تعذر تحميل قائمة الموظفين. {friendly_error(error)}")

    def _save(self):
        if not (self.can("attendance.create") or self.can("attendance.manage")):
            self.show_error("ليس لديك صلاحية لتسجيل التحضير.")
            return
        try:
            payload = self.editor.data()
        except ValueError as error:
            self.show_error(str(error))
            return
        try:
            with progress(self, "جارٍ حفظ سجل التحضير..."):
                self.attendance_service.save_attendance(payload, self.user)
            self.editor.notes_edit.clear()
            self.editor.preview()
            self.show_success("تم حفظ سجل التحضير وإضافته إلى سجل العمليات.")
            self.attendance_saved.emit()
        except Exception as error:
            self.show_error(f"تعذر حفظ التحضير. {friendly_error(error)}")
