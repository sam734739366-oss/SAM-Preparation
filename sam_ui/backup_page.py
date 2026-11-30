"""Manual/automatic backup, integrity verification, and safe restoration."""

from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit

try:
    from sam_core import config
except ImportError:
    import config
from sam_core.backup import BackupService
from sam_ui.styles import normalize_western_digits
from sam_ui.widgets import (
    BasePage, DataTable, arabic_datetime, as_rows, audit_event, button,
    button_row, confirm, filters_row, friendly_error, get_value, load_settings,
    progress, save_settings, setting_is_true,
)


class BackupPage(BasePage):
    page_title = "النسخ الاحتياطي والاستعادة"
    page_subtitle = "إنشاء نسخ محلية والتحقق من سلامتها واستعادتها بعد حفظ نسخة أمان"
    page_permission = "backup.list"

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.settings = load_settings(db)
        self.backup_service = None
        self._verified = {}
        self.backup_path_edit = QLineEdit()
        self.backup_path_edit.setPlaceholderText("مجلد حفظ النسخ الاحتياطي")
        self.browse_button = button("اختيار المجلد")
        self.save_path_button = button("حفظ المسار")
        self.browse_button.clicked.connect(self._browse)
        self.save_path_button.clicked.connect(self._save_path)
        self.body.addLayout(filters_row(self.backup_path_edit, self.browse_button, self.save_path_button))
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText("وصف اختياري للنسخة اليدوية")
        self.create_button = button("إنشاء نسخة احتياطية", primary=True)
        self.refresh_button = button("تحديث القائمة")
        self.create_button.clicked.connect(lambda: self._create_backup(self.label_edit.text().strip()))
        self.refresh_button.clicked.connect(self.load_backups)
        self.body.addLayout(button_row(self.label_edit, self.create_button, self.refresh_button))
        self.auto_backup_checkbox = QCheckBox("تفعيل النسخ الاحتياطي التلقائي اليومي")
        self.body.addWidget(self.auto_backup_checkbox)
        self.verify_button = button("التحقق من النسخة المحددة")
        self.restore_button = button("استعادة النسخة", danger=True)
        self.verify_button.clicked.connect(self._verify)
        self.restore_button.clicked.connect(self._restore)
        self.body.addLayout(button_row(self.verify_button, self.restore_button))
        self.table = DataTable(("اسم النسخة", "تاريخ الإنشاء", "الحجم", "الوصف", "السلامة"))
        self.body.addWidget(self.table, 1)
        self.count_label = QLabel()
        self.count_label.setObjectName("muted")
        self.body.addWidget(self.count_label)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.body.addWidget(self.status_label)
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        self.refresh_settings()
        self.auto_backup_checkbox.toggled.connect(self._save_auto_setting)
        permissions = {
            self.create_button: self.can("backup.create"),
            self.verify_button: self.can("backup.verify"),
            self.restore_button: self.can("backup.restore"),
            self.save_path_button: self.can("settings.update"),
            self.browse_button: self.can("settings.update"),
            self.auto_backup_checkbox: self.can("settings.update"),
        }
        for widget, allowed in permissions.items():
            widget.setVisible(allowed)
            widget.setEnabled(allowed)

    def _backup_dir(self):
        value = self.settings.get("backup_path", "").strip()
        return Path(value).expanduser() if value else Path(config.BACKUP_DIR)

    def _build_service(self):
        directory = self._backup_dir()
        directory.mkdir(parents=True, exist_ok=True)
        self.backup_service = BackupService(self.db, directory)
        self.backup_path_edit.setText(str(directory))

    def refresh_settings(self):
        self.settings = load_settings(self.db)
        try:
            self._build_service()
            self.load_backups()
        except Exception as error:
            self.show_error(f"تعذر تجهيز مجلد النسخ الاحتياطي. {friendly_error(error)}")
        enabled = setting_is_true(self.settings.get("auto_backup", "0"))
        self.auto_backup_checkbox.blockSignals(True)
        self.auto_backup_checkbox.setChecked(enabled)
        self.auto_backup_checkbox.blockSignals(False)

    def _browse(self):
        directory = QFileDialog.getExistingDirectory(self, "اختيار مجلد النسخ الاحتياطي", self.backup_path_edit.text())
        if directory:
            self.backup_path_edit.setText(directory)

    def _save_path(self):
        if not self.can("settings.update"):
            self.show_error("ليس لديك صلاحية لتغيير مسار النسخ الاحتياطي.")
            return
        value = self.backup_path_edit.text().strip()
        if not value:
            self.show_error("اختر مجلداً صالحاً لحفظ النسخ الاحتياطي.")
            return
        try:
            Path(value).mkdir(parents=True, exist_ok=True)
            save_settings(self.db, {"backup_path": value})
            audit_event(self.audit, self.user, "تغيير مسار النسخ الاحتياطي", value)
            self.settings["backup_path"] = value
            self._build_service()
            self.load_backups()
            self.show_success("تم حفظ مسار النسخ الاحتياطي.")
        except Exception as error:
            self.show_error(f"تعذر حفظ مسار النسخ. {friendly_error(error)}")

    def _save_auto_setting(self, enabled):
        if not self.can("settings.update"):
            self.auto_backup_checkbox.blockSignals(True)
            self.auto_backup_checkbox.setChecked(setting_is_true(self.settings.get("auto_backup", "0")))
            self.auto_backup_checkbox.blockSignals(False)
            self.show_error("ليس لديك صلاحية لتغيير إعداد النسخ التلقائي.")
            return
        try:
            save_settings(self.db, {"auto_backup": bool(enabled)})
            audit_event(self.audit, self.user, "تغيير النسخ التلقائي", str(enabled))
            self.settings["auto_backup"] = "1" if enabled else "0"
            if enabled:
                self.show_success("تم تفعيل النسخ التلقائي. سيتم الفحص كل دقيقة.")
            else:
                self.show_success("تم إيقاف النسخ التلقائي.")
        except Exception as error:
            self.show_error(f"تعذر حفظ إعداد النسخ التلقائي. {friendly_error(error)}")

    def _create_backup(self, label=""):
        if not self.can("backup.create"):
            self.show_error("ليس لديك صلاحية لإنشاء نسخة احتياطية.")
            return None
        try:
            with progress(self, "جارٍ إنشاء النسخة الاحتياطية، يرجى الانتظار..."):
                backup = self.backup_service.create_backup(self.user, label=label)
            self.load_backups()
            path = backup if isinstance(backup, (str, Path)) else get_value(backup, "path", "file_path", "file", default="")
            self.show_success(f"تم إنشاء النسخة الاحتياطية بنجاح: {path}")
            return backup
        except Exception as error:
            self.show_error(f"تعذر إنشاء النسخة الاحتياطية. {friendly_error(error)}")
            return None

    def load_backups(self):
        try:
            backups = as_rows(self.backup_service.list_backups(), "backups", "items")
            rows = []
            paths = []
            for backup in backups:
                path = str(get_value(backup, "path", "file_path", "file", default="—"))
                created = get_value(backup, "created_at", "date", "timestamp", default="")
                size = get_value(backup, "size", "size_bytes", default=0)
                label = get_value(backup, "label", "description", default="—")
                try:
                    size_text = f"{float(size) / 1024:.1f} KB"
                except (TypeError, ValueError):
                    size_text = "—"
                rows.append((Path(path).name, arabic_datetime(created), size_text, label, self._verified.get(path, "لم يتم التحقق")))
                paths.append(path)
            self.table.set_rows(rows, paths)
            self.count_label.setText(f"عدد النسخ المحفوظة: {len(rows)}")
            self._update_buttons()
            self.clear_error()
        except Exception as error:
            self.show_error(f"تعذر تحميل النسخ الاحتياطية. {friendly_error(error)}")
            self.table.set_rows([])

    def _selected_path(self):
        return self.table.selected_id()

    def _update_buttons(self):
        selected = self._selected_path() is not None
        self.verify_button.setEnabled(selected and self.can("backup.verify"))
        self.restore_button.setEnabled(selected and self.can("backup.restore"))

    def _verify(self):
        if not self.can("backup.verify"):
            self.show_error("ليس لديك صلاحية للتحقق من النسخ الاحتياطي.")
            return
        path = self._selected_path()
        if not path:
            self.show_error("حدد نسخة احتياطية من القائمة أولاً.")
            return
        try:
            with progress(self, "جارٍ التحقق من سلامة النسخة..."):
                valid = bool(self.backup_service.verify_backup(path))
            self._verified[path] = "سليمة" if valid else "غير سليمة"
            self.load_backups()
            if valid:
                self.show_success("النسخة الاحتياطية سليمة وجاهزة للاستعادة.")
            else:
                self.show_error("النسخة الاحتياطية غير سليمة. لا يمكن استعادتها.")
        except Exception as error:
            self._verified[path] = "فشل التحقق"
            self.show_error(f"تعذر التحقق من النسخة. {friendly_error(error)}")

    def _restore(self):
        path = self._selected_path()
        if not path or not self.can("backup.restore"):
            return
        if not confirm(self, "تأكيد استعادة النسخة", "سيتم إنشاء نسخة أمان من البيانات الحالية قبل الاستعادة. هل تريد المتابعة؟", danger=True):
            return
        try:
            with progress(self, "جارٍ التحقق من النسخة قبل الاستعادة..."):
                valid = bool(self.backup_service.verify_backup(path))
            if not valid:
                self.show_error("النسخة غير سليمة. تم إيقاف الاستعادة لحماية البيانات.")
                return
            with progress(self, "جارٍ حفظ نسخة أمان واستعادة النسخة الاحتياطية..."):
                self.backup_service.restore_backup(path, self.user)
            self.load_backups()
            self.show_success("تمت استعادة النسخة بنجاح بعد حفظ نسخة أمان.")
        except Exception as error:
            self.show_error(f"تعذرت استعادة النسخة. {friendly_error(error)}")
