"""Read-only visualization of the core role/permission matrix."""

from PySide6.QtWidgets import QLabel

from sam_core.permissions import ROLE_PERMISSIONS, has_permission
from sam_ui.widgets import BasePage, DataTable


PERMISSION_LABELS = {
    "employees": "وحدة الموظفين", "employees.view": "عرض الموظفين",
    "employees.create": "إضافة موظف", "employees.update": "تعديل موظف",
    "employees.set_active": "تفعيل وتعطيل الموظف", "employees.delete": "حذف موظف",
    "attendance": "وحدة التحضير", "attendance.view": "عرض التحضير",
    "attendance.create": "تسجيل التحضير", "attendance.update": "تعديل التحضير",
    "attendance.delete": "حذف التحضير", "reports": "وحدة التقارير",
    "reports.view": "عرض التقارير", "reports.financial": "عرض التقارير المالية",
    "users.manage": "إدارة المستخدمين", "audit": "وحدة التدقيق", "audit.view": "عرض سجل التدقيق",
    "backup": "وحدة النسخ الاحتياطي", "backup.create": "إنشاء نسخة احتياطية",
    "backup.restore": "استعادة نسخة", "backup.verify": "التحقق من النسخة",
    "backup.list": "عرض النسخ المحفوظة", "settings": "وحدة الإعدادات",
    "settings.view": "عرض الإعدادات", "settings.update": "تعديل الإعدادات",
}
ROLE_ORDER = ("admin", "manager", "user", "viewer")


class PermissionsPage(BasePage):
    page_title = "مصفوفة الصلاحيات"
    page_subtitle = "عرض الصلاحيات الفعلية لكل دور كما يفرضها نظام الأمان"
    page_permission = "users.manage"

    def __init__(self, db, user, parent=None):
        super().__init__(db, user, parent)
        roles = list(ROLE_PERMISSIONS)
        roles.sort(key=lambda role: ROLE_ORDER.index(role) if role in ROLE_ORDER else len(ROLE_ORDER))
        permission_names = set()
        for entry in ROLE_PERMISSIONS.values():
            if isinstance(entry, dict):
                permission_names.update(str(key) for key in entry)
            elif entry:
                permission_names.update(str(item) for item in entry if item != "*")
        permission_names.update(PERMISSION_LABELS)
        ordered_permissions = [name for name in PERMISSION_LABELS if name in permission_names]
        ordered_permissions.extend(sorted(permission_names - set(ordered_permissions)))
        self.table = DataTable(("الصلاحية", *roles))
        rows = []
        for permission in ordered_permissions:
            row = [PERMISSION_LABELS.get(permission, permission)]
            for role in roles:
                try:
                    allowed = has_permission(role, permission)
                except Exception:
                    allowed = False
                row.append("متاح" if allowed else "غير متاح")
            rows.append(tuple(row))
        self.table.set_rows(rows)
        self.body.addWidget(self.table, 1)
        note = QLabel(
            "هذه المصفوفة للعرض فقط. تُخفى أدوات الإدارة حسب الدور، "
            "وتتحقق خدمات sam_core من الصلاحية مرة أخرى قبل تنفيذ أي عملية."
        )
        note.setObjectName("page-subtitle")
        note.setWordWrap(True)
        self.body.addWidget(note)
        if not roles:
            self.show_error("تعذر تحميل مصفوفة الصلاحيات من النظام.")
