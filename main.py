"""SAM Preparation desktop application entry point."""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from sam_core import config
from sam_core.database import Database
from sam_core.audit import AuditService
from sam_ui.login import LoginWindow
from sam_ui.main_window import MainWindow
from sam_ui.splash import SplashScreen
from sam_ui.styles import apply_appearance
from sam_ui.widgets import audit_event, inform, load_settings, setting_is_true


class SamApplication:
    def __init__(self):
        self.app = QApplication.instance() or QApplication(sys.argv)
        self.app.setApplicationName(config.APP_NAME)
        self.app.setApplicationVersion(config.APP_VERSION)
        self.app.setOrganizationName("SAM Preparation")
        apply_appearance(self.app)
        self.db = None
        self.splash = None
        self.login = None
        self.main_window = None
        self.audit = None

    def run(self):
        try:
            self.db = Database(config.DB_PATH)
            self.db.initialize()
            self.audit = AuditService(self.db)
        except Exception as error:
            inform(self.app, "تعذر تشغيل البرنامج", f"تعذر فتح قاعدة البيانات المحلية. {error}", error=True)
            return 1
        self.app.aboutToQuit.connect(self._close_database)
        settings = load_settings(self.db)
        apply_appearance(
            self.app,
            setting_is_true(settings.get("reduced_motion", "0")),
            settings.get("appearance", "navy_gold"),
        )
        sound_path = config.resource_path("audio/splash.wav") if setting_is_true(settings.get("sound_enabled", "1")) else None
        self.splash = SplashScreen(
            duration_ms=3200,
            sound_path=sound_path,
            reduced_motion=setting_is_true(settings.get("reduced_motion", "0")),
        )
        self.splash.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.splash.finished.connect(self._show_login)
        self.splash.show()
        self.splash.start()
        return self.app.exec()

    def _show_login(self):
        if self.splash is not None:
            self.splash.close()
            self.splash.deleteLater()
            self.splash = None
        self._open_login()

    def _open_login(self):
        self.login = LoginWindow(self.db)
        self.login.authenticated.connect(self._authenticated)
        self.login.show()

    def _authenticated(self, user):
        if self.login is not None:
            self.login.hide()
        audit_event(self.audit, user, "تسجيل الدخول", user.username)
        self.main_window = MainWindow(self.db, user)
        self.main_window.logged_out.connect(self._return_to_login)
        self.main_window.showMaximized()

    def _return_to_login(self):
        if self.main_window is not None:
            self.main_window.close()
            self.main_window.deleteLater()
            self.main_window = None
        if self.login is not None:
            self.login.deleteLater()
            self.login = None
        self._open_login()

    def _close_database(self):
        if self.db is not None:
            close = getattr(self.db, "close", None)
            if close:
                close()
            self.db = None


def main():
    return SamApplication().run()


if __name__ == "__main__":
    raise SystemExit(main())
