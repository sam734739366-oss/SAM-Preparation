"""Persistent organization, rates, backup, sound, and appearance settings."""

from pathlib import Path
import math
from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QVBoxLayout,
)

try:
    from sam_core import config
except ImportError:
    import config
from sam_ui.styles import apply_appearance, normalize_western_digits
from sam_ui.widgets import (
    BasePage, audit_event, button, button_row, friendly_error, load_settings,
    save_settings, setting_is_true,
)


class SettingsPage(BasePage):
    page_title = "الإعدادات"
    page_subtitle = "إعدادات المنشأة والأسعار والنسخ والمظهر المحفوظة فعلياً في قاعدة البيانات"
    page_permission = "settings.manage"
    settings_saved = Signal()

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        self.settings = load_settings(db)
        panel = QFrame()
        panel.setObjectName("panel")
        panel_layout = QVBoxLayout(panel)
        form = QFormLayout()
        form.setSpacing(12)
        self.organization_edit = QLineEdit()
        self.organization_edit.setObjectName("organization-name")
        self.currency_edit = QLineEdit()
        self.currency_edit.setObjectName("currency")
        self.currency_edit.setMaximumWidth(150)
        rate_validator = QDoubleValidator(0.0, 1_000_000.0, 2, self)
        rate_validator.setLocale(QLocale.c())
        rate_validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.regular_rate_edit = QLineEdit()
        self.regular_rate_edit.setObjectName("default-regular-rate")
        self.regular_rate_edit.setValidator(rate_validator)
        self.overtime_rate_edit = QLineEdit()
        self.overtime_rate_edit.setObjectName("default-overtime-rate")
        self.overtime_rate_edit.setValidator(rate_validator)
        self.backup_path_edit = QLineEdit()
        self.backup_path_edit.setObjectName("backup-path")
        self.browse_button = button("اختيار مجلد")
        self.browse_button.clicked.connect(self._browse)
        backup_row = QHBoxLayout()
        backup_row.addWidget(self.backup_path_edit, 1)
        backup_row.addWidget(self.browse_button)
        self.appearance_combo = QComboBox()
        self.appearance_combo.addItem("كحلي وذهبي فاخر", "navy_gold")
        self.appearance_combo.addItem("كحلي معدني هادئ", "navy_metal")
        self.print_paper_combo = QComboBox()
        self.print_paper_combo.setObjectName("print-paper")
        for label, value in (("ورق A4", "A4"), ("ورق A5", "A5"), ("ورق Letter", "Letter")):
            self.print_paper_combo.addItem(label, value)
        self.print_orientation_combo = QComboBox()
        self.print_orientation_combo.setObjectName("print-orientation")
        self.print_orientation_combo.addItem("أفقي (Landscape)", "Landscape")
        self.print_orientation_combo.addItem("رأسي (Portrait)", "Portrait")
        self.print_margin_edit = QLineEdit("5")
        self.print_margin_edit.setObjectName("print-margin-mm")
        margin_validator = QDoubleValidator(0.01, 50.0, 6, self)
        margin_validator.setLocale(QLocale.c())
        margin_validator.setNotation(QDoubleValidator.Notation.StandardNotation)
        self.print_margin_edit.setValidator(margin_validator)
        self.sound_checkbox = QCheckBox("تشغيل المؤثر الصوتي للافتتاحية عند توفره")
        self.reduced_motion_checkbox = QCheckBox("تقليل الحركة في الافتتاحية والانتقالات")
        self.auto_backup_checkbox = QCheckBox("إنشاء نسخة احتياطية تلقائية يومياً")
        form.addRow("اسم المنشأة", self.organization_edit)
        form.addRow("العملة", self.currency_edit)
        form.addRow("سعر الساعة العادية الافتراضي", self.regular_rate_edit)
        form.addRow("سعر الساعة الإضافي الافتراضي", self.overtime_rate_edit)
        form.addRow("مسار النسخ الاحتياطي", backup_row)
        form.addRow("المظهر", self.appearance_combo)
        form.addRow("حجم الورق", self.print_paper_combo)
        form.addRow("اتجاه الطباعة", self.print_orientation_combo)
        form.addRow("هامش الطباعة (مم)", self.print_margin_edit)
        form.addRow("الصوت", self.sound_checkbox)
        form.addRow("الحركة", self.reduced_motion_checkbox)
        form.addRow("النسخ التلقائي", self.auto_backup_checkbox)
        panel_layout.addLayout(form)
        note = QLabel(
            "تُحفظ هذه القيم وإعدادات الطباعة في جدول settings محلياً. أسعار الموظفين والسجلات السابقة "
            "لا تتغير عند تعديل الأسعار الافتراضية."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        panel_layout.addWidget(note)
        self.body.addWidget(panel)
        self.save_button = button("حفظ الإعدادات", primary=True)
        self.save_button.setObjectName("save-button")
        self.reload_button = button("استعادة القيم المحفوظة")
        self.save_button.clicked.connect(self._save)
        self.reload_button.clicked.connect(self._load)
        self.body.addLayout(button_row(self.save_button, self.reload_button))
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.body.addWidget(self.status_label)
        self.save_button.setVisible(self.can("settings.update"))
        self.save_button.setEnabled(self.can("settings.update"))
        self._load()

    @staticmethod
    def _parse_print_margin(value):
        try:
            margin = float(str(value).strip())
        except (TypeError, ValueError) as error:
            raise ValueError("أدخل هامش الطباعة بالمليمتر كرقم موجب لا يتجاوز 50.") from error
        if not math.isfinite(margin) or margin <= 0 or margin > 50:
            raise ValueError("أدخل هامش الطباعة بالمليمتر كرقم موجب لا يتجاوز 50.")
        return margin

    def _load(self):
        self.settings = load_settings(self.db)
        self.organization_edit.setText(self.settings.get("organization_name", ""))
        self.currency_edit.setText(self.settings.get("currency", "ج.م"))
        self.regular_rate_edit.setText(self.settings.get("default_regular_rate", "0"))
        self.overtime_rate_edit.setText(self.settings.get("default_overtime_rate", "0"))
        self.backup_path_edit.setText(self.settings.get("backup_path") or str(config.BACKUP_DIR))
        appearance = self.settings.get("appearance", "navy_gold")
        index = self.appearance_combo.findData(appearance)
        self.appearance_combo.setCurrentIndex(max(0, index))
        paper_index = self.print_paper_combo.findData(self.settings.get("print_paper", "A4"))
        self.print_paper_combo.setCurrentIndex(max(0, paper_index))
        orientation_index = self.print_orientation_combo.findData(
            self.settings.get("print_orientation", "Landscape")
        )
        self.print_orientation_combo.setCurrentIndex(max(0, orientation_index))
        try:
            margin = self._parse_print_margin(self.settings.get("print_margin_mm", "5"))
        except ValueError:
            margin = 5.0
        self.print_margin_edit.setText(f"{margin:g}")
        self.sound_checkbox.setChecked(setting_is_true(self.settings.get("sound_enabled", "1")))
        self.reduced_motion_checkbox.setChecked(setting_is_true(self.settings.get("reduced_motion", "0")))
        self.auto_backup_checkbox.setChecked(setting_is_true(self.settings.get("auto_backup", "0")))

    def _browse(self):
        directory = QFileDialog.getExistingDirectory(self, "اختيار مجلد النسخ الاحتياطي", self.backup_path_edit.text())
        if directory:
            self.backup_path_edit.setText(directory)

    def _save(self):
        if not self.can("settings.update"):
            self.show_error("ليس لديك صلاحية لتعديل الإعدادات.")
            return
        organization = self.organization_edit.text().strip()
        currency = self.currency_edit.text().strip()
        if not organization or not currency:
            self.show_error("أدخل اسم المنشأة والعملة.")
            return
        try:
            regular = float(self.regular_rate_edit.text().replace(",", "") or 0)
            overtime = float(self.overtime_rate_edit.text().replace(",", "") or 0)
        except ValueError:
            self.show_error("أدخل أسعار ساعات صحيحة وغير سالبة.")
            return
        if regular < 0 or overtime < 0:
            self.show_error("أسعار الساعات لا يمكن أن تكون سالبة.")
            return
        try:
            print_margin = self._parse_print_margin(self.print_margin_edit.text())
        except ValueError as error:
            self.show_error(str(error))
            return
        backup_path = self.backup_path_edit.text().strip() or str(config.BACKUP_DIR)
        try:
            Path(backup_path).mkdir(parents=True, exist_ok=True)
            values = {
                "organization_name": organization,
                "currency": currency,
                "default_regular_rate": f"{regular:g}",
                "default_overtime_rate": f"{overtime:g}",
                "backup_path": backup_path,
                "appearance": self.appearance_combo.currentData(),
                "print_paper": self.print_paper_combo.currentData(),
                "print_orientation": self.print_orientation_combo.currentData(),
                "print_margin_mm": f"{print_margin:g}",
                "sound_enabled": self.sound_checkbox.isChecked(),
                "reduced_motion": self.reduced_motion_checkbox.isChecked(),
                "auto_backup": self.auto_backup_checkbox.isChecked(),
            }
            save_settings(self.db, values)
            audit_event(self.audit, self.user, "تعديل إعدادات النظام", organization)
            apply_appearance(
                QApplication.instance(), self.reduced_motion_checkbox.isChecked(),
                self.appearance_combo.currentData(),
            )
            self.settings.update(values)
            self.status_label.setText("تم حفظ الإعدادات وتطبيقها بنجاح.")
            self.status_label.setObjectName("success-label")
            self.settings_saved.emit()
            self.clear_error()
        except Exception as error:
            self.show_error(f"تعذر حفظ الإعدادات. {friendly_error(error)}")
