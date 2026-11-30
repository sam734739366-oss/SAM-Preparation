"""Arabic RTL attendance reports with asynchronous generation and exports."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QMarginsF, QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QFont, QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrintPreviewDialog, QPrinter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from sam_core.config import EXPORT_DIR
from sam_core.exporters import build_print_html, export_excel as write_excel, export_pdf as write_pdf, format_money
from sam_core.reports import ReportData, ReportService, ReportTotals, western_digits


REPORT_TYPES = (
    "فردي",
    "جميع الموظفين",
    "يومي",
    "أسبوعي",
    "شهري",
    "سنوي",
    "فترة مخصصة",
    "عادية",
    "إضافية",
    "مالي",
    "حسب القسم",
)
TABLE_HEADERS = (
    "التاريخ",
    "اليوم",
    "الرقم الوظيفي",
    "اسم الموظف",
    "القسم",
    "البداية",
    "النهاية",
    "المدة (دقيقة)",
    "العادي (دقيقة)",
    "الإضافي (دقيقة)",
    "قيمة العادي",
    "قيمة الإضافي",
    "الإجمالي",
    "جمعة",
    "الحالة",
    "ملاحظات",
)
PAGE_STYLE = """
QWidget { background-color: #081426; color: #F4F1E8; font-family: Cairo, Tahoma, Arial, sans-serif; font-size: 13px; }
QLabel#page-title { color: #F2D99F; font-size: 24px; font-weight: 700; }
QLabel#page-subtitle, QLabel#muted { color: #AAB8C9; }
QGroupBox { background-color: #122843; border: 1px solid #38516C; border-radius: 10px; margin-top: 12px; padding: 12px; }
QGroupBox::title { color: #F2D99F; subcontrol-origin: margin; right: 14px; padding: 0 5px; }
QLineEdit, QComboBox, QDateEdit { background-color: #0B1A2D; color: #F4F1E8; border: 1px solid #36516D; border-radius: 7px; padding: 7px; min-height: 21px; }
QLineEdit:focus, QComboBox:focus, QDateEdit:focus { border-color: #D7B56D; }
QComboBox QAbstractItemView { background-color: #122843; color: #F4F1E8; selection-background-color: #92713A; }
QTableWidget { background-color: #0C1B2E; alternate-background-color: #11253B; color: #F4F1E8; gridline-color: #263D55; border: 1px solid #304A62; border-radius: 8px; }
QTableWidget::item { padding: 5px; }
QHeaderView::section { background-color: #183252; color: #F2D99F; font-weight: 700; border: 1px solid #334D66; padding: 7px 4px; }
QTableWidget::item:selected { background-color: #4A402D; color: #F2D99F; }
QPushButton { background-color: #183252; color: #F4F1E8; border: 1px solid #38516C; border-radius: 7px; padding: 8px 15px; min-height: 22px; }
QPushButton:hover { background-color: #24415F; border-color: #92713A; }
QPushButton#primary-button, QPushButton#refresh_button { background-color: #92713A; color: #101722; border-color: #F2D99F; font-weight: 700; }
QPushButton:disabled { color: #718094; border-color: #283A4E; background-color: #101E30; }
QFrame#total-card { background-color: #122843; border: 1px solid #38516C; border-top: 2px solid #D7B56D; border-radius: 9px; }
QLabel#total-title { color: #AAB8C9; font-size: 11px; }
QLabel#total-value { color: #F2D99F; font-size: 17px; font-weight: 700; }
QLabel#status-label { color: #AAB8C9; padding: 5px; }
QLabel#denial_label { color: #F08C8C; background-color: #351F2B; border: 1px solid #71404A; border-radius: 8px; padding: 12px; font-weight: 700; }
"""


class _AsyncJob(QObject):
    succeeded = Signal(object)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, callback: Callable[[], Any], ui_thread: QThread, parent: QObject | None = None):
        super().__init__(parent)
        self.callback = callback
        self.ui_thread = ui_thread

    @Slot()
    def run(self) -> None:
        try:
            self.succeeded.emit(self.callback())
        except Exception as exc:  # Reported in Arabic on the UI thread.
            self.failed.emit(self._friendly_error(exc))
        finally:
            # QObject::moveToThread must be called by its current (worker) thread.
            self.moveToThread(self.ui_thread)
            self.finished.emit()

    @staticmethod
    def _friendly_error(error: Exception) -> str:
        text = western_digits(str(error)).strip()
        if any("\u0600" <= char <= "\u06ff" for char in text):
            return text
        lowered = text.lower()
        if "locked" in lowered or "busy" in lowered:
            return "قاعدة البيانات مشغولة حالياً. انتظر لحظة ثم أعد المحاولة."
        if "font" in lowered or "resources/fonts" in lowered:
            return "تعذر تصدير PDF: خط عربي غير متوفر ضمن موارد التطبيق."
        if " permission" in lowered or "denied" in lowered:
            return "ليس لديك صلاحية لإتمام هذه العملية."
        return "تعذر إتمام العملية. تحقق من البيانات وحاول مرة أخرى."


class ReportsPage(QWidget):
    """Employee/date report page; expensive work runs off the UI thread."""

    REPORT_TYPES = REPORT_TYPES
    TABLE_HEADERS = TABLE_HEADERS
    TABLE_WIDTHS = (92, 80, 105, 150, 115, 75, 75, 95, 95, 95, 120, 120, 120, 55, 110, 210)
    default_report_type = "فترة مخصصة"
    page_title = "التقارير"
    page_subtitle = "تقارير الحضور والانصراف والساعات والأجور مع تمييز أيام الجمعة"

    def __init__(self, db, user, parent=None):
        super().__init__(parent)
        self.db = db
        self.user = user
        self.service = ReportService(db)
        self.report: ReportData | None = None
        self.access_denied = False
        self._job_thread: QThread | None = None
        self._job_worker: _AsyncJob | None = None
        self._success_callback: Callable[[Any], None] | None = None
        self._job_purpose = ""
        self._pending_request: tuple[int, tuple[Any, ...]] | None = None
        self._request_serial = 0
        self._cursor_overridden = False
        self._preview_dialog: QPrintPreviewDialog | None = None
        self._print_document: QTextDocument | None = None
        self._close_requested = False
        self.setObjectName("reports-page")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setFont(QFont("Cairo", 10))
        self.setStyleSheet(PAGE_STYLE)
        self.setMinimumSize(1050, 680)
        self._build_ui()
        self._build_additional_content()

        if not self._can_view():
            self.access_denied = True
            self.denial_label.show()
            self.status_label.setText("ليس لديك صلاحية عرض التقارير. تواصل مع مدير النظام.")
            self._set_actions_enabled(False)
            for control in (
                self.start_date,
                self.end_date,
                self.report_type,
                self.employee_combo,
                self.department_combo,
                self.search_edit,
            ):
                control.setEnabled(False)
            return
        self._load_filter_options()
        self.refresh_report()

    def _can_view(self) -> bool:
        if isinstance(self.user, Mapping):
            role = self.user.get("role")
            active = self.user.get("is_active", True)
        else:
            role = getattr(self.user, "role", None)
            active = getattr(self.user, "is_active", True)
        if not active:
            return False
        try:
            from sam_core import permissions

            return bool(permissions.has_permission(role, "reports.view"))
        except (ImportError, AttributeError, TypeError):
            return False

    def _require_permission(self) -> None:
        if self.access_denied or not self._can_view():
            raise PermissionError("ليس لديك صلاحية عرض التقارير")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)
        header = QFrame()
        header.setObjectName("page-header")
        header_layout = QVBoxLayout(header)
        title = QLabel(self.page_title)
        title.setObjectName("page-title")
        subtitle = QLabel(self.page_subtitle)
        subtitle.setObjectName("page-subtitle")
        subtitle.setWordWrap(True)
        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        root.addWidget(header)

        self.denial_label = QLabel("ليس لديك صلاحية لعرض التقارير أو تصديرها. تواصل مع مدير النظام.")
        self.denial_label.setObjectName("denial_label")
        self.denial_label.setWordWrap(True)
        self.denial_label.hide()
        root.addWidget(self.denial_label)

        filters = QGroupBox("خيارات التقرير")
        grid = QGridLayout(filters)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.report_type = QComboBox()
        self.report_type.setObjectName("report_type")
        self.report_type.addItems(self.REPORT_TYPES)
        self.report_type.setCurrentText(self.default_report_type)
        self.employee_combo = QComboBox()
        self.employee_combo.setObjectName("employee_combo")
        self.employee_combo.addItem("كل الموظفين", None)
        self.department_combo = QComboBox()
        self.department_combo.setObjectName("department_combo")
        self.department_combo.addItem("كل الأقسام", None)
        self.start_date = QDateEdit()
        self.start_date.setObjectName("start_date")
        self.end_date = QDateEdit()
        self.end_date.setObjectName("end_date")
        today = date.today()
        self.start_date.setDate(today.replace(day=1))
        self.end_date.setDate(today)
        for control in (self.start_date, self.end_date):
            control.setCalendarPopup(True)
            control.setDisplayFormat("yyyy-MM-dd")
            control.setMinimumWidth(125)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("search_edit")
        self.search_edit.setPlaceholderText("بحث بالاسم أو الرقم أو التاريخ أو الحالة")
        self.search_edit.setClearButtonEnabled(True)

        fields = (
            ("نوع التقرير", self.report_type, 0, 0),
            ("الموظف", self.employee_combo, 0, 2),
            ("القسم", self.department_combo, 0, 4),
            ("تاريخ البداية", self.start_date, 1, 0),
            ("تاريخ النهاية", self.end_date, 1, 2),
            ("بحث في النتائج", self.search_edit, 1, 4),
        )
        for label_text, widget, row, column in fields:
            label = QLabel(label_text)
            label.setObjectName("muted")
            grid.addWidget(label, row, column)
            grid.addWidget(widget, row, column + 1)
        for column in (1, 3, 5):
            grid.setColumnStretch(column, 1)
        root.addWidget(filters)

        self.cards_layout = QHBoxLayout()
        self.cards_layout.setSpacing(8)
        self.total_values: dict[str, QLabel] = {}
        card_specs = (
            ("duration", "إجمالي المدة"),
            ("regular", "الدقائق العادية"),
            ("overtime", "الدقائق الإضافية"),
            ("regular_amount", "قيمة العادي"),
            ("overtime_amount", "قيمة الإضافي"),
            ("total_amount", "الإجمالي المستحق"),
        )
        for key, label_text in card_specs:
            card = QFrame()
            card.setObjectName(f"total-{key}-card")
            layout = QVBoxLayout(card)
            layout.setContentsMargins(10, 8, 10, 8)
            label = QLabel(label_text)
            label.setObjectName("total-title")
            value = QLabel("0")
            value.setObjectName("total-value")
            value.setObjectName(f"total-{key}-value")
            layout.addWidget(label)
            layout.addWidget(value)
            self.cards_layout.addWidget(card, 1)
            self.total_values[key] = value
        root.addLayout(self.cards_layout)

        table_label = QLabel("تفاصيل التقرير")
        table_label.setObjectName("muted")
        root.addWidget(table_label)
        self.report_table = QTableWidget()
        self.report_table.setObjectName("report_table")
        self.report_table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.report_table.setColumnCount(len(self.TABLE_HEADERS))
        self.report_table.setHorizontalHeaderLabels(self.TABLE_HEADERS)
        self.report_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.report_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.report_table.setAlternatingRowColors(True)
        self.report_table.verticalHeader().setVisible(False)
        self.report_table.horizontalHeader().setStretchLastSection(True)
        self.report_table.horizontalHeader().setMinimumSectionSize(70)
        self.report_table.setSortingEnabled(False)
        for index, width in enumerate(self.TABLE_WIDTHS):
            self.report_table.setColumnWidth(index, width)
        root.addWidget(self.report_table, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.refresh_button = QPushButton("عرض التقرير")
        self.refresh_button.setObjectName("refresh_button")
        self.excel_button = QPushButton("تصدير Excel")
        self.excel_button.setObjectName("excel_button")
        self.pdf_button = QPushButton("تصدير PDF")
        self.pdf_button.setObjectName("pdf_button")
        self.preview_button = QPushButton("معاينة الطباعة")
        self.preview_button.setObjectName("preview_button")
        self.print_button = QPushButton("طباعة")
        self.print_button.setObjectName("print_button")
        for button in (
            self.refresh_button,
            self.excel_button,
            self.pdf_button,
            self.preview_button,
            self.print_button,
        ):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button)
        buttons.addStretch()
        root.addLayout(buttons)
        self.status_label = QLabel("جارٍ إعداد التقرير...")
        self.status_label.setObjectName("status-label")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.report_type.currentIndexChanged.connect(self._type_changed)
        self.employee_combo.currentIndexChanged.connect(self._filter_changed)
        self.department_combo.currentIndexChanged.connect(self._filter_changed)
        self.search_edit.textChanged.connect(self._apply_search)
        self.refresh_button.clicked.connect(self.refresh_report)
        self.excel_button.clicked.connect(self.export_excel)
        self.pdf_button.clicked.connect(self.export_pdf)
        self.preview_button.clicked.connect(self.preview_report)
        self.print_button.clicked.connect(self.print_report)
        self._render_empty_table()

    def _build_additional_content(self) -> None:
        """Hook for the financial page's department summary."""

    def _load_filter_options(self) -> None:
        try:
            with self.db.connection() as conn:
                employees = conn.execute(
                    "SELECT id, employee_no, full_name FROM employees ORDER BY employee_no, full_name"
                ).fetchall()
                departments = conn.execute(
                    "SELECT DISTINCT department FROM employees WHERE department IS NOT NULL AND department <> '' ORDER BY department"
                ).fetchall()
                attendance_bounds = conn.execute(
                    "SELECT MIN(work_date) AS first_date, MAX(work_date) AS last_date FROM attendance"
                ).fetchone()
                hire_bounds = conn.execute(
                    "SELECT MIN(hire_date) AS first_date FROM employees WHERE hire_date IS NOT NULL AND hire_date <> ''"
                ).fetchone()
            self.employee_combo.blockSignals(True)
            self.department_combo.blockSignals(True)
            try:
                for row in employees:
                    self.employee_combo.addItem(
                        western_digits(f"{row['employee_no']} - {row['full_name']}"), int(row["id"])
                    )
                for row in departments:
                    self.department_combo.addItem(western_digits(row["department"]), western_digits(row["department"]))
            finally:
                self.employee_combo.blockSignals(False)
                self.department_combo.blockSignals(False)
            self._set_default_period(attendance_bounds, hire_bounds)
        except Exception as exc:
            self._show_error(_AsyncJob._friendly_error(exc))

    def _set_default_period(self, attendance_bounds, hire_bounds) -> None:
        """Open on all available history instead of an empty current month."""

        starts: list[date] = []
        ends: list[date] = [date.today()]
        for record, field, target in (
            (attendance_bounds, "first_date", starts),
            (attendance_bounds, "last_date", ends),
            (hire_bounds, "first_date", starts),
        ):
            value = record[field] if record is not None else None
            if value:
                try:
                    target.append(date.fromisoformat(western_digits(value)[:10]))
                except ValueError:
                    pass
        self.start_date.setDate(min(starts) if starts else date.today())
        self.end_date.setDate(max(ends))

    def _selected_kind(self) -> str:
        return {
            "عادية": "regular",
            "إضافية": "overtime",
            "مالي": "financial",
        }.get(self.report_type.currentText(), "all")

    def _request(self) -> tuple[Any, ...]:
        return (
            self.start_date.date().toPython(),
            self.end_date.date().toPython(),
            self.employee_combo.currentData(),
            self.department_combo.currentData(),
            self._selected_kind(),
        )

    def _type_changed(self, *_args) -> None:
        if self.access_denied:
            return
        report_type = self.report_type.currentText()
        today = date.today()
        self.start_date.blockSignals(True)
        self.end_date.blockSignals(True)
        self.employee_combo.blockSignals(True)
        self.department_combo.blockSignals(True)
        try:
            if report_type == "فردي":
                if self.employee_combo.currentData() is None and self.employee_combo.count() > 1:
                    self.employee_combo.setCurrentIndex(1)
                self.department_combo.setCurrentIndex(0)
            elif report_type == "جميع الموظفين":
                self.employee_combo.setCurrentIndex(0)
                self.department_combo.setCurrentIndex(0)
            elif report_type == "يومي":
                self.start_date.setDate(today)
                self.end_date.setDate(today)
            elif report_type == "أسبوعي":
                days_since_saturday = (today.weekday() + 2) % 7
                week_start = today.fromordinal(today.toordinal() - days_since_saturday)
                self.start_date.setDate(week_start)
                self.end_date.setDate(week_start.fromordinal(week_start.toordinal() + 6))
            elif report_type == "شهري":
                self.start_date.setDate(today.replace(day=1))
                if today.month == 12:
                    next_month = date(today.year + 1, 1, 1)
                else:
                    next_month = date(today.year, today.month + 1, 1)
                self.end_date.setDate(next_month.fromordinal(next_month.toordinal() - 1))
            elif report_type == "سنوي":
                self.start_date.setDate(date(today.year, 1, 1))
                self.end_date.setDate(date(today.year, 12, 31))
            elif report_type == "حسب القسم":
                self.employee_combo.setCurrentIndex(0)
                if self.department_combo.currentData() is None and self.department_combo.count() > 1:
                    self.department_combo.setCurrentIndex(1)
        finally:
            self.start_date.blockSignals(False)
            self.end_date.blockSignals(False)
            self.employee_combo.blockSignals(False)
            self.department_combo.blockSignals(False)
        self.refresh_report()

    def _filter_changed(self, *_args) -> None:
        if not self.access_denied:
            self.refresh_report()

    def refresh_report(self) -> None:
        if self.access_denied:
            return
        self._pending_request = (self._request_serial + 1, self._request())
        self._request_serial += 1
        if self._job_thread is not None:
            self.status_label.setText("تم تحديث طلب التقرير؛ جارٍ انتظار اكتمال المعالجة...")
            return
        self._launch_pending_request()

    def _compute_report(self, request: tuple[Any, ...]) -> Any:
        start, end, employee_id, department, kind = request
        return self.service.build_report(start, end, employee_id=employee_id, department=department, kind=kind)

    def _launch_pending_request(self) -> None:
        if self._pending_request is None or self.access_denied:
            return
        request_id, request = self._pending_request
        self._pending_request = None
        self._begin_job(
            lambda: self._compute_report(request),
            lambda result: self._accept_result(request_id, result),
            "report",
            "جارٍ إعداد التقرير، يرجى الانتظار...",
        )

    def _accept_result(self, request_id: int, result: Any) -> None:
        if request_id != self._request_serial:
            return
        self._render_result(result)
        if self._pending_request is None:
            self.status_label.setText(f"تم إعداد التقرير بنجاح: {len(self.report.rows)} سجل")

    def _render_result(self, result: Any) -> None:
        self.report = result
        self._render_empty_table()
        self.report_table.setRowCount(len(result.rows))
        for row_index, row in enumerate(result.rows):
            values = (
                row.work_date,
                row.weekday,
                row.employee_no,
                row.full_name,
                row.department,
                row.start_time or "—",
                row.end_time or "—",
                row.duration_minutes,
                row.regular_minutes,
                row.overtime_minutes,
                format_money(row.regular_amount_cents, result.currency),
                format_money(row.overtime_amount_cents, result.currency),
                format_money(row.total_amount_cents, result.currency),
                "نعم" if row.is_friday else "لا",
                row.status,
                row.notes,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(western_digits(value))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight
                    if column in {3, 4, 15}
                    else Qt.AlignmentFlag.AlignCenter
                )
                if row.is_friday:
                    item.setBackground(QBrush(QColor("#4A402D")))
                    item.setForeground(QBrush(QColor("#F2D99F")))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                if column == 15:
                    item.setToolTip(western_digits(value))
                    note_font = item.font()
                    note_font.setPointSize(9)
                    item.setFont(note_font)
                self.report_table.setItem(row_index, column, item)
            self.report_table.setRowHeight(row_index, 29)
        self._update_totals(result.totals, result.currency)
        self._apply_search(self.search_edit.text())

    def _render_empty_table(self) -> None:
        self.report_table.setRowCount(0)
        self.report_table.clearContents()

    def _update_totals(self, totals: ReportTotals, currency: str) -> None:
        def duration(minutes: int) -> str:
            return western_digits(f"{minutes // 60} س {minutes % 60} د")

        values = {
            "duration": duration(totals.duration_minutes),
            "regular": duration(totals.regular_minutes),
            "overtime": duration(totals.overtime_minutes),
            "regular_amount": format_money(totals.regular_amount_cents, currency),
            "overtime_amount": format_money(totals.overtime_amount_cents, currency),
            "total_amount": format_money(totals.total_amount_cents, currency),
        }
        for key, value in values.items():
            self.total_values[key].setText(value)

    def _apply_search(self, text: str) -> None:
        query = western_digits(text).strip().casefold()
        for row in range(self.report_table.rowCount()):
            values = [
                self.report_table.item(row, column).text()
                for column in range(self.report_table.columnCount())
                if self.report_table.item(row, column) is not None
            ]
            self.report_table.setRowHidden(row, bool(query and query not in " ".join(values).casefold()))

    @property
    def is_busy(self) -> bool:
        return self._job_thread is not None

    def _set_actions_enabled(self, enabled: bool) -> None:
        for button in (
            self.refresh_button,
            self.excel_button,
            self.pdf_button,
            self.preview_button,
            self.print_button,
        ):
            button.setEnabled(enabled)

    def _begin_job(
        self,
        callback: Callable[[], Any],
        on_success: Callable[[Any], None],
        purpose: str,
        message: str,
    ) -> bool:
        if self._job_thread is not None or self.access_denied:
            return False
        self._job_purpose = purpose
        self._set_actions_enabled(False)
        self.status_label.setText(message)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._cursor_overridden = True
        QApplication.processEvents()
        thread = QThread(self)
        job = _AsyncJob(callback, self.thread())
        self._job_worker = job
        self._success_callback = on_success
        job.moveToThread(thread)
        thread.started.connect(job.run)
        job.succeeded.connect(self._job_succeeded, Qt.ConnectionType.QueuedConnection)
        job.failed.connect(self._job_failed, Qt.ConnectionType.QueuedConnection)
        job.finished.connect(thread.quit, Qt.ConnectionType.QueuedConnection)
        thread.finished.connect(self._job_finished)
        thread.finished.connect(thread.deleteLater)
        self._job_thread = thread
        thread.start()
        return True

    @Slot(object)
    def _job_succeeded(self, result: Any) -> None:
        callback = self._success_callback
        if callback is not None:
            callback(result)

    @Slot(str)
    def _job_failed(self, message: str) -> None:
        if self._job_purpose == "report":
            self.report = None
            self._render_empty_table()
            self._update_totals(ReportTotals(), "")
        self._show_error(message)

    def _show_error(self, message: str) -> None:
        self.status_label.setText(western_digits(message))
        self.status_label.setStyleSheet("color: #F08C8C; padding: 5px;")

    @Slot()
    def _job_finished(self) -> None:
        if self._cursor_overridden:
            QApplication.restoreOverrideCursor()
            self._cursor_overridden = False
        self._job_thread = None
        worker = self._job_worker
        if worker is not None:
            worker.deleteLater()
        self._job_worker = None
        self._success_callback = None
        self._job_purpose = ""
        self.status_label.setStyleSheet("")
        self._set_actions_enabled(not self.access_denied)
        if self._close_requested:
            self.close()
            return
        if self._pending_request is not None and not self.access_denied:
            self._launch_pending_request()

    def _ensure_report(self) -> ReportData:
        self._require_permission()
        if self.report is None:
            raise ValueError("أنشئ التقرير أولاً قبل تصديره أو طباعته")
        return self.report

    def _default_export_path(self, suffix: str) -> Path:
        report = self._ensure_report()
        directory = Path(EXPORT_DIR)
        return directory / f"SAM-Report-{report.start.isoformat()}-{report.end.isoformat()}{suffix}"

    def export_excel(self) -> str | None:
        try:
            report = self._ensure_report()
            selected, _filter = QFileDialog.getSaveFileName(
                self,
                "حفظ التقرير في Excel",
                str(self._default_export_path(".xlsx")),
                "ملفات Excel (*.xlsx)",
            )
            if not selected:
                return None
            path = Path(selected)
            if path.suffix.lower() != ".xlsx":
                path = path.with_suffix(".xlsx")
            self._begin_job(
                lambda: write_excel(report, path),
                lambda result: self._export_succeeded(result, "Excel"),
                "excel",
                "جارٍ تصدير ملف Excel، يرجى الانتظار...",
            )
            return str(path)
        except PermissionError as exc:
            self._show_error(str(exc))
        except Exception as exc:
            self._show_error(_AsyncJob._friendly_error(exc))
        return None

    def export_pdf(self) -> str | None:
        try:
            report = self._ensure_report()
            selected, _filter = QFileDialog.getSaveFileName(
                self,
                "حفظ التقرير في PDF",
                str(self._default_export_path(".pdf")),
                "ملفات PDF (*.pdf)",
            )
            if not selected:
                return None
            path = Path(selected)
            if path.suffix.lower() != ".pdf":
                path = path.with_suffix(".pdf")
            self._begin_job(
                lambda: write_pdf(report, path),
                lambda result: self._export_succeeded(result, "PDF"),
                "pdf",
                "جارٍ تصدير ملف PDF، يرجى الانتظار...",
            )
            return str(path)
        except PermissionError as exc:
            self._show_error(str(exc))
        except Exception as exc:
            self._show_error(_AsyncJob._friendly_error(exc))
        return None

    def _export_succeeded(self, path: str, kind: str) -> None:
        self.status_label.setText(western_digits(f"تم تصدير التقرير بنجاح إلى {kind}: {path}"))

    def _configure_printer(self, printer: QPrinter) -> None:
        report = self._ensure_report()
        paper_sizes = {
            "A4": QPageSize.PageSizeId.A4,
            "A5": QPageSize.PageSizeId.A5,
            "Letter": QPageSize.PageSizeId.Letter,
        }
        orientations = {
            "Landscape": QPageLayout.Orientation.Landscape,
            "Portrait": QPageLayout.Orientation.Portrait,
        }
        margin = report.print_margin_mm
        printer.setPageSize(QPageSize(paper_sizes[report.print_paper]))
        printer.setPageOrientation(orientations[report.print_orientation])
        printer.setPageMargins(QMarginsF(margin, margin, margin, margin), QPageLayout.Unit.Millimeter)

    def _paint_document(self, printer: QPrinter) -> None:
        report = self._ensure_report()
        previous_status = self.status_label.text()
        self.status_label.setText("جارٍ تجهيز صفحات الطباعة، يرجى الانتظار...")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            document = QTextDocument()
            document.setDefaultFont(QFont("Cairo", 9))
            document.setHtml(build_print_html(report))
            document.print_(printer)
            self._print_document = document
            self.status_label.setText("اكتمل تجهيز الطباعة بنجاح.")
        finally:
            QApplication.restoreOverrideCursor()
            if "اكتمل تجهيز الطباعة" not in self.status_label.text():
                self.status_label.setText(previous_status)

    def preview_report(self) -> None:
        try:
            self._ensure_report()
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            self._configure_printer(printer)
            dialog = QPrintPreviewDialog(printer, self)
            dialog.setWindowTitle("معاينة طباعة التقرير")
            dialog.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            dialog.paintRequested.connect(self._paint_document)
            self._preview_dialog = dialog
            dialog.exec()
        except PermissionError as exc:
            self._show_error(str(exc))
        except Exception as exc:
            self._show_error(_AsyncJob._friendly_error(exc))

    def print_report(self) -> None:
        try:
            self._ensure_report()
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            self._configure_printer(printer)
            dialog = QPrintDialog(printer, self)
            dialog.setWindowTitle("طباعة التقرير")
            dialog.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self._paint_document(printer)
        except PermissionError as exc:
            self._show_error(str(exc))
        except Exception as exc:
            self._show_error(_AsyncJob._friendly_error(exc))

    def closeEvent(self, event) -> None:
        thread = self._job_thread
        if thread is not None:
            self._close_requested = True
            self.status_label.setText("جارٍ إكمال العملية الحالية قبل إغلاق الصفحة...")
            event.ignore()
            return
        self._preview_dialog = None
        self._print_document = None
        super().closeEvent(event)
        self._close_requested = False
