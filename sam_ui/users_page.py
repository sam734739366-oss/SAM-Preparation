"""Administrative user creation, editing, passwords, roles, and activation."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from sam_core.permissions import ROLE_PERMISSIONS
from sam_core.users import UserService
from sam_ui.widgets import (
    BasePage, DataTable, FormDialog, arabic_datetime, as_rows, button, button_row,
    confirm, friendly_error, get_value, inform, invoke_with_actor, progress,
)


ROLE_LABELS = {
    "admin": "مدير النظام", "manager": "مسؤول", "user": "مستخدم عادي", "viewer": "عرض فقط",
    "مدير النظام": "مدير النظام", "مسؤول": "مسؤول", "مستخدم عادي": "مستخدم عادي", "عرض فقط": "عرض فقط",
}


class UserDialog(FormDialog):
    def __init__(self, parent=None, user=None, editing_self=False):
        super().__init__("تعديل المستخدم" if user else "إضافة مستخدم جديد", parent)
        self.user = user
        self.editing_self = editing_self
        fields = QFormLayout()
        fields.setSpacing(11)
        self.full_name_edit = QLineEdit()
        self.full_name_edit.setObjectName("user-full-name")
        self.username_edit = QLineEdit()
        self.username_edit.setObjectName("user-name")
        self.role_combo = QComboBox()
        self.role_combo.setObjectName("user-role")
        for role in ROLE_PERMISSIONS:
            self.role_combo.addItem(ROLE_LABELS.get(role, str(role)), role)
        self.password_edit = QLineEdit()
        self.password_edit.setObjectName("user-password")
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("8 أحرف على الأقل" if user is None else "اتركها فارغة لإبقاء كلمة المرور")
        self.confirm_edit = QLineEdit()
        self.confirm_edit.setObjectName("user-confirm")
        self.confirm_edit.setEchoMode(QLineEdit.EchoMode.Password)
        fields.addRow("الاسم الكامل", self.full_name_edit)
        fields.addRow("اسم المستخدم", self.username_edit)
        fields.addRow("الدور والصلاحيات", self.role_combo)
        fields.addRow("كلمة المرور", self.password_edit)
        fields.addRow("تأكيد كلمة المرور", self.confirm_edit)
        self.form.addLayout(fields)
        if editing_self:
            note = QLabel("لا يمكنك إلغاء صلاحية مدير النظام من حسابك الحالي.")
            note.setObjectName("muted")
            self.form.addWidget(note)
        self.error_label = QLabel()
        self.error_label.setObjectName("error-label")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.form.addWidget(self.error_label)
        controls = QHBoxLayout()
        self.save_button = button("حفظ المستخدم", primary=True)
        self.cancel_button = button("إلغاء")
        self.save_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        controls.addWidget(self.save_button)
        controls.addWidget(self.cancel_button)
        controls.addStretch()
        self.form.addLayout(controls)
        if user:
            self.full_name_edit.setText(str(get_value(user, "full_name", "name", default="")))
            self.username_edit.setText(str(get_value(user, "username", default="")))
            self.username_edit.setEnabled(False)
            index = self.role_combo.findData(get_value(user, "role"))
            if index >= 0:
                self.role_combo.setCurrentIndex(index)
            if editing_self:
                self.role_combo.setCurrentIndex(self.role_combo.findData("admin"))
                self.role_combo.setEnabled(False)

    def accept(self):
        full_name = self.full_name_edit.text().strip()
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        if not full_name or not username:
            self.error_label.setText("أدخل الاسم الكامل واسم المستخدم.")
            self.error_label.show()
            return
        if self.user is None or password:
            if len(password) < 8:
                self.error_label.setText("كلمة المرور يجب أن تتكون من 8 أحرف على الأقل.")
                self.error_label.show()
                return
            if password != self.confirm_edit.text():
                self.error_label.setText("كلمة المرور وتأكيدها غير متطابقين.")
                self.error_label.show()
                return
        self.payload = {
            "full_name": full_name,
            "username": username,
            "role": self.role_combo.currentData(),
            "is_active": True if self.user is None else get_value(self.user, "is_active", default=True),
        }
        if self.user is None or password:
            self.payload["password"] = password
        super().accept()


class PasswordDialog(FormDialog):
    def __init__(self, username, parent=None):
        super().__init__("إعادة تعيين كلمة المرور", parent)
        fields = QFormLayout()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("8 أحرف على الأقل")
        self.confirm_edit = QLineEdit()
        self.confirm_edit.setEchoMode(QLineEdit.EchoMode.Password)
        fields.addRow("كلمة المرور الجديدة", self.password_edit)
        fields.addRow("تأكيد كلمة المرور", self.confirm_edit)
        self.form.addLayout(fields)
        self.username = username
        self.error_label = QLabel()
        self.error_label.setObjectName("error-label")
        self.error_label.hide()
        self.form.addWidget(self.error_label)
        controls = QHBoxLayout()
        self.save_button = button("حفظ كلمة المرور", primary=True)
        self.cancel_button = button("إلغاء")
        self.save_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        controls.addWidget(self.save_button)
        controls.addWidget(self.cancel_button)
        controls.addStretch()
        self.form.addLayout(controls)

    def accept(self):
        password = self.password_edit.text()
        if len(password) < 8 or password != self.confirm_edit.text():
            self.error_label.setText("أدخل كلمة مرور من 8 أحرف على الأقل وتأكيداً مطابقاً.")
            self.error_label.show()
            return
        self.password = password
        super().accept()


class UsersPage(BasePage):
    page_title = "إدارة المستخدمين"
    page_subtitle = "إنشاء الحسابات وتحديد الأدوار وإعادة تعيين كلمات المرور ومتابعة التفعيل"
    page_permission = "users.manage"
    users_changed = Signal()

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.users_service = UserService(db, self.audit) if self.audit else None
        self._users = []
        self.add_button = button("إضافة مستخدم", primary=True)
        self.edit_button = button("تعديل")
        self.password_button = button("إعادة تعيين كلمة المرور")
        self.active_button = button("تعطيل / تفعيل")
        self.refresh_button = button("تحديث")
        self.add_button.clicked.connect(self._add)
        self.edit_button.clicked.connect(self._edit)
        self.password_button.clicked.connect(self._reset_password)
        self.active_button.clicked.connect(self._toggle_active)
        self.refresh_button.clicked.connect(self.load_users)
        self.body.addLayout(button_row(self.add_button, self.edit_button, self.password_button, self.active_button, self.refresh_button))
        self.table = DataTable(("الاسم الكامل", "اسم المستخدم", "الدور", "الحالة", "تاريخ الإنشاء"))
        self.body.addWidget(self.table, 1)
        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        self.body.addWidget(self.count_label)
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        for widget in (self.add_button, self.edit_button, self.password_button, self.active_button):
            widget.setVisible(self.can("users.manage"))
            widget.setEnabled(self.can("users.manage"))
        self.load_users()

    def load_users(self):
        try:
            self._users = as_rows(self.users_service.list_users(), "users", "items")
            rows = []
            ids = []
            for user in self._users:
                role = get_value(user, "role", default="user")
                rows.append((
                    get_value(user, "full_name", "name", default="—"),
                    get_value(user, "username", default="—"),
                    ROLE_LABELS.get(role, str(role)),
                    "نشط" if get_value(user, "is_active", "active", default=True) else "معطل",
                    arabic_datetime(get_value(user, "created_at", "created", default="—")),
                ))
                ids.append(get_value(user, "id", "user_id"))
            self.table.set_rows(rows, ids)
            self.count_label.setText(f"إجمالي المستخدمين: {len(rows)}")
            self._update_buttons()
            self.clear_error()
        except Exception as error:
            self.show_error(f"تعذر تحميل المستخدمين. {friendly_error(error)}")

    def _selected_user(self):
        user_id = self.table.selected_id()
        return next((user for user in self._users if get_value(user, "id", "user_id") == user_id), None)

    def _update_buttons(self):
        selected = self._selected_user() is not None
        for widget in (self.edit_button, self.password_button, self.active_button):
            widget.setEnabled(selected)

    def _add(self):
        if not self.can("users.manage"):
            return
        dialog = UserDialog(self)
        if dialog.exec() != UserDialog.DialogCode.Accepted:
            return
        try:
            with progress(self, "جارٍ إنشاء المستخدم..."):
                invoke_with_actor(self.users_service.create_user, self.user, dialog.payload)
            self.load_users()
            self.users_changed.emit()
            self.show_success("تم إنشاء المستخدم بنجاح.")
        except Exception as error:
            self.show_error(f"تعذر إنشاء المستخدم. {friendly_error(error)}")

    def _edit(self):
        user = self._selected_user()
        if not user or not self.can("users.manage"):
            return
        editing_self = get_value(user, "id") == getattr(self.user, "id", None)
        dialog = UserDialog(self, user, editing_self)
        if dialog.exec() != UserDialog.DialogCode.Accepted:
            return
        try:
            with progress(self, "جارٍ تحديث المستخدم..."):
                invoke_with_actor(self.users_service.update_user, self.user, get_value(user, "id"), dialog.payload)
                if dialog.payload.get("password"):
                    invoke_with_actor(self.users_service.set_password, self.user, get_value(user, "id"), dialog.payload["password"])
            self.load_users()
            self.users_changed.emit()
            self.show_success("تم تحديث المستخدم بنجاح.")
        except Exception as error:
            self.show_error(f"تعذر تحديث المستخدم. {friendly_error(error)}")

    def _reset_password(self):
        user = self._selected_user()
        if not user or not self.can("users.manage"):
            return
        dialog = PasswordDialog(get_value(user, "username", default=""), self)
        if dialog.exec() != PasswordDialog.DialogCode.Accepted:
            return
        try:
            with progress(self, "جارٍ تحديث كلمة المرور..."):
                invoke_with_actor(self.users_service.set_password, self.user, get_value(user, "id"), dialog.password)
            self.show_success("تم تحديث كلمة المرور بنجاح.")
        except Exception as error:
            self.show_error(f"تعذر تحديث كلمة المرور. {friendly_error(error)}")

    def _toggle_active(self):
        user = self._selected_user()
        if not user or not self.can("users.manage"):
            return
        if get_value(user, "id") == getattr(self.user, "id", None):
            self.show_error("لا يمكنك تعطيل حسابك الحالي أثناء تسجيل الدخول.")
            return
        active = bool(get_value(user, "is_active", default=True))
        if not confirm(self, "تغيير حالة المستخدم", "هل تريد تفعيل هذا المستخدم؟" if not active else "هل تريد تعطيل هذا المستخدم؟"):
            return
        try:
            with progress(self, "جارٍ تحديث حالة المستخدم..."):
                invoke_with_actor(self.users_service.set_active, self.user, get_value(user, "id"), not active)
            self.load_users()
            self.users_changed.emit()
            self.show_success("تم تحديث حالة المستخدم.")
        except Exception as error:
            self.show_error(f"تعذر تحديث الحالة. {friendly_error(error)}")
