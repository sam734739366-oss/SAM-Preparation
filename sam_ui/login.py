"""Secure first-run administrator setup and Arabic login window."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from sam_ui.styles import GOLD_LIGHT, MUTED
from sam_ui.widgets import friendly_error
from sam_core.audit import AuditService
from sam_core.users import UserService


class LoginWindow(QWidget):
    authenticated = Signal(object)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("SAM Preparation - تسجيل الدخول")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(920, 610)
        self.setObjectName("login-window")
        self.audit = AuditService(db)
        self.user_service = UserService(db, self.audit)
        self._current_user = None
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 30)
        brand = QLabel("SAM Preparation")
        brand.setObjectName("app-title")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(brand)
        subtitle = QLabel("نظام إدارة الحضور والانصراف والتحضير والأجور")
        subtitle.setObjectName("page-subtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(subtitle)
        root.addSpacing(12)
        card = QFrame()
        card.setObjectName("login-card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(52, 34, 52, 34)
        self.stacked = QStackedWidget(card)
        self.login_page = self._build_login_page()
        self.setup_page = self._build_setup_page()
        self.stacked.addWidget(self.login_page)
        self.stacked.addWidget(self.setup_page)
        card_layout.addWidget(self.stacked)
        root.addWidget(card, 1)
        footer = QLabel("بياناتك محفوظة محلياً على هذا الجهاز - الأرقام الغربية فقط 1234567890")
        footer.setObjectName("muted")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(footer)
        try:
            self.stacked.setCurrentWidget(self.setup_page if self.user_service.count_users() == 0 else self.login_page)
        except Exception as error:
            self.stacked.setCurrentWidget(self.login_page)
            self.login_error.setText(f"تعذر الاتصال بقاعدة البيانات. {friendly_error(error)}")

    @property
    def error_label(self):
        return self.login_error if self.stacked.currentWidget() is self.login_page else self.setup_error

    def _build_login_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("تسجيل الدخول")
        title.setObjectName("page-title")
        hint = QLabel("أدخل بيانات حسابك للمتابعة إلى مساحة العمل.")
        hint.setObjectName("page-subtitle")
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addSpacing(16)
        form = QFormLayout()
        form.setSpacing(13)
        self.username_edit = QLineEdit()
        self.username_edit.setObjectName("username")
        self.username_edit.setPlaceholderText("اسم المستخدم")
        self.username_edit.setClearButtonEnabled(True)
        self.username_edit.setMaximumWidth(390)
        self.password_edit = QLineEdit()
        self.password_edit.setObjectName("password")
        self.password_edit.setPlaceholderText("كلمة المرور")
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setMaximumWidth(390)
        self.password_toggle = QToolButton()
        self.password_toggle.setText("إظهار")
        self.password_toggle.setCheckable(True)
        self.password_toggle.toggled.connect(self._toggle_password)
        password_row = QHBoxLayout()
        password_row.addWidget(self.password_edit, 1)
        password_row.addWidget(self.password_toggle)
        form.addRow("اسم المستخدم", self.username_edit)
        form.addRow("كلمة المرور", password_row)
        layout.addLayout(form)
        self.login_error = QLabel()
        self.login_error.setObjectName("error-label")
        self.login_error.setWordWrap(True)
        self.login_error.hide()
        layout.addWidget(self.login_error)
        self.login_button = QPushButton("تسجيل الدخول")
        self.login_button.setObjectName("primary-button")
        self.login_button.clicked.connect(self._login)
        self.login_button.setDefault(True)
        self.username_edit.returnPressed.connect(self._login)
        self.password_edit.returnPressed.connect(self._login)
        layout.addWidget(self.login_button)
        layout.addStretch()
        return page

    def _build_setup_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("إعداد حساب المدير الأول")
        title.setObjectName("page-title")
        hint = QLabel(
            "لا يوجد حساب بعد. أنشئ حساب مدير خاصاً بك؛ لا توجد كلمة مرور افتراضية أو جاهزة."
        )
        hint.setObjectName("page-subtitle")
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addSpacing(10)
        form = QFormLayout()
        form.setSpacing(10)
        self.setup_full_name = QLineEdit()
        self.setup_full_name.setPlaceholderText("الاسم الكامل")
        self.setup_full_name.setObjectName("setup-full-name")
        self.setup_username = QLineEdit()
        self.setup_username.setPlaceholderText("اسم مستخدم للحساب الإداري")
        self.setup_username.setObjectName("setup-username")
        self.setup_password = QLineEdit()
        self.setup_password.setPlaceholderText("8 أحرف على الأقل")
        self.setup_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.setup_password.setObjectName("setup-password")
        self.setup_confirm = QLineEdit()
        self.setup_confirm.setPlaceholderText("أعد كتابة كلمة المرور")
        self.setup_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.setup_confirm.setObjectName("setup-confirm")
        for label, field in (
            ("الاسم الكامل", self.setup_full_name), ("اسم المستخدم", self.setup_username),
            ("كلمة المرور", self.setup_password), ("تأكيد كلمة المرور", self.setup_confirm),
        ):
            field.setMaximumWidth(390)
            form.addRow(label, field)
        layout.addLayout(form)
        strength = QLabel("استخدم كلمة مرور فريدة تجمع بين الحروف والأرقام والرموز.")
        strength.setObjectName("muted")
        layout.addWidget(strength)
        self.setup_error = QLabel()
        self.setup_error.setObjectName("error-label")
        self.setup_error.setWordWrap(True)
        self.setup_error.hide()
        layout.addWidget(self.setup_error)
        self.setup_button = QPushButton("إنشاء حساب المدير والدخول")
        self.setup_button.setObjectName("primary-button")
        self.setup_button.clicked.connect(self._setup_admin)
        self.setup_button.setDefault(True)
        layout.addWidget(self.setup_button)
        return page

    def _toggle_password(self, visible):
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        self.password_toggle.setText("إخفاء" if visible else "إظهار")

    def _show_error(self, label, message):
        label.setText(message)
        label.show()

    def _setup_admin(self):
        full_name = self.setup_full_name.text().strip()
        username = self.setup_username.text().strip()
        password = self.setup_password.text()
        confirmation = self.setup_confirm.text()
        self.setup_error.hide()
        if not full_name or not username:
            self._show_error(self.setup_error, "أدخل الاسم الكامل واسم المستخدم لإعداد الحساب.")
            return
        if len(password) < 8:
            self._show_error(self.setup_error, "كلمة المرور يجب أن تتكون من 8 أحرف على الأقل.")
            return
        if password != confirmation:
            self._show_error(self.setup_error, "كلمة المرور وتأكيدها غير متطابقين.")
            return
        if password.lower() in {"password", "12345678", "admin123"}:
            self._show_error(self.setup_error, "اختر كلمة مرور أقوى وليست كلمة شائعة.")
            return
        try:
            user = self.user_service.setup_first_admin(full_name, username, password)
            if user is None:
                user = self.user_service.authenticate(username, password)
            if user is None:
                raise ValueError("تعذر إنشاء الحساب. تحقق من البيانات.")
            self.setup_password.clear()
            self.setup_confirm.clear()
            self._current_user = user
            self.authenticated.emit(user)
        except Exception as error:
            self._show_error(self.setup_error, friendly_error(error))

    def _login(self):
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        self.login_error.hide()
        if not username or not password:
            self._show_error(self.login_error, "أدخل اسم المستخدم وكلمة المرور.")
            return
        try:
            user = self.user_service.authenticate(username, password)
        except Exception as error:
            self._show_error(self.login_error, friendly_error(error))
            return
        if user is None:
            self._show_error(self.login_error, "اسم المستخدم أو كلمة المرور غير صحيحة.")
            self.password_edit.clear()
            self.password_edit.setFocus()
            return
        if not getattr(user, "is_active", True):
            self._show_error(self.login_error, "هذا الحساب معطل. تواصل مع مدير النظام.")
            return
        self.password_edit.clear()
        self._current_user = user
        self.authenticated.emit(user)
