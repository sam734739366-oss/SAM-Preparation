"""Real, isolated SAM Preparation startup-flow integration test."""

from functools import wraps
import os
from pathlib import Path
import subprocess
import sys
import traceback


ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
CHILD_ENV = "SAM_STARTUP_FLOW_CHILD"
SUCCESS_MARKER = "SAM_STARTUP_FLOW_OK"


def _exercise_startup_flow():
    from PySide6.QtCore import QEvent, Qt, QTimer
    from PySide6.QtWidgets import QApplication, QLabel

    from main import SamApplication
    from sam_core import config
    from sam_ui.dashboard import DashboardPage
    from sam_ui.login import LoginWindow
    from sam_ui.main_window import MainWindow
    from sam_ui.splash import SplashScreen

    western_digits = frozenset("0123456789")
    eastern_digits = frozenset("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")
    expected_nav_labels = (
        "لوحة التحكم", "الموظفون", "تسجيل التحضير", "سجل العمليات", "التقارير",
        "التقارير المالية", "المستخدمون", "الصلاحيات", "سجل التدقيق",
        "النسخ الاحتياطي", "الإعدادات", "حول البرنامج",
    )
    expected_nav_names = tuple(f"nav-{key}" for key in (
        "dashboard", "employees", "attendance", "records", "reports",
        "financial_reports", "users", "permissions", "audit", "backup",
        "settings", "about",
    ))

    data_root = Path(os.environ["SAM_DATA_DIR"]).resolve()
    assert Path(config.DB_PATH).resolve() == data_root / "database" / "sam.db"

    sam = SamApplication()
    app = sam.app
    transitions = []
    failures = []
    completed = []
    watchdog = QTimer(app)
    watchdog.setSingleShot(True)
    watchdog.setInterval(12_000)
    shutting_down = False

    def visible_label_text(widget):
        return "\n".join(
            label.text() for label in widget.findChildren(QLabel) if label.isVisible()
        )

    def assert_arabic_and_western(text):
        assert any("\u0600" <= character <= "\u06ff" for character in text), text
        assert any(character in western_digits for character in text), text
        assert not any(character in eastern_digits for character in text), text

    def shutdown():
        nonlocal shutting_down
        if shutting_down:
            return
        shutting_down = True
        watchdog.stop()
        for window in (sam.main_window, sam.login, sam.splash):
            if window is not None:
                window.close()
        app.quit()

    def guarded(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            try:
                function(*args, **kwargs)
            except Exception:
                failures.append(traceback.format_exc())
                shutdown()
        return wrapped

    @guarded
    def on_timeout():
        failures.append(
            "Startup flow exceeded the 12000 ms hard timeout; "
            f"observed transitions: {transitions!r}"
        )
        shutdown()

    @guarded
    def observe_splash():
        splash = sam.splash
        assert isinstance(splash, SplashScreen)
        assert splash.isVisible(), "SplashScreen was not shown"
        assert sam.login is None and sam.main_window is None
        assert splash.layoutDirection() == Qt.LayoutDirection.RightToLeft
        transitions.append("splash")

        def observe_login():
            login = sam.login
            assert sam.splash is None, "SplashScreen did not finish before login"
            assert isinstance(login, LoginWindow)
            assert login.isVisible(), "LoginWindow was not shown"
            assert login.stacked.currentWidget() is login.setup_page
            assert login.user_service.count_users() == 0
            assert login.layoutDirection() == Qt.LayoutDirection.RightToLeft
            rendered = visible_label_text(login)
            assert "إعداد حساب المدير الأول" in rendered
            assert "1234567890" in rendered
            assert_arabic_and_western(rendered)
            transitions.append("login")

            def on_authenticated(user):
                assert sam.main_window is not None
                assert sam.login is not None and sam.login.isHidden()
                assert user.username == "admin2026" and user.role == "admin"
                assert sam.login._current_user is user
                window = sam.main_window
                assert isinstance(window, MainWindow)
                assert window.isVisible(), "MainWindow was not shown"
                assert window.layoutDirection() == Qt.LayoutDirection.RightToLeft
                assert app.layoutDirection() == Qt.LayoutDirection.RightToLeft
                assert isinstance(window.pages["dashboard"], DashboardPage)
                assert window.page_stack.currentWidget() is window.pages["dashboard"]
                assert window.action_for("dashboard").isChecked()

                app.processEvents()
                assert len(window.nav_actions) == 12
                assert tuple(action.text() for action in window.nav_actions) == expected_nav_labels
                assert tuple(action.objectName() for action in window.nav_actions) == expected_nav_names
                assert all(action.isCheckable() and action.isVisible() for action in window.nav_actions)
                assert all(
                    page.layoutDirection() == Qt.LayoutDirection.RightToLeft
                    for page in window.pages.values()
                )

                rendered = visible_label_text(window)
                assert "لوحة التحكم" in rendered
                assert "إجمالي الموظفين" in rendered
                assert window.pages["dashboard"].cards["employees"].value_label.text() == "0"
                assert_arabic_and_western(rendered)
                assert login.setup_password.text() == ""
                assert login.setup_confirm.text() == ""

                with sam.db.connection() as connection:
                    row = connection.execute(
                        "SELECT username, role, password_hash FROM users"
                    ).fetchone()
                assert row["username"] == "admin2026" and row["role"] == "admin"
                algorithm, iterations, _, _ = row["password_hash"].split("$", 3)
                assert algorithm == "pbkdf2_sha256" and int(iterations) >= 100_000
                assert "Admin@12345" not in row["password_hash"]

                transitions.append("main_window")
                completed.append(True)
                shutdown()

            login.authenticated.connect(on_authenticated)
            QTimer.singleShot(0, complete_first_admin_setup)

        @guarded
        def complete_first_admin_setup():
            login = sam.login
            assert isinstance(login, LoginWindow)
            for field, value in (
                (login.setup_full_name, "مدير الاختبار"),
                (login.setup_username, "admin2026"),
                (login.setup_password, "Admin@12345"),
                (login.setup_confirm, "Admin@12345"),
            ):
                field.setText(value)
            assert login.setup_error.isHidden()
            login.setup_button.click()

        # This zero-delay callback runs inside app.exec(), before the 16 ms splash ticks.
        splash.finished.connect(observe_login)

    watchdog.timeout.connect(on_timeout)
    watchdog.start()
    QTimer.singleShot(0, observe_splash)
    try:
        sam.run()
    finally:
        shutdown()
        app.processEvents()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    assert transitions == ["splash", "login", "main_window"], transitions
    assert completed == [True], "First-admin UI setup did not authenticate"
    assert not failures, "\n\n".join(failures)
    print(SUCCESS_MARKER)


def test_sam_preparation_startup_flow(tmp_path):
    env = dict(os.environ)
    env.update({
        "QT_QPA_PLATFORM": "offscreen",
        "SAM_DATA_DIR": str(tmp_path.resolve()),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    })

    if env.get(CHILD_ENV) == "1":
        _exercise_startup_flow()
        return

    env[CHILD_ENV] = "1"
    result = subprocess.run(
        [
            str(VENV_PYTHON), "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider",
            str(Path(__file__).resolve()),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    output = result.stdout + ("\n" + result.stderr if result.stderr else "")
    assert result.returncode == 0, output
    assert SUCCESS_MARKER in result.stdout, output
    assert "1 passed" in result.stdout, output
