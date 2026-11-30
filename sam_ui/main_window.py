"""RTL main application shell with twelve functional navigation actions."""

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QScrollArea, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget,
)

try:
    from sam_core import config
except ImportError:
    import config
from sam_core.backup import BackupService
from sam_core.permissions import has_permission
from sam_ui.about_page import AboutPage
from sam_ui.attendance_page import AttendancePage
from sam_ui.audit_page import AuditPage
from sam_ui.backup_page import BackupPage
from sam_ui.dashboard import DashboardPage
from sam_ui.employees_page import EmployeesPage
from sam_ui.permissions_page import PermissionsPage
from sam_ui.records_page import RecordsPage
from sam_ui.settings_page import SettingsPage
from sam_ui.users_page import UsersPage
from sam_ui.widgets import (
    arabic_date, audit_event, button, friendly_error, inform, load_settings,
    setting_is_true,
)

try:
    from sam_ui.reports_page import ReportsPage
except ImportError:
    ReportsPage = None
try:
    from sam_ui.financial_reports_page import FinancialReportsPage
except ImportError:
    FinancialReportsPage = None


NAVIGATION = (
    ("dashboard", "لوحة التحكم"),
    ("employees", "الموظفون"),
    ("attendance", "تسجيل التحضير"),
    ("records", "سجل العمليات"),
    ("reports", "التقارير"),
    ("financial_reports", "التقارير المالية"),
    ("users", "المستخدمون"),
    ("permissions", "الصلاحيات"),
    ("audit", "سجل التدقيق"),
    ("backup", "النسخ الاحتياطي"),
    ("settings", "الإعدادات"),
    ("about", "حول البرنامج"),
)
PAGE_PERMISSIONS = {
    "dashboard": None,
    "employees": "employees.view",
    "attendance": "attendance.view",
    "records": "attendance.view",
    "reports": "reports.view",
    "financial_reports": "reports.financial",
    "users": "users.manage",
    "permissions": "users.manage",
    "audit": "audit.view",
    "backup": "backup.list",
    "settings": "settings.view",
    "about": None,
}
ROLE_LABELS = {
    "admin": "مدير النظام", "manager": "مسؤول", "user": "مستخدم عادي", "viewer": "عرض فقط",
}


class _UnavailablePage(QWidget):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setObjectName("page-title")
        message = QLabel(
            "صفحة التقارير غير متاحة حالياً في هذه النسخة المعزولة. "
            "سيتم ربطها تلقائياً عند إضافة وحدة التقارير."
        )
        message.setObjectName("page-subtitle")
        message.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(message)
        layout.addStretch()


class MainWindow(QMainWindow):
    logged_out = Signal()

    def __init__(self, db, user, parent=None):
        super().__init__(parent)
        self.db = db
        self.user = user
        self._session_closed = False
        self.setWindowTitle(f"SAM Preparation - {ROLE_LABELS.get(user.role, user.role)}")
        self.setMinimumSize(1250, 760)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setMinimumWidth(242)
        self.sidebar.setMaximumWidth(270)
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(16, 22, 16, 16)
        sidebar_layout.setSpacing(6)
        brand = QLabel("SAM")
        brand.setObjectName("brand")
        brand_subtitle = QLabel("PREPARATION")
        brand_subtitle.setObjectName("brand-subtitle")
        sidebar_layout.addWidget(brand)
        sidebar_layout.addWidget(brand_subtitle)
        sidebar_layout.addSpacing(12)
        user_label = QLabel(f"{user.full_name}\n{ROLE_LABELS.get(user.role, user.role)}")
        user_label.setObjectName("page-subtitle")
        user_label.setWordWrap(True)
        sidebar_layout.addWidget(user_label)
        sidebar_layout.addSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_container = QWidget()
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(5)
        self.action_group = QActionGroup(self)
        self.action_group.setExclusive(True)
        self.nav_actions = []
        self._actions = {}
        self._buttons = {}
        for key, label in NAVIGATION:
            action = QAction(label, self)
            action.setObjectName(f"nav-{key}")
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, page_key=key: self.navigate(page_key))
            nav_button = QToolButton()
            nav_button.setObjectName("nav-button")
            nav_button.setDefaultAction(action)
            nav_button.setSizePolicy(nav_button.sizePolicy().horizontalPolicy(), nav_button.sizePolicy().verticalPolicy())
            nav_button.setMinimumHeight(43)
            nav_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            nav_layout.addWidget(nav_button)
            self.action_group.addAction(action)
            self.nav_actions.append(action)
            self._actions[key] = action
            self._buttons[key] = nav_button
            if not self._allowed(key):
                action.setVisible(False)
                nav_button.hide()
        nav_layout.addStretch()
        scroll.setWidget(nav_container)
        sidebar_layout.addWidget(scroll, 1)
        self.logout_button = button("تسجيل الخروج")
        self.logout_button.clicked.connect(self._logout)
        sidebar_layout.addWidget(self.logout_button)
        root.addWidget(self.sidebar)
        self.page_stack = QStackedWidget(central)
        root.addWidget(self.page_stack, 1)
        self.setCentralWidget(central)
        self.pages = {}
        self._build_pages()
        self._connect_page_updates()
        self.statusBar().showMessage(f"{arabic_date(date.today())} - {user.full_name}")
        initial = next((key for key, _ in NAVIGATION if self._allowed(key)), None)
        if initial:
            self.navigate(initial)
        else:
            inform(self, "صلاحيات الوصول", "لا توجد صفحة متاحة لحسابك. تواصل مع مدير النظام.")
        self._auto_backup_timer = QTimer(self)
        self._auto_backup_timer.setInterval(60_000)
        self._auto_backup_timer.timeout.connect(self._auto_backup_tick)
        self._auto_backup_timer.start()

    def _auto_backup_tick(self):
        settings = load_settings(self.db)
        if not setting_is_true(settings.get("auto_backup", "0")):
            return
        self.statusBar().showMessage("جارٍ إنشاء النسخة الاحتياطية التلقائية اليومية...")
        QApplication.processEvents()
        try:
            value = str(settings.get("backup_path", "")).strip()
            directory = Path(value).expanduser() if value else Path(config.BACKUP_DIR)
            service = BackupService(self.db, directory)
            today = date.today()
            today_text = today.isoformat()
            filename_date = today.strftime("%Y%m%d")
            for backup in service.list_backups():
                path = Path(str(backup.get("path", "")))
                created_at = str(backup.get("created_at", ""))
                if created_at.startswith(today_text) or path.name.startswith(f"sam_backup_{filename_date}_"):
                    self.statusBar().showMessage("توجد نسخة احتياطية لليوم، لا حاجة لإنشاء نسخة أخرى.")
                    return
            service.create_backup(self.user, label="نسخة تلقائية يومية")
            self.statusBar().showMessage("تم إنشاء النسخة الاحتياطية التلقائية اليومية بنجاح.")
        except Exception as error:
            self.statusBar().showMessage(
                f"تعذر إنشاء النسخة الاحتياطية التلقائية اليومية. {friendly_error(error)}"
            )

    def _allowed(self, key):
        permission = PAGE_PERMISSIONS[key]
        if permission is None:
            return True
        try:
            return bool(has_permission(self.user.role, permission))
        except Exception:
            return False

    def _build_pages(self):
        page_types = {
            "dashboard": DashboardPage,
            "employees": EmployeesPage,
            "attendance": AttendancePage,
            "records": RecordsPage,
            "reports": ReportsPage,
            "financial_reports": FinancialReportsPage,
            "users": UsersPage,
            "permissions": PermissionsPage,
            "audit": AuditPage,
            "backup": BackupPage,
            "settings": SettingsPage,
            "about": AboutPage,
        }
        for key, label in NAVIGATION:
            page_type = page_types[key]
            if page_type is None:
                page = _UnavailablePage(label, self.page_stack)
            else:
                try:
                    page = page_type(self.db, self.user)
                except Exception:
                    page = _UnavailablePage(f"{label} - تعذر تحميل الصفحة", self.page_stack)
            self.pages[key] = page
            self.page_stack.addWidget(page)

    def action_for(self, key):
        return self._actions[key]

    def navigate(self, key):
        if key not in self.pages:
            return
        if not self._allowed(key):
            inform(self, "صلاحيات الوصول", "ليس لديك صلاحية لفتح هذه الصفحة.")
            return
        self.page_stack.setCurrentWidget(self.pages[key])
        self._actions[key].setChecked(True)
        self.statusBar().showMessage(f"{self._actions[key].text()} - {self.user.full_name}")

    def _connect_page_updates(self):
        if isinstance(self.pages["dashboard"], DashboardPage):
            self.pages["dashboard"].refresh()
        employees = self.pages["employees"]
        if isinstance(employees, EmployeesPage):
            employees.employees_changed.connect(self.pages["dashboard"].refresh)
            employees.employees_changed.connect(self.pages["attendance"].load_employees)
        attendance = self.pages["attendance"]
        if isinstance(attendance, AttendancePage):
            attendance.attendance_saved.connect(self.pages["records"].load_records)
            attendance.attendance_saved.connect(self.pages["dashboard"].refresh)
        records = self.pages["records"]
        if isinstance(records, RecordsPage):
            records.records_changed.connect(self.pages["dashboard"].refresh)
        settings = self.pages["settings"]
        if isinstance(settings, SettingsPage):
            settings.settings_saved.connect(self.pages["backup"].refresh_settings)
            settings.settings_saved.connect(self.pages["dashboard"].refresh)

    def _logout(self):
        if self._session_closed:
            return
        self._auto_backup_timer.stop()
        audit_event(self.audit if hasattr(self, "audit") else self.pages["dashboard"].audit, self.user, "تسجيل الخروج", self.user.username)
        self._session_closed = True
        self.logged_out.emit()

    def closeEvent(self, event):
        self._auto_backup_timer.stop()
        if not self._session_closed:
            audit_event(self.pages["dashboard"].audit, self.user, "تسجيل الخروج", self.user.username)
            self._session_closed = True
        super().closeEvent(event)
