"""Version, local-data policy, and concise Arabic usage notes."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

try:
    from sam_core import config
except ImportError:
    import config
from sam_ui.widgets import BasePage, page_header


class AboutPage(BasePage):
    page_title = "حول البرنامج"
    page_subtitle = "SAM Preparation - نظام إدارة الحضور والانصراف والتحضير والأجور"

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        panel = QFrame()
        panel.setObjectName("panel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(26, 24, 26, 24)
        name = QLabel(str(config.APP_NAME))
        name.setObjectName("app-title")
        self.version_label = QLabel(f"الإصدار {config.APP_VERSION}")
        self.version_label.setObjectName("page-title")
        layout.addWidget(name)
        layout.addWidget(self.version_label)
        layout.addSpacing(12)
        notes = QLabel(
            "<h3>استخدام البرنامج</h3>"
            "<p>1. أنشئ حساب المدير الأول عند التشغيل الأول، ثم سجّل الدخول ببياناتك.</p>"
            "<p>2. أضف الموظفين وأسعار الساعات قبل تسجيل التحضير.</p>"
            "<p>3. استخدم نظام 12 ساعة مع صباحاً أو مساءً؛ يُدعم العبور عبر منتصف الليل تلقائياً.</p>"
            "<p>4. راجع سجل العمليات والتقارير، واحفظ نسخة احتياطية قبل التغييرات المهمة.</p>"
            "<h3>قواعد ثابتة</h3>"
            "<p>يوم العمل العادي 8 ساعات. الجمعة تُحتسب 8 ساعات عادية تلقائياً، "
            "وكل ساعات التحضير الفعلية في الجمعة تُضاف كساعات إضافية.</p>"
            "<p>جميع الأرقام في الواجهة غربية: 1234567890. أسماء الأيام والتواريخ بالعربية.</p>"
            "<h3>البيانات والخصوصية</h3>"
            "<p>تعمل البيانات محلياً على جهازك. لا توجد كلمة مرور افتراضية، "
            "وتُحفظ كلمات المرور كتجزئات آمنة لدى خدمات الحسابات.</p>"
        )
        notes.setWordWrap(True)
        notes.setTextFormat(Qt.TextFormat.RichText)
        notes.setOpenExternalLinks(False)
        layout.addWidget(notes)
        layout.addStretch()
        self.body.addWidget(panel, 1)
