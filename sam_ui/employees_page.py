"""Employee CRUD, search, filtering, sorting, and duplicate prevention."""

from datetime import date
from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import (
    QComboBox, QDateEdit, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QTextEdit, QVBoxLayout, QWidget,
)

from sam_core.employees import EmployeeService
from sam_ui.widgets import (
    BasePage, DataTable, FormDialog, arabic_date, as_rows, button, button_row,
    confirm, details_text, filters_row, friendly_error, format_number,
    get_value, inform, invoke_with_actor, progress,
)


class EmployeeDialog(FormDialog):
    def __init__(self, parent=None, employee=None, departments=None):
        super().__init__("تعديل بيانات الموظف" if employee else "إضافة موظف جديد", parent)
        self.employee = employee
        fields = QFormLayout()
        fields.setSpacing(10)
        self.employee_number_edit = QLineEdit()
        self.employee_number_edit.setObjectName("employee-number")
        self.employee_number_edit.setPlaceholderText("مثال: EMP-001")
        self.full_name_edit = QLineEdit()
        self.full_name_edit.setObjectName("employee-full-name")
        self.job_title_edit = QLineEdit()
        self.job_title_edit.setObjectName("employee-job-title")
        self.department_combo = QComboBox()
        self.department_combo.setObjectName("employee-department")
        self.department_combo.setEditable(True)
        for department in departments or []:
            self.department_combo.addItem(department)
        self.phone_edit = QLineEdit()
        self.phone_edit.setObjectName("employee-phone")
        self.phone_edit.setPlaceholderText("12345678900")
        self.regular_rate_edit = QLineEdit()
        self.regular_rate_edit.setObjectName("employee-regular-rate")
        self.overtime_rate_edit = QLineEdit()
        self.overtime_rate_edit.setObjectName("employee-overtime-rate")
        self.hire_date_edit = QDateEdit()
        self.hire_date_edit.setObjectName("employee-hire-date")
        self.hire_date_edit.setCalendarPopup(True)
        self.hire_date_edit.setDisplayFormat("dd/MM/yyyy")
        self.hire_date_edit.setDate(QDate.currentDate())
        self.day_label = QLabel()
        self.day_label.setObjectName("muted")
        self.hire_date_edit.dateChanged.connect(lambda: self.day_label.setText(arabic_date(self.hire_date_edit.date())))
        self.day_label.setText(arabic_date(self.hire_date_edit.date()))
        self.status_combo = QComboBox()
        self.status_combo.addItem("نشط", True)
        self.status_combo.addItem("معطل", False)
        self.notes_edit = QTextEdit()
        self.notes_edit.setObjectName("employee-notes")
        self.notes_edit.setMaximumHeight(85)
        for label, widget in (
            ("الرقم الوظيفي", self.employee_number_edit), ("الاسم الكامل", self.full_name_edit),
            ("المسمى الوظيفي", self.job_title_edit), ("القسم", self.department_combo),
            ("رقم الهاتف", self.phone_edit), ("سعر الساعة العادية", self.regular_rate_edit),
            ("سعر الساعة الإضافية", self.overtime_rate_edit), ("تاريخ الالتحاق", self.hire_date_edit),
            ("", self.day_label), ("الحالة", self.status_combo), ("الملاحظات", self.notes_edit),
        ):
            if label:
                fields.addRow(label, widget)
            else:
                fields.addRow(widget)
        self.form.addLayout(fields)
        self.error_label = QLabel()
        self.error_label.setObjectName("error-label")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.form.addWidget(self.error_label)
        controls = QHBoxLayout()
        self.save_button = button("حفظ الموظف", primary=True)
        self.save_button.setObjectName("save-button")
        self.cancel_button = button("إلغاء")
        self.save_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        controls.addWidget(self.save_button)
        controls.addWidget(self.cancel_button)
        controls.addStretch()
        self.form.addLayout(controls)
        if employee:
            self._populate(employee)

    def _populate(self, employee):
        self.employee_number_edit.setText(str(get_value(employee, "employee_no", "employee_number", "employee_code", "code", default="")))
        self.full_name_edit.setText(str(get_value(employee, "full_name", "name", default="")))
        self.job_title_edit.setText(str(get_value(employee, "job_title", "title", default="")))
        department = str(get_value(employee, "department", default=""))
        self.department_combo.setEditText(department)
        self.phone_edit.setText(str(get_value(employee, "phone", "phone_number", default="")))
        self.regular_rate_edit.setText(format_number(get_value(employee, "regular_rate", "hourly_rate", default=0), 2).replace(",", ""))
        self.overtime_rate_edit.setText(format_number(get_value(employee, "overtime_rate", default=0), 2).replace(",", ""))
        hire_date = get_value(employee, "hire_date", "joining_date")
        if hire_date:
            self.hire_date_edit.setDate(QDate.fromString(str(hire_date)[:10], "yyyy-MM-dd"))
        self.status_combo.setCurrentIndex(0 if get_value(employee, "is_active", "active", default=True) else 1)
        self.notes_edit.setPlainText(str(get_value(employee, "notes", default="")))
        self.status_combo.setEnabled(False)
        self.status_combo.setToolTip("استخدم زر تفعيل / تعطيل لتغيير الحالة مع تسجيل العملية.")

    def accept(self):
        number = self.employee_number_edit.text().strip()
        name = self.full_name_edit.text().strip()
        if not number or not name:
            self.error_label.setText("أدخل الرقم الوظيفي والاسم الكامل؛ الحقلان مطلوبان.")
            self.error_label.show()
            return
        try:
            regular = float(self.regular_rate_edit.text().replace(",", "") or 0)
            overtime = float(self.overtime_rate_edit.text().replace(",", "") or 0)
        except ValueError:
            self.error_label.setText("أدخل أسعار ساعات صحيحة وغير سالبة.")
            self.error_label.show()
            return
        if regular < 0 or overtime < 0:
            self.error_label.setText("أسعار الساعات لا يمكن أن تكون سالبة.")
            self.error_label.show()
            return
        self.payload = {
            "employee_no": number,
            "full_name": name,
            "job_title": self.job_title_edit.text().strip(),
            "department": self.department_combo.currentText().strip(),
            "phone": self.phone_edit.text().strip(),
            "regular_rate": regular,
            "overtime_rate": overtime,
            "hire_date": self.hire_date_edit.date().toString("yyyy-MM-dd"),
            "notes": self.notes_edit.toPlainText().strip(),
        }
        super().accept()


class EmployeesPage(BasePage):
    page_title = "إدارة الموظفين"
    page_subtitle = "إضافة وتعديل بيانات الموظفين ومتابعة حالتهم دون تكرار السجلات"
    page_permission = "employees.manage"
    employees_changed = Signal()

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.employees_service = EmployeeService(db, self.audit) if self.audit else None
        self._employees = []
        filters = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("employee-search")
        self.search_edit.setPlaceholderText("بحث بالاسم أو الرقم الوظيفي أو الهاتف...")
        self.status_filter = QComboBox()
        self.status_filter.addItem("جميع الحالات", None)
        self.status_filter.addItem("النشطون", True)
        self.status_filter.addItem("المعطلون", False)
        self.department_filter = QComboBox()
        self.department_filter.addItem("جميع الأقسام", None)
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("ترتيب: الاسم", "name")
        self.sort_combo.addItem("ترتيب: الرقم الوظيفي", "number")
        self.sort_combo.addItem("ترتيب: القسم", "department")
        self.sort_combo.addItem("ترتيب: تاريخ الالتحاق", "hire_date")
        for widget in (self.search_edit, self.status_filter, self.department_filter, self.sort_combo):
            filters.addWidget(widget, 1)
        self.body.addLayout(filters)
        self.add_button = button("إضافة موظف", primary=True)
        self.edit_button = button("تعديل")
        self.details_button = button("التفاصيل")
        self.deactivate_button = button("تعطيل / تفعيل")
        self.delete_button = button("حذف", danger=True)
        self.add_button.clicked.connect(lambda: self._open_employee_dialog())
        self.edit_button.clicked.connect(lambda: self._open_employee_dialog(self._selected_employee()))
        self.details_button.clicked.connect(self._show_details)
        self.deactivate_button.clicked.connect(self._toggle_active)
        self.delete_button.clicked.connect(self._delete)
        self.body.addLayout(button_row(self.add_button, self.edit_button, self.details_button, self.deactivate_button, self.delete_button))
        self.table = DataTable((
            "الرقم الوظيفي", "الاسم الكامل", "المسمى الوظيفي", "القسم", "الهاتف",
            "سعر الساعة العادية", "سعر الساعة الإضافية", "تاريخ الالتحاق", "الحالة", "ملاحظات",
        ))
        # The shared table's numeric sort role is unavailable in this PySide6
        # build. Employee sorting is performed by _filtered_employees instead.
        self.table.setSortingEnabled(False)
        self.table.doubleClicked.connect(lambda: self._open_employee_dialog(self._selected_employee()))
        self.body.addWidget(self.table, 1)
        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        self.body.addWidget(self.count_label)
        self.search_edit.textChanged.connect(self._render)
        self.status_filter.currentIndexChanged.connect(self._render)
        self.department_filter.currentIndexChanged.connect(self._render)
        self.sort_combo.currentIndexChanged.connect(self._render)
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        self._configure_permissions()
        self.load_employees()

    def _configure_permissions(self):
        permissions = {
            self.add_button: self.can("employees.create"),
            self.edit_button: self.can("employees.update"),
            self.deactivate_button: self.can("employees.set_active"),
            self.delete_button: self.can("employees.delete"),
        }
        for widget, allowed in permissions.items():
            widget.setVisible(allowed)
            widget.setEnabled(allowed)

    def load_employees(self):
        try:
            self._employees = as_rows(self.employees_service.list_employees(), "employees", "items")
            departments = sorted({
                str(get_value(employee, "department", default=""))
                for employee in self._employees if get_value(employee, "department")
            })
            current = self.department_filter.currentData()
            self.department_filter.blockSignals(True)
            self.department_filter.clear()
            self.department_filter.addItem("جميع الأقسام", None)
            for department in departments:
                self.department_filter.addItem(department, department)
            index = self.department_filter.findData(current)
            self.department_filter.setCurrentIndex(max(0, index))
            self.department_filter.blockSignals(False)
            self._render()
            self.clear_error()
        except Exception as error:
            self.show_error(f"تعذر تحميل بيانات الموظفين. {friendly_error(error)}")

    def _filtered_employees(self):
        query = self.search_edit.text().strip().lower()
        status = self.status_filter.currentData()
        department = self.department_filter.currentData()
        rows = []
        for employee in self._employees:
            searchable = " ".join(str(get_value(employee, field, default="")) for field in (
                "employee_no", "employee_number", "employee_code", "full_name", "name", "phone", "job_title", "department",
            )).lower()
            if query and query not in searchable:
                continue
            if status is not None and bool(get_value(employee, "is_active", "active", default=True)) != status:
                continue
            if department and get_value(employee, "department") != department:
                continue
            rows.append(employee)
        sort_key = self.sort_combo.currentData()
        key_functions = {
            "name": lambda e: str(get_value(e, "full_name", "name", default="")),
            "number": lambda e: str(get_value(e, "employee_no", "employee_number", "employee_code", default="")),
            "department": lambda e: str(get_value(e, "department", default="")),
            "hire_date": lambda e: str(get_value(e, "hire_date", default="")),
        }
        return sorted(rows, key=key_functions.get(sort_key, key_functions["name"]))

    def _render(self):
        employees = self._filtered_employees()
        rows = []
        ids = []
        for employee in employees:
            rows.append((
                get_value(employee, "employee_no", "employee_number", "employee_code", "code", default="—"),
                get_value(employee, "full_name", "name", default="—"),
                get_value(employee, "job_title", "title", default="—"),
                get_value(employee, "department", default="—"),
                get_value(employee, "phone", "phone_number", default="—"),
                format_number(get_value(employee, "regular_rate", "hourly_rate", default=0)),
                format_number(get_value(employee, "overtime_rate", default=0)),
                str(get_value(employee, "hire_date", "joining_date", default="—")),
                "نشط" if get_value(employee, "is_active", "active", default=True) else "معطل",
                get_value(employee, "notes", default="—"),
            ))
            ids.append(get_value(employee, "id", "employee_id"))
        self.table.set_rows(rows, ids)
        self.count_label.setText(f"عرض {len(employees)} من {len(self._employees)} موظفين")
        self._update_buttons()

    def _selected_employee(self):
        employee_id = self.table.selected_id()
        return next((employee for employee in self._employees if get_value(employee, "id", "employee_id") == employee_id), None)

    def _update_buttons(self):
        selected = self._selected_employee() is not None
        for widget in (self.edit_button, self.details_button, self.deactivate_button, self.delete_button):
            widget.setEnabled(selected)

    def _open_employee_dialog(self, employee=None):
        required_permission = "employees.update" if employee is not None else "employees.create"
        if not self.can(required_permission):
            self.show_error("ليس لديك صلاحية لتنفيذ هذه العملية على الموظفين.")
            return
        departments = sorted({str(get_value(e, "department", default="")) for e in self._employees if get_value(e, "department")})
        dialog = EmployeeDialog(self, employee, departments)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._save_employee(dialog.payload, employee)

    def _save_employee(self, payload, employee=None):
        required_permission = "employees.update" if employee is not None else "employees.create"
        if not self.can(required_permission):
            self.show_error("ليس لديك صلاحية لحفظ بيانات الموظفين.")
            return False
        number = str(payload.get("employee_no") or payload.get("employee_number") or "").strip().lower()
        for existing in self._employees:
            if employee and get_value(existing, "id", "employee_id") == get_value(employee, "id", "employee_id"):
                continue
            existing_number = str(get_value(existing, "employee_no", "employee_number", "employee_code", default="")).strip().lower()
            if existing_number == number:
                self.show_error("يوجد موظف مسجل بنفس الرقم الوظيفي. لا يمكن إضافة سجل مكرر.")
                return False
        try:
            with progress(self, "جارٍ حفظ بيانات الموظف..."):
                if employee is None:
                    invoke_with_actor(self.employees_service.add_employee, self.user, payload)
                else:
                    employee_id = get_value(employee, "id", "employee_id")
                    invoke_with_actor(self.employees_service.update_employee, self.user, employee_id, payload)
            self.load_employees()
            self.employees_changed.emit()
            self.show_success("تم حفظ بيانات الموظف بنجاح.")
            inform(self, "حفظ الموظف", "تم حفظ بيانات الموظف بنجاح.")
            return True
        except Exception as error:
            self.show_error(f"تعذر حفظ الموظف. {friendly_error(error)}")
            inform(self, "تعذر الحفظ", friendly_error(error), error=True)
            return False

    def _show_details(self):
        employee = self._selected_employee()
        if not employee:
            return
        pairs = (
            ("الرقم الوظيفي", get_value(employee, "employee_no", "employee_number", "employee_code", default="—")),
            ("الاسم الكامل", get_value(employee, "full_name", "name", default="—")),
            ("المسمى الوظيفي", get_value(employee, "job_title", default="—")),
            ("القسم", get_value(employee, "department", default="—")),
            ("الهاتف", get_value(employee, "phone", default="—")),
            ("سعر الساعة العادية", format_number(get_value(employee, "regular_rate", default=0))),
            ("سعر الساعة الإضافية", format_number(get_value(employee, "overtime_rate", default=0))),
            ("تاريخ الالتحاق", get_value(employee, "hire_date", default="—")),
            ("الحالة", "نشط" if get_value(employee, "is_active", default=True) else "معطل"),
            ("ملاحظات", get_value(employee, "notes", default="—")),
        )
        inform(self, "تفاصيل الموظف", details_text("تفاصيل الموظف", pairs))

    def _toggle_active(self):
        employee = self._selected_employee()
        if not employee or not self.can("employees.set_active"):
            return
        active = bool(get_value(employee, "is_active", default=True))
        if not confirm(self, "تغيير حالة الموظف", "هل تريد تفعيل الموظف؟" if not active else "هل تريد تعطيل الموظف؟"):
            return
        try:
            with progress(self, "جارٍ تحديث حالة الموظف..."):
                invoke_with_actor(self.employees_service.set_active, self.user, get_value(employee, "id"), not active)
            self.load_employees()
            self.employees_changed.emit()
            self.show_success("تم تحديث حالة الموظف.")
        except Exception as error:
            self.show_error(f"تعذر تحديث الحالة. {friendly_error(error)}")

    def _delete(self):
        employee = self._selected_employee()
        if not employee or not self.can("employees.delete"):
            return
        name = get_value(employee, "full_name", "name", default="")
        if not confirm(self, "تأكيد حذف الموظف", f"هل تريد حذف الموظف «{name}» نهائياً؟ لا يمكن التراجع عن هذه العملية.", danger=True):
            return
        try:
            with progress(self, "جارٍ حذف الموظف..."):
                invoke_with_actor(self.employees_service.delete_employee, self.user, get_value(employee, "id"))
            self.load_employees()
            self.employees_changed.emit()
            self.show_success("تم حذف الموظف.")
        except Exception as error:
            self.show_error(f"تعذر حذف الموظف. {friendly_error(error)}")
