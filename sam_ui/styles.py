"""Shared premium navy-and-gold theme and Arabic font loading."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QStyleFactory

try:
    from sam_core import config
except ImportError:  # Allows isolated UI tests before the core package is installed.
    try:
        import config
    except ImportError:
        config = None


NAVY = "#081426"
NAVY_2 = "#0E2038"
PANEL = "#122843"
PANEL_2 = "#183252"
GOLD = "#D7B56D"
GOLD_LIGHT = "#F2D99F"
GOLD_DARK = "#92713A"
TEXT = "#F4F1E8"
MUTED = "#AAB8C9"
DANGER = "#F08C8C"
SUCCESS = "#8FD1AD"
ARABIC_FONT_FAMILIES = ("Cairo", "Tahoma")


def resource_file(relative):
    if config is not None and hasattr(config, "resource_path"):
        return Path(config.resource_path(relative))
    return Path(__file__).resolve().parents[1] / "resources" / relative


def install_arabic_fonts():
    """Load bundled Cairo files when present; never modify the resources tree."""
    font_dir = resource_file("fonts")
    if not font_dir.is_dir():
        return
    for pattern in ("Cairo*.ttf", "Tahoma*.ttf", "*.ttf"):
        for font_path in sorted(font_dir.glob(pattern)):
            try:
                from PySide6.QtGui import QFontDatabase
                QFontDatabase.addApplicationFont(str(font_path))
            except (OSError, RuntimeError):
                continue


def arabic_font_family():
    from PySide6.QtGui import QFontDatabase
    available = set(QFontDatabase.families())
    for family in ARABIC_FONT_FAMILIES:
        if family in available:
            return family
    # Tahoma is normally installed on Windows. This final fallback still has
    # full Arabic coverage and keeps the application usable on a clean host.
    return "Segoe UI"


def stylesheet(reduced_motion=False):
    return f"""
    QWidget {{
        background-color: {NAVY};
        color: {TEXT};
        font-family: '{arabic_font_family()}', Tahoma, sans-serif;
        font-size: 14px;
    }}
    QMainWindow, QDialog {{ background-color: {NAVY}; }}
    QLabel {{ background: transparent; }}
    QLabel#app-title, QLabel#page-title {{
        color: {GOLD_LIGHT}; font-size: 25px; font-weight: 700;
    }}
    QLabel#page-subtitle, QLabel#muted {{ color: {MUTED}; font-size: 13px; }}
    QLabel#error-label {{
        color: {DANGER}; background-color: #351F2B; border: 1px solid #71404A;
        border-radius: 8px; padding: 9px 12px;
    }}
    QLabel#success-label {{ color: {SUCCESS}; }}
    QFrame#page-header, QFrame#metric-card, QFrame#panel, QFrame#login-card {{
        background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 {PANEL}, stop:1 {NAVY_2});
        border: 1px solid #284360; border-radius: 14px;
    }}
    QFrame#page-header {{ padding: 16px 20px; border-color: #5D5137; }}
    QFrame#metric-card {{ padding: 15px; border-top: 2px solid {GOLD}; }}
    QLabel#metric-title {{ color: {MUTED}; font-size: 13px; }}
    QLabel#metric-value {{ color: {GOLD_LIGHT}; font-size: 27px; font-weight: 700; }}
    QLabel#metric-subtitle {{ color: {MUTED}; font-size: 12px; }}
    QFrame#sidebar {{
        background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 #060F1E, stop:1 {NAVY_2});
        border-left: 1px solid #4D422E;
    }}
    QLabel#brand {{ color: {GOLD_LIGHT}; font-size: 27px; font-weight: 800; }}
    QLabel#brand-subtitle {{ color: {MUTED}; font-size: 11px; }}
    QToolButton#nav-button {{
        color: {TEXT}; background: transparent; border: 1px solid transparent;
        border-radius: 9px; padding: 11px 14px; text-align: right;
    }}
    QToolButton#nav-button:hover {{
        background-color: #1B3552; border-color: #5C5139; color: {GOLD_LIGHT};
    }}
    QToolButton#nav-button:checked {{
        background-color: #2A2B32; border-color: {GOLD_DARK}; color: {GOLD_LIGHT};
    }}
    QPushButton {{
        background-color: {PANEL_2}; color: {TEXT}; border: 1px solid #38516C;
        border-radius: 8px; padding: 9px 16px; min-height: 20px;
    }}
    QPushButton:hover {{ background-color: #24415F; border-color: {GOLD_DARK}; }}
    QPushButton:pressed {{ background-color: #0B192B; border-color: {GOLD_LIGHT}; }}
    QPushButton#primary-button, QPushButton#save-button {{
        background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 {GOLD_DARK}, stop:0.5 {GOLD}, stop:1 {GOLD_DARK});
        color: #101722; border: 1px solid {GOLD_LIGHT}; font-weight: 700;
    }}
    QPushButton#primary-button:hover, QPushButton#save-button:hover {{ background-color: {GOLD_LIGHT}; }}
    QPushButton#danger-button {{ color: #FFD5D5; border-color: #77414B; background-color: #3B2430; }}
    QPushButton:disabled {{ color: #718094; border-color: #283A4E; background-color: #101E30; }}
    QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
        background-color: #0B1A2D; color: {TEXT}; border: 1px solid #36516D;
        border-radius: 8px; padding: 8px 10px; selection-background-color: {GOLD_DARK};
    }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTextEdit:focus {{
        border-color: {GOLD}; background-color: #102139;
    }}
    QLineEdit:disabled, QComboBox:disabled {{ color: #8190A2; background-color: #101C2C; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox QAbstractItemView {{
        background-color: {PANEL}; color: {TEXT}; selection-background-color: {GOLD_DARK};
        border: 1px solid #4C5F74;
    }}
    QTableView {{
        background-color: #0C1B2E; alternate-background-color: #11253B;
        color: {TEXT}; gridline-color: #263D55; border: 1px solid #304A62;
        border-radius: 9px; selection-background-color: #4A402D; selection-color: {GOLD_LIGHT};
    }}
    QTableView::item {{ padding: 7px 8px; border: none; }}
    QHeaderView::section {{
        background-color: {PANEL_2}; color: {GOLD_LIGHT}; font-weight: 700;
        border: 1px solid #334D66; padding: 9px 7px;
    }}
    QTableView::item:selected {{ background-color: #3B382F; color: {GOLD_LIGHT}; }}
    QScrollBar:vertical {{ background: {NAVY}; width: 11px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: #496078; min-height: 28px; border-radius: 5px; }}
    QScrollBar::handle:vertical:hover {{ background: {GOLD_DARK}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QToolTip {{ background-color: {PANEL_2}; color: {TEXT}; border: 1px solid {GOLD_DARK}; }}
    QProgressDialog {{
        background-color: {PANEL}; color: {TEXT}; border: 1px solid {GOLD_DARK};
        min-width: 380px;
    }}
    QProgressBar {{ background-color: #0B1A2D; border: 1px solid #38516C; border-radius: 6px; text-align: center; }}
    QProgressBar::chunk {{ background-color: {GOLD}; border-radius: 5px; }}
    QMessageBox {{ background-color: {PANEL}; color: {TEXT}; }}
    QMessageBox QLabel {{ color: {TEXT}; }}
    QCheckBox {{ spacing: 8px; padding: 4px; }}
    QCheckBox::indicator {{ width: 19px; height: 19px; border: 1px solid #5B6D80; border-radius: 4px; background: #0B1A2D; }}
    QCheckBox::indicator:checked {{ background: {GOLD}; border-color: {GOLD_LIGHT}; }}
    QGroupBox {{ border: 1px solid #36516D; border-radius: 10px; margin-top: 13px; padding: 15px; }}
    QGroupBox::title {{ color: {GOLD_LIGHT}; subcontrol-origin: margin; right: 12px; padding: 0 5px; }}
    """


def apply_appearance(app, reduced_motion=False, appearance="navy_gold"):
    """Apply RTL, an Arabic-capable font, palette, and the shared stylesheet."""
    install_arabic_fonts()
    if app is None:
        return
    app.setStyle(QStyleFactory.create("Fusion"))
    app.setLayoutDirection(Qt.RightToLeft)
    app.setProperty("sam_appearance", appearance)
    app.setProperty("sam_reduced_motion", bool(reduced_motion))
    font = QFont(arabic_font_family(), 10)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(NAVY))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0B1A2D"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL_2))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(PANEL_2))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(GOLD_DARK))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(GOLD_LIGHT))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(PANEL_2))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet(reduced_motion))


def normalize_western_digits(text):
    """Convert any Arabic/Persian digits in external values before rendering."""
    translation = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
    return str(text).translate(translation)
