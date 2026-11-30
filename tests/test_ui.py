import os
import subprocess
import sys
from datetime import date
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from PySide6.QtCore import Qt, QDate, QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QLabel, QLineEdit, QMessageBox, QTableView

from sam_core import config
from sam_core.attendance import AttendanceService
from sam_core.backup import BackupService
from sam_core.audit import AuditService
from sam_core.database import Database
from sam_core.employees import EmployeeService
from sam_core.models import User
from sam_core.permissions import ROLE_PERMISSIONS
from sam_core.users import UserService
from sam_ui.about_page import AboutPage
from sam_ui.attendance_page import AttendancePage
from sam_ui.audit_page import AuditPage
from sam_ui.backup_page import BackupPage
from sam_ui.dashboard import DashboardPage
from sam_ui.employees_page import EmployeeDialog, EmployeesPage
from sam_ui.login import LoginWindow
from sam_ui.main_window import MainWindow
from sam_ui.permissions_page import PermissionsPage
from sam_ui.records_page import RecordsPage
from sam_ui import records_page as records_module
from sam_ui.settings_page import SettingsPage
from sam_ui.splash import SplashScreen
from sam_ui.styles import apply_appearance, ARABIC_FONT_FAMILIES
from sam_ui.users_page import UsersPage
from sam_ui.widgets import save_settings

NAV_LABELS = [
    "لوحة التحكم", "الموظفون", "تسجيل التحضير", "سجل العمليات", "التقارير",
    "التقارير المالية", "المستخدمون", "الصلاحيات", "سجل التدقيق",
    "النسخ الاحتياطي", "الإعدادات", "حول البرنامج",
]
PAGES = [
    DashboardPage, EmployeesPage, AttendancePage, RecordsPage, UsersPage,
    PermissionsPage, AuditPage, BackupPage, SettingsPage, AboutPage,
]


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(config, "EXPORT_DIR", tmp_path / "exports")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
    database = Database(tmp_path / "sam_test.db")
    database.initialize()
    return database


@pytest.fixture
def audit(db):
    return AuditService(db)


@pytest.fixture
def admin(db, audit):
    return UserService(db, audit).setup_first_admin("مدير النظام", "admin", "StrongPass1!")


def _add_employee(db, actor, *, number="EMP-001", name="أحمد محمد", regular_rate=10,
                  overtime_rate=15, notes=""):
    employee_id = EmployeeService(db, AuditService(db)).add_employee({
        "employee_no": number,
        "full_name": name,
        "job_title": "فني",
        "department": "الإنتاج",
        "phone": "01000000000",
        "regular_rate": regular_rate,
        "overtime_rate": overtime_rate,
        "hire_date": "2026-01-01",
        "notes": notes,
    }, actor)
    return employee_id


def _add_attendance(db, actor, employee_id, work_date, start_time, end_time, *, notes=""):
    return AttendanceService(db, AuditService(db)).save_attendance({
        "employee_id": employee_id,
        "work_date": work_date,
        "start_time": start_time,
        "end_time": end_time,
        "period": "صباحاً" if start_time < "12:00" else "مساءً",
        "notes": notes,
    }, actor)


def _settings(db):
    with db.connection() as connection:
        return {row["key"]: row["value"] for row in connection.execute("SELECT key, value FROM settings")}


def _table_rows(table):
    model = table.model()
    return [
        [model.data(model.index(row, column)) for column in range(model.columnCount())]
        for row in range(model.rowCount())
    ]


def _table_ids(table):
    model = table.model()
    return [
        model.item(row, 0).data(Qt.ItemDataRole.UserRole)
        for row in range(model.rowCount())
    ]


def _rendered_text(widget):
    texts = []
    for label in widget.findChildren(QLabel):
        texts.append(label.text())
    for edit in widget.findChildren(QLineEdit):
        texts.append(edit.text())
    for table in widget.findChildren(QTableView):
        model = table.model()
        if model:
            for row in range(model.rowCount()):
                for column in range(model.columnCount()):
                    index = model.index(row, column)
                    texts.append(str(model.data(index)))
    return texts


def _close_message_boxes():
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QMessageBox) and widget.isVisible():
            widget.accept()


def _main_backup_timer(window):
    timers = window.findChildren(QTimer, options=Qt.FindChildOption.FindDirectChildrenOnly)
    assert len(timers) == 1, "MainWindow must own exactly one automatic-backup timer"
    timer = timers[0]
    assert timer.interval() == 60_000
    assert timer.isActive()
    return timer


def test_ui_imports_leave_real_core_modules_intact():
    from sam_core import attendance, calculations, database
    from sam_ui import widgets

    assert sys.modules["sam_core.calculations"] is calculations
    assert sys.modules["sam_core.attendance"] is attendance
    assert sys.modules["sam_core.database"] is database
    assert Path(calculations.__file__).resolve() == ROOT / "sam_core" / "calculations.py"
    assert widgets.AuditService is AuditService
    assert widgets.has_permission.__module__ == "sam_core.permissions"


def test_splash_emits_finished_without_blocking(qtbot):
    splash = SplashScreen(duration_ms=40)
    qtbot.addWidget(splash)
    seen = []
    splash.finished.connect(lambda: seen.append(True))
    with qtbot.waitSignal(splash.finished, timeout=1000):
        splash.start()
    assert seen == [True]
    assert [label.text() for label in splash.letter_labels] == ["S", "A", "M"]


def test_first_admin_setup_emits_authenticated_user(qtbot, db):
    login = LoginWindow(db)
    qtbot.addWidget(login)
    assert login.stacked.currentWidget() is login.setup_page
    assert not login.setup_password.text() and not login.setup_username.text()
    login.setup_full_name.setText("مدير النظام")
    login.setup_username.setText("admin")
    login.setup_password.setText("Admin@12345")
    login.setup_confirm.setText("Admin@12345")
    with qtbot.waitSignal(login.authenticated, timeout=1000) as signal:
        qtbot.mouseClick(login.setup_button, Qt.LeftButton)
    assert signal.args[0].role == "admin"
    assert login.user_service.count_users() == 1


def test_login_rejects_wrong_password_and_accepts_correct_one(qtbot, db, admin):
    login = LoginWindow(db)
    qtbot.addWidget(login)
    assert login.stacked.currentWidget() is login.login_page
    login.username_edit.setText("admin")
    login.password_edit.setText("wrong-password")
    qtbot.mouseClick(login.login_button, Qt.LeftButton)
    assert "غير صحيحة" in login.error_label.text()
    login.password_edit.setText("StrongPass1!")
    with qtbot.waitSignal(login.authenticated, timeout=1000) as signal:
        qtbot.mouseClick(login.login_button, Qt.LeftButton)
    assert signal.args[0].username == "admin"


def test_main_window_has_twelve_working_navigation_actions(qtbot, db, admin):
    window = MainWindow(db, admin)
    qtbot.addWidget(window)
    window.show()
    assert [action.text() for action in window.nav_actions] == NAV_LABELS
    for index, action in enumerate(window.nav_actions):
        action.trigger()
        qtbot.wait(10)
        assert window.page_stack.currentIndex() == index
        assert window.page_stack.currentWidget() is not None


def test_dashboard_recent_operations_are_arabic_not_raw_json(qtbot, db, admin):
    employee_id = _add_employee(db, admin, regular_rate=25.5, overtime_rate=40.25)
    _add_attendance(db, admin, employee_id, "2026-11-28", "08:00", "18:00")
    page = DashboardPage(db, admin)
    qtbot.addWidget(page)

    rows = _table_rows(page.recent_table)
    attendance_row = next(row for row in rows if row[2] == "إضافة تحضير")
    assert "2026-11-28" in attendance_row[3]
    assert "10 س 0 د" in attendance_row[3]
    assert "284.50" in attendance_row[3]
    assert "employee_id" not in attendance_row[3]
    assert "{" not in attendance_row[3]


@pytest.mark.parametrize(
    "use_configured_path", (False, True), ids=("default-path", "configured-path")
)
def test_main_window_auto_backup_creates_one_daily_backup(
    qtbot, db, admin, tmp_path, use_configured_path
):
    backup_dir = tmp_path / ("custom-backups" if use_configured_path else "unused")
    settings = {"auto_backup": True}
    if use_configured_path:
        settings["backup_path"] = str(backup_dir)
    else:
        backup_dir = config.BACKUP_DIR
    save_settings(db, settings)

    window = MainWindow(db, admin)
    qtbot.addWidget(window)
    window.show()
    assert window.page_stack.currentWidget() is window.pages["dashboard"]
    assert not window.pages["backup"].findChildren(QTimer)
    timer = _main_backup_timer(window)

    timer.timeout.emit()
    backups = list(backup_dir.glob("sam_backup_*.db"))
    assert len(backups) == 1
    assert "نسخة تلقائية يومية" in backups[0].name
    assert "نجاح" in window.statusBar().currentMessage()
    first_names = {path.name for path in backups}

    timer.timeout.emit()
    assert {path.name for path in backup_dir.glob("sam_backup_*.db")} == first_names


def test_main_window_auto_backup_disabled_creates_none(qtbot, db, admin, tmp_path):
    backup_dir = tmp_path / "disabled-backups"
    save_settings(db, {"auto_backup": False, "backup_path": str(backup_dir)})
    window = MainWindow(db, admin)
    qtbot.addWidget(window)

    _main_backup_timer(window).timeout.emit()

    assert list(backup_dir.glob("sam_backup_*.db")) == []


def test_main_window_auto_backup_reads_settings_on_next_tick(qtbot, db, admin, tmp_path):
    backup_dir = tmp_path / "changed-settings-backups"
    save_settings(db, {"auto_backup": False, "backup_path": str(backup_dir)})
    window = MainWindow(db, admin)
    qtbot.addWidget(window)
    timer = _main_backup_timer(window)

    save_settings(db, {"auto_backup": True})
    timer.timeout.emit()
    first_names = {path.name for path in backup_dir.glob("sam_backup_*.db")}
    assert len(first_names) == 1

    save_settings(db, {"auto_backup": False})
    timer.timeout.emit()
    assert {path.name for path in backup_dir.glob("sam_backup_*.db")} == first_names


def test_main_window_auto_backup_skips_existing_daily_backup(qtbot, db, admin, tmp_path):
    backup_dir = tmp_path / "existing-backups"
    BackupService(db, backup_dir).create_backup(admin, label="manual")
    save_settings(db, {"auto_backup": True, "backup_path": str(backup_dir)})
    window = MainWindow(db, admin)
    qtbot.addWidget(window)

    _main_backup_timer(window).timeout.emit()

    backups = list(backup_dir.glob("sam_backup_*.db"))
    assert len(backups) == 1
    assert "manual" in backups[0].name


def test_main_window_auto_backup_failure_is_shown_in_arabic(qtbot, db, admin, tmp_path):
    blocked_path = tmp_path / "backup-path-is-a-file"
    blocked_path.write_text("not a directory", encoding="utf-8")
    save_settings(db, {"auto_backup": True, "backup_path": str(blocked_path)})
    window = MainWindow(db, admin)
    qtbot.addWidget(window)

    _main_backup_timer(window).timeout.emit()

    status = window.statusBar().currentMessage()
    assert "تعذر" in status
    assert any("\u0600" <= character <= "\u06ff" for character in status)


def test_main_window_stops_auto_backup_timer_on_close(qtbot, db, admin):
    window = MainWindow(db, admin)
    qtbot.addWidget(window)
    timer = _main_backup_timer(window)

    window.close()

    assert not timer.isActive()


def test_rtl_arabic_font_and_western_digits(qtbot, db, admin):
    app = QApplication.instance()
    apply_appearance(app)
    assert app.layoutDirection() == Qt.RightToLeft
    assert any(font in app.font().family() for font in ARABIC_FONT_FAMILIES)
    window = MainWindow(db, admin)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    texts = []
    for page in [window.page_stack.widget(i) for i in range(window.page_stack.count())]:
        texts.extend(_rendered_text(page))
    rendered = "\n".join(texts)
    assert not any(digit in rendered for digit in "٠١٢٣٤٥٦٧٨٩")
    assert "1234567890" in rendered


@pytest.mark.parametrize("page_type", PAGES)
def test_core_pages_construct_for_admin(qtbot, db, admin, page_type):
    page = page_type(db, admin)
    qtbot.addWidget(page)
    assert page.layoutDirection() == Qt.RightToLeft
    assert page.isEnabled()


def test_permissions_hide_management_controls(qtbot, db):
    viewer = User(99, "viewer", "مشاهد", "viewer", True)
    employees = EmployeesPage(db, viewer)
    attendance = AttendancePage(db, viewer)
    users = UsersPage(db, viewer)
    settings = SettingsPage(db, viewer)
    window = MainWindow(db, viewer)
    for widget in (employees, attendance, users, settings, window):
        qtbot.addWidget(widget)
    assert employees.add_button.isHidden()
    assert employees.edit_button.isHidden()
    assert employees.delete_button.isHidden()
    assert attendance.save_button.isHidden()
    assert users.add_button.isHidden()
    assert settings.save_button.isHidden()
    window.show()
    assert not window.action_for("users").isVisible()
    assert window.action_for("financial_reports").isVisible()
    assert not window.action_for("backup").isVisible()
    assert not window.action_for("settings").isVisible()
    audit = AuditPage(db, viewer)
    qtbot.addWidget(audit)
    assert audit.table.editTriggers() == QTableView.EditTriggers.NoEditTriggers


@pytest.mark.parametrize(
    "page_type, alias, legacy_permissions",
    (
        (DashboardPage, "dashboard.view", set()),
        (EmployeesPage, "employees.manage", {"employees.view"}),
        (RecordsPage, "records.view", {"attendance.view"}),
        (SettingsPage, "settings.manage", {"settings.view"}),
    ),
)
def test_scoped_pages_require_current_ui_permission_aliases(
    qtbot, db, monkeypatch, page_type, alias, legacy_permissions
):
    monkeypatch.setitem(ROLE_PERMISSIONS, "legacy_only", set(legacy_permissions))
    denied = page_type(db, User(98, "legacy", "حساب قديم", "legacy_only", True))
    qtbot.addWidget(denied)
    assert denied.content_widget.isHidden()
    assert not denied.denied_label.isHidden()

    monkeypatch.setitem(ROLE_PERMISSIONS, "alias_only", {alias})
    allowed = page_type(db, User(97, "alias", "حساب الصلاحية", "alias_only", True))
    qtbot.addWidget(allowed)
    assert not allowed.content_widget.isHidden()


def test_attendance_live_overnight_preview_and_save(qtbot, db, admin):
    employee_id = _add_employee(db, admin)
    page = AttendancePage(db, admin)
    qtbot.addWidget(page)
    page.employee_combo.setCurrentIndex(page.employee_combo.findData(employee_id))
    page.date_edit.setDate(QDate(2026, 1, 2))
    page.start_time_edit.setText("10:00")
    page.start_period.setCurrentIndex(1)
    page.end_time_edit.setText("7:00")
    page.end_period.setCurrentIndex(0)
    qtbot.wait(10)
    assert page.preview_values["regular"].text() == "8.00"
    assert page.preview_values["overtime"].text() == "9.00"
    assert page.preview_values["amount"].text() == "215.00"
    assert "الجمعة" in page.day_label.text()
    page.notes_edit.setText("وردية ليلية")
    qtbot.mouseClick(page.save_button, Qt.LeftButton)
    qtbot.wait(20)
    records = AttendanceService(db, AuditService(db)).list_records()
    assert len(records) == 1
    assert records[0]["duration_minutes"] == 540
    assert records[0]["start_time"] == "22:00"
    assert records[0]["end_time"] == "07:00"


def test_attendance_preview_uses_actual_duration_not_friday_total(qtbot, db, admin):
    employee_id = _add_employee(db, admin)
    page = AttendancePage(db, admin)
    qtbot.addWidget(page)
    page.employee_combo.setCurrentIndex(page.employee_combo.findData(employee_id))
    page.date_edit.setDate(QDate(2026, 1, 2))
    page.start_time_edit.setText("10:00")
    page.start_period.setCurrentIndex(1)
    page.end_time_edit.setText("7:00")
    page.end_period.setCurrentIndex(0)
    qtbot.wait(10)
    assert page.preview_values["hours"].text() == "9 س 0 د"


def test_attendance_preview_prefers_total_amount_cents(qtbot, db, admin, monkeypatch):
    employee_id = _add_employee(db, admin)
    page = AttendancePage(db, admin)
    qtbot.addWidget(page)
    page.employee_combo.setCurrentIndex(page.employee_combo.findData(employee_id))
    page.date_edit.setDate(QDate(2026, 1, 5))
    page.start_time_edit.setText("8:00")
    page.start_period.setCurrentIndex(0)
    page.end_time_edit.setText("10:00")
    page.end_period.setCurrentIndex(0)
    original_preview = page.editor.attendance_service.preview

    def preview_with_legacy_amount(payload):
        return {**original_preview(payload), "amount": 999}

    monkeypatch.setattr(page.editor.attendance_service, "preview", preview_with_legacy_amount)
    page.editor.preview()
    assert page.preview_values["amount"].text() == "20.00"


def test_dashboard_dues_use_total_amount_cents(qtbot, db, admin):
    employee_id = _add_employee(db, admin, regular_rate=10, overtime_rate=15)
    _add_attendance(db, admin, employee_id, "2026-01-05", "08:00", "10:00")
    page = DashboardPage(db, admin)
    qtbot.addWidget(page)
    page.refresh(date(2026, 1, 5))
    assert page.error_label.isHidden()
    assert page.cards["dues"].value_label.text() == "20.00 ج.م"


def test_dashboard_friday_preparation_uses_duration_minutes(qtbot, db, admin):
    employee_id = _add_employee(db, admin, regular_rate=10, overtime_rate=15)
    _add_attendance(db, admin, employee_id, "2026-01-02", "15:00", "18:00")
    record = AttendanceService(db, AuditService(db)).list_records()[0]
    assert record["duration_minutes"] == 180
    assert record["total_minutes"] == 660
    page = DashboardPage(db, admin)
    qtbot.addWidget(page)
    page.refresh(date(2026, 1, 2))
    assert page.cards["preparation"].value_label.text() == "3 س 0 د"
    assert page.cards["regular"].value_label.text() == "8 س 0 د"
    assert page.cards["overtime"].value_label.text() == "3 س 0 د"
    assert page.cards["dues"].value_label.text() == "125.00 ج.م"


def test_records_render_cent_amounts_and_actual_minutes(qtbot, db, admin):
    employee_id = _add_employee(db, admin, regular_rate=10, overtime_rate=15)
    _add_attendance(db, admin, employee_id, "2026-01-02", "15:00", "18:00", notes="تحضير الجمعة")
    page = RecordsPage(db, admin)
    qtbot.addWidget(page)
    assert page.error_label.isHidden()
    rows = _table_rows(page.table)
    assert len(rows) == 1
    assert rows[0][5] == "3 س 0 د"
    assert rows[0][6] == "8.00"
    assert rows[0][7] == "3.00"
    assert rows[0][8] == "125.00 ج.م"
    assert rows[0][9] == "تحضير الجمعة"


def test_employee_edit_populates_all_fields_and_preserves_notes(qtbot, db, admin, monkeypatch):
    employee_id = _add_employee(db, admin, notes="ملاحظة مهمة 123")
    employee = EmployeeService(db, AuditService(db)).get_employee(employee_id)
    page = EmployeesPage(db, admin)
    qtbot.addWidget(page)
    dialog = EmployeeDialog(employee=employee, departments=["الإنتاج"])
    qtbot.addWidget(dialog)
    assert dialog.employee_number_edit.text() == "EMP-001"
    assert dialog.full_name_edit.text() == "أحمد محمد"
    assert dialog.job_title_edit.text() == "فني"
    assert dialog.department_combo.currentText() == "الإنتاج"
    assert dialog.phone_edit.text() == "01000000000"
    assert dialog.regular_rate_edit.text() == "10.00"
    assert dialog.overtime_rate_edit.text() == "15.00"
    assert dialog.hire_date_edit.date() == QDate(2026, 1, 1)
    assert dialog.status_combo.currentData() is True
    assert dialog.notes_edit.toPlainText() == "ملاحظة مهمة 123"

    dialog.phone_edit.setText("01111111111")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.payload["notes"] == "ملاحظة مهمة 123"
    monkeypatch.setattr("sam_ui.employees_page.inform", lambda *args, **kwargs: None)
    assert page._save_employee(dialog.payload, employee)
    updated = EmployeeService(db, AuditService(db)).get_employee(employee_id)
    assert updated["phone"] == "01111111111"
    assert updated["notes"] == "ملاحظة مهمة 123"
    assert page.error_label.isHidden()
    assert _table_rows(page.table)[0][9] == "ملاحظة مهمة 123"


@pytest.mark.parametrize("sort_key", ("duration", "amount"))
def test_records_sort_duration_and_amount_numerically(qtbot, db, admin, sort_key):
    short_id = _add_employee(db, admin, number="EMP-SHORT", name="قصير مكلف", regular_rate=100, overtime_rate=150)
    long_id = _add_employee(db, admin, number="EMP-LONG", name="طويل رخيص", regular_rate=10, overtime_rate=15)
    if sort_key == "duration":
        short_day, long_day = "2026-01-05", "2026-01-06"
        expected = [short_id, long_id]
    else:
        short_day, long_day = "2026-01-06", "2026-01-05"
        expected = [long_id, short_id]
    short_record = _add_attendance(db, admin, short_id, short_day, "08:00", "10:00")
    long_record = _add_attendance(db, admin, long_id, long_day, "08:00", "11:00")
    page = RecordsPage(db, admin)
    qtbot.addWidget(page)
    assert page.error_label.isHidden()
    page.sort_combo.setCurrentIndex(page.sort_combo.findData(sort_key))
    assert _table_ids(page.table) == expected


def test_record_details_derive_hours_from_minutes(qtbot, db, admin, monkeypatch):
    employee_id = _add_employee(db, admin, regular_rate=10, overtime_rate=15)
    _add_attendance(db, admin, employee_id, "2026-01-02", "15:00", "18:00")
    record = AttendanceService(db, AuditService(db)).list_records()[0]
    page = RecordsPage(db, admin)
    qtbot.addWidget(page)
    messages = []
    monkeypatch.setattr(page, "_selected_record", lambda: record)
    monkeypatch.setattr(
        records_module, "inform",
        lambda parent, title, message, error=False: messages.append(message),
    )
    page._details()
    assert len(messages) == 1
    assert "الساعات العادية: 8.00" in messages[0]
    assert "الساعات الإضافية: 3.00" in messages[0]
    assert "المبلغ: 125.00 ج.م" in messages[0]


def test_settings_save_actual_key_values(qtbot, db, admin):
    page = SettingsPage(db, admin)
    qtbot.addWidget(page)
    page.organization_edit.setText("مؤسسة الاختبار")
    page.currency_edit.setText("ج.م")
    page.regular_rate_edit.setText("25.5")
    page.overtime_rate_edit.setText("40")
    page.sound_checkbox.setChecked(False)
    page.reduced_motion_checkbox.setChecked(True)
    page.auto_backup_checkbox.setChecked(True)
    qtbot.mouseClick(page.save_button, Qt.LeftButton)
    rows = _settings(db)
    assert rows["organization_name"] == "مؤسسة الاختبار"
    assert rows["default_regular_rate"] == "25.5"
    assert rows["default_overtime_rate"] == "40"
    assert rows["sound_enabled"] == "0"
    assert rows["reduced_motion"] == "1"
    assert rows["auto_backup"] == "1"


def test_print_settings_have_arabic_controls_and_persist(qtbot, db, admin):
    page = SettingsPage(db, admin)
    qtbot.addWidget(page)
    paper = page.findChild(QComboBox, "print-paper")
    orientation = page.findChild(QComboBox, "print-orientation")
    margin = page.findChild(QLineEdit, "print-margin-mm")
    assert paper is not None
    assert orientation is not None
    assert margin is not None
    assert [paper.itemData(i) for i in range(paper.count())] == ["A4", "A5", "Letter"]
    assert [orientation.itemData(i) for i in range(orientation.count())] == ["Landscape", "Portrait"]
    assert paper.currentData() == "A4"
    assert orientation.currentData() == "Landscape"
    assert margin.text() == "5"
    labels = {label.text() for label in page.findChildren(QLabel)}
    assert {"حجم الورق", "اتجاه الطباعة", "هامش الطباعة (مم)"} <= labels
    assert not any(digit in " ".join(_rendered_text(page)) for digit in "٠١٢٣٤٥٦٧٨٩")

    paper.setCurrentIndex(paper.findData("A5"))
    orientation.setCurrentIndex(orientation.findData("Portrait"))
    margin.setText("12.5")
    qtbot.mouseClick(page.save_button, Qt.LeftButton)
    rows = _settings(db)
    assert rows["print_paper"] == "A5"
    assert rows["print_orientation"] == "Portrait"
    assert rows["print_margin_mm"] == "12.5"

    restored = SettingsPage(db, admin)
    qtbot.addWidget(restored)
    assert restored.print_paper_combo.currentData() == "A5"
    assert restored.print_orientation_combo.currentData() == "Portrait"
    assert restored.print_margin_edit.text() == "12.5"


@pytest.mark.parametrize("value", ("", "0", "-1", "51", "nan", "inf", "abc"))
def test_print_margin_rejects_invalid_values(qtbot, db, admin, value):
    page = SettingsPage(db, admin)
    qtbot.addWidget(page)
    margin = page.findChild(QLineEdit, "print-margin-mm")
    assert margin is not None
    margin.setText(value)
    qtbot.mouseClick(page.save_button, Qt.LeftButton)
    assert not page.error_label.isHidden()
    assert "هامش" in page.error_label.text()
    assert "50" in page.error_label.text()
    assert "print_margin_mm" not in _settings(db)


@pytest.mark.parametrize("value", ("0.01", "50"))
def test_print_margin_accepts_positive_boundaries(qtbot, db, admin, value):
    page = SettingsPage(db, admin)
    qtbot.addWidget(page)
    margin = page.findChild(QLineEdit, "print-margin-mm")
    assert margin is not None
    margin.setText(value)
    qtbot.mouseClick(page.save_button, Qt.LeftButton)
    assert page.error_label.isHidden()
    assert _settings(db)["print_margin_mm"] == value


def test_users_page_creates_role_selected_user(qtbot, db, admin):
    page = UsersPage(db, admin)
    qtbot.addWidget(page)

    def complete_dialog():
        dialog = next(w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
        dialog.full_name_edit.setText("مستخدم عادي")
        dialog.username_edit.setText("user1")
        dialog.password_edit.setText("User@12345")
        dialog.confirm_edit.setText("User@12345")
        dialog.role_combo.setCurrentIndex(dialog.role_combo.findData("user"))
        qtbot.mouseClick(dialog.save_button, Qt.LeftButton)

    QTimer.singleShot(0, complete_dialog)
    qtbot.mouseClick(page.add_button, Qt.LeftButton)
    qtbot.wait(20)
    users = UserService(db, AuditService(db)).list_users()
    assert len(users) == 2
    assert next(user for user in users if user["username"] == "user1")["role"] == "user"


def test_real_core_ui_integration_in_subprocess(tmp_path):
    script = r'''
from datetime import date
from pathlib import Path
from PySide6.QtCore import QDate, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from sam_core import config
from sam_core.database import Database
from sam_core.audit import AuditService
from sam_core.users import UserService
from sam_core.employees import EmployeeService
from sam_core.attendance import AttendanceService
from sam_ui.attendance_page import AttendancePage
from sam_ui.backup_page import BackupPage
from sam_ui.dashboard import DashboardPage
from sam_ui.employees_page import EmployeesPage
from sam_ui.records_page import RecordsPage
from sam_ui.settings_page import SettingsPage
from sam_ui.main_window import MainWindow
from sam_ui.reports_page import ReportsPage
from sam_ui.financial_reports_page import FinancialReportsPage

app = QApplication([])
db = Database(config.DB_PATH)
db.initialize()
audit = AuditService(db)
admin = UserService(db, audit).setup_first_admin("مدير الاختبار", "admin", "Admin@12345")
employee_id = EmployeeService(db, audit).add_employee({
    "employee_no": "EMP-100", "full_name": "موظف الاختبار", "job_title": "فني",
    "department": "الإنتاج", "phone": "01000000000", "regular_rate": 10,
    "overtime_rate": 15, "hire_date": "2026-01-01", "notes": "",
}, admin)
attendance = AttendanceService(db, audit)
employees_page = EmployeesPage(db, admin)
def complete_employee_dialog():
    dialog = next(w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    dialog.employee_number_edit.setText("EMP-101")
    dialog.full_name_edit.setText("موظف الواجهة")
    dialog.job_title_edit.setText("مشغل")
    dialog.department_combo.setEditText("الإنتاج")
    dialog.phone_edit.setText("01100000000")
    dialog.regular_rate_edit.setText("20")
    dialog.overtime_rate_edit.setText("30")
    dialog.save_button.click()
def close_message_boxes():
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QMessageBox) and widget.isVisible():
            yes = next((button for button in widget.buttons() if button.text() == "نعم"), None)
            if yes is not None:
                yes.click()
            else:
                widget.accept()
QTimer.singleShot(0, complete_employee_dialog)
QTimer.singleShot(50, close_message_boxes)
employees_page.add_button.click()
assert any(item["employee_no"] == "EMP-101" for item in employees_page.employees_service.list_employees())
users = UserService(db, audit)
users.create_user({"full_name": "مسؤول", "username": "manager", "password": "Manager@123", "role": "manager"}, admin)
manager = users.authenticate("manager", "Manager@123")
manager_employees = EmployeesPage(db, manager)
assert not manager_employees.add_button.isHidden()
page = AttendancePage(db, admin)
index = page.employee_combo.findData(employee_id)
assert index >= 0
page.employee_combo.setCurrentIndex(index)
page.date_edit.setDate(QDate(2026, 1, 2))
page.start_time_edit.setText("10:00")
page.start_period.setCurrentIndex(1)
page.end_time_edit.setText("7:00")
page.end_period.setCurrentIndex(0)
assert page.preview_values["regular"].text() == "8.00"
assert page.preview_values["overtime"].text() == "9.00"
assert page.preview_values["amount"].text() == "215.00"
page.save_button.click()
records = attendance.list_records()
assert len(records) == 1 and records[0]["work_date"] == "2026-01-02"
dashboard = DashboardPage(db, admin)
dashboard.refresh(date(2026, 1, 2))
assert dashboard.cards["dues"].value_label.text().startswith("375.00"), ({key: card.value_label.text() for key, card in dashboard.cards.items()}, dashboard.error_label.text())
assert dashboard.cards["preparation"].value_label.text() == "9 س 0 د"
assert dashboard.cards["regular"].value_label.text() == "16 س 0 د"
assert dashboard.cards["overtime"].value_label.text() == "9 س 0 د"
users.create_user({"full_name": "مستخدم", "username": "user1", "password": "User@12345", "role": "user"}, admin)
regular_user = users.authenticate("user1", "User@12345")
records_page = RecordsPage(db, regular_user)
assert not records_page.edit_button.isHidden()
assert not records_page.delete_button.isHidden()
def complete_record_dialog():
    dialog = next(w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible())
    dialog.editor.end_time_edit.setText("08:00")
    dialog.editor.end_period.setCurrentIndex(0)
    dialog.save_button.click()
QTimer.singleShot(0, complete_record_dialog)
records_page.edit_button.click()
assert attendance.list_records()[0]["end_time"] == "08:00", (attendance.list_records(), records_page.error_label.text())
assert records_page.delete_button.isEnabled()
QTimer.singleShot(0, close_message_boxes)
records_page.delete_button.click()
assert attendance.list_records() == [], (attendance.list_records(), records_page.error_label.text())
actions = {item["action"] for item in audit.list_logs()}
assert {"attendance_update", "attendance_delete"} <= actions, actions
backup_page = BackupPage(db, admin)
backup_path = backup_page._create_backup("قبل الاستعادة")
assert backup_path and backup_page.backup_service.verify_backup(backup_path)
backup_page.table.setCurrentIndex(backup_page.table.model().index(0, 0))
backup_page._verify()
assert backup_page._verified[backup_path] == "سليمة"
backup_page.table.setCurrentIndex(backup_page.table.model().index(0, 0))
QTimer.singleShot(0, close_message_boxes)
backup_page.restore_button.click()
assert "تمت استعادة النسخة بنجاح" in backup_page.status_label.text()
backups = backup_page.backup_service.list_backups()
assert len(backups) == 2
assert sum("before_restore" in Path(item["path"]).name for item in backups) == 1
settings = SettingsPage(db, admin)
settings.organization_edit.setText("منشأة حقيقية")
settings.save_button.click()
manager_settings = SettingsPage(db, manager)
assert not manager_settings.save_button.isHidden()
with db.connection() as connection:
    value = connection.execute("SELECT value FROM settings WHERE key='organization_name'").fetchone()[0]
assert value == "منشأة حقيقية"
window = MainWindow(db, admin)
assert len(window.nav_actions) == 12
assert isinstance(window.pages["reports"], ReportsPage)
assert isinstance(window.pages["financial_reports"], FinancialReportsPage)
app.processEvents()
window.close()
page.close()
settings.close()
print("REAL_CORE_OK")
'''
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["SAM_DATA_DIR"] = str(tmp_path)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, env=env,
        capture_output=True, text=True, encoding="utf-8", timeout=90,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert "REAL_CORE_OK" in result.stdout
