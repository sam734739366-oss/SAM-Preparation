"""Financial reports aggregated by employee, department, and period."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from sam_core.exporters import format_money
from sam_core.reports import ReportData, western_digits
from sam_ui.reports_page import ReportsPage


class FinancialReportsPage(ReportsPage):
    """Salary-focused view with the same real Excel/PDF/print pipeline."""

    REPORT_TYPES = (
        "فردي",
        "جميع الموظفين",
        "يومي",
        "أسبوعي",
        "شهري",
        "سنوي",
        "فترة مخصصة",
        "مالي",
        "حسب القسم",
    )
    TABLE_HEADERS = (
        "الرقم الوظيفي",
        "اسم الموظف",
        "القسم",
        "أيام الحضور",
        "إجمالي المدة",
        "الدقائق العادية",
        "الدقائق الإضافية",
        "قيمة العادي",
        "قيمة الإضافي",
        "الإجمالي المستحق",
    )
    TABLE_WIDTHS = (115, 180, 140, 105, 125, 125, 125, 145, 145, 160)
    default_report_type = "مالي"
    page_title = "التقارير المالية"
    page_subtitle = "المستحقات حسب الموظف والقسم والفترة مع الإجماليات الفعلية"

    def __init__(self, db, user, parent=None):
        self.financial_summary: dict[str, Any] = {}
        super().__init__(db, user, parent)

    def _build_additional_content(self) -> None:
        self.department_summary = QTableWidget()
        self.department_summary.setObjectName("department_summary")
        self.department_summary.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.department_summary.setColumnCount(6)
        self.department_summary.setHorizontalHeaderLabels(
            ("القسم", "عدد الموظفين", "إجمالي المدة", "قيمة العادي", "قيمة الإضافي", "الإجمالي المستحق")
        )
        self.department_summary.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.department_summary.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.department_summary.setAlternatingRowColors(True)
        self.department_summary.verticalHeader().setVisible(False)
        self.department_summary.horizontalHeader().setStretchLastSection(True)
        self.department_summary.setMaximumHeight(190)
        for index, width in enumerate((180, 115, 140, 150, 150, 170)):
            self.department_summary.setColumnWidth(index, width)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel("ملخص الأقسام")
        label.setObjectName("muted")
        layout.addWidget(label)
        layout.addWidget(self.department_summary)
        root = self.layout()
        root.insertWidget(root.count() - 2, container, 1)

    def _compute_report(self, request: tuple[Any, ...]) -> tuple[ReportData, dict[str, Any]]:
        start, end, employee_id, department, _kind = request
        report = self.service.build_report(
            start,
            end,
            employee_id=employee_id,
            department=department,
            kind="financial",
        )
        summary = self.service.financial_summary(start, end, department=department)
        if employee_id is not None:
            summary["rows"] = [row for row in summary["rows"] if row["employee_id"] == employee_id]
            selected_departments = {row["department"] for row in summary["rows"]}
            summary["departments"] = [
                row for row in summary["departments"] if row["department"] in selected_departments
            ]
            for item in summary["departments"]:
                item["employee_count"] = sum(
                    1 for row in summary["rows"] if row["department"] == item["department"]
                )
                for field in (
                    "duration_minutes",
                    "regular_minutes",
                    "overtime_minutes",
                    "regular_amount_cents",
                    "overtime_amount_cents",
                    "total_amount_cents",
                ):
                    item[field] = sum(
                        row[field] for row in summary["rows"] if row["department"] == item["department"]
                    )
            summary["totals"] = report.totals
            summary["total_employees"] = len(summary["rows"])
            for field in (
                "duration_minutes",
                "regular_minutes",
                "overtime_minutes",
                "regular_amount_cents",
                "overtime_amount_cents",
                "total_amount_cents",
            ):
                summary[field] = getattr(report.totals, field)
        return report, summary

    def _render_result(self, result: tuple[ReportData, dict[str, Any]]) -> None:
        report, summary = result
        self.report = report
        self.financial_summary = summary
        self.report_table.setRowCount(len(summary["rows"]))
        for row_index, row in enumerate(summary["rows"]):
            values = (
                row["employee_no"],
                row["full_name"],
                row["department"],
                row["attendance_days"],
                self._duration(row["duration_minutes"]),
                self._duration(row["regular_minutes"]),
                self._duration(row["overtime_minutes"]),
                format_money(row["regular_amount_cents"], report.currency),
                format_money(row["overtime_amount_cents"], report.currency),
                format_money(row["total_amount_cents"], report.currency),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(western_digits(value))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight
                    if column in {1, 2}
                    else Qt.AlignmentFlag.AlignCenter
                )
                if row["friday_days"]:
                    item.setBackground(QBrush(QColor("#272F38")))
                self.report_table.setItem(row_index, column, item)
            self.report_table.setRowHeight(row_index, 30)

        departments = summary["departments"]
        self.department_summary.setRowCount(len(departments))
        for row_index, row in enumerate(departments):
            values = (
                row["department"],
                row["employee_count"],
                self._duration(row["duration_minutes"]),
                format_money(row["regular_amount_cents"], report.currency),
                format_money(row["overtime_amount_cents"], report.currency),
                format_money(row["total_amount_cents"], report.currency),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(western_digits(value))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight if column == 0 else Qt.AlignmentFlag.AlignCenter
                )
                self.department_summary.setItem(row_index, column, item)
            self.department_summary.setRowHeight(row_index, 28)
        self._update_totals(report.totals, report.currency)
        self._apply_search(self.search_edit.text())

    @staticmethod
    def _duration(minutes: int) -> str:
        return western_digits(f"{minutes // 60} س {minutes % 60} د")

    def _render_empty_table(self) -> None:
        super()._render_empty_table()
        if hasattr(self, "department_summary"):
            self.department_summary.setRowCount(0)
            self.department_summary.clearContents()

    def _job_failed(self, message: str) -> None:
        super()._job_failed(message)
        self.financial_summary = {}
