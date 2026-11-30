from __future__ import annotations

import os
import re
import sqlite3
import sys
import threading
import time
from calendar import monthrange
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtGui import QPageLayout, QPageSize
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDateEdit, QFileDialog, QLabel, QLineEdit, QPushButton, QTableWidget

from sam_core.exporters import build_print_html, export_excel, export_pdf
from sam_core.reports import ReportService
from sam_ui.financial_reports_page import FinancialReportsPage
from sam_ui.reports_page import ReportsPage


class TemporaryDatabase:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


@pytest.fixture
def db(tmp_path: Path) -> TemporaryDatabase:
    path = tmp_path / "exports-test.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE employees (
            id INTEGER PRIMARY KEY,
            employee_no TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            job_title TEXT NOT NULL DEFAULT '',
            department TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            regular_rate_cents INTEGER,
            overtime_rate_cents INTEGER,
            hire_date TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL REFERENCES employees(id),
            work_date TEXT NOT NULL,
            start_time TEXT,
            end_time TEXT,
            period TEXT,
            duration_minutes INTEGER,
            regular_minutes INTEGER,
            overtime_minutes INTEGER,
            regular_rate_cents INTEGER,
            overtime_rate_cents INTEGER,
            regular_amount_cents INTEGER,
            overtime_amount_cents INTEGER,
            total_amount_cents INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            UNIQUE(employee_id, work_date)
        );
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.executemany(
        """
        INSERT INTO employees (
            id, employee_no, full_name, job_title, department, regular_rate_cents,
            overtime_rate_cents, hire_date, is_active
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, "E001", "أحمد علي", "فني", "الإنتاج", 6000, 9000, "2026-01-01", 1),
            (2, "E002", "سارة محمد", "محاسبة", "الإدارة", 3000, 4500, "2026-01-01", 1),
        ],
    )
    conn.executemany(
        "INSERT INTO settings(key, value) VALUES (?, ?)",
        [("organization_name", "شركة الاختبار"), ("currency", "ج.م")],
    )
    conn.executemany(
        """
        INSERT INTO attendance (
            employee_id, work_date, start_time, end_time, period, duration_minutes,
            regular_minutes, overtime_minutes, regular_rate_cents, overtime_rate_cents,
            regular_amount_cents, overtime_amount_cents, total_amount_cents, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, "2026-06-01", "08:00", "14:00", "صباحاً", 360, 360, 0, 6000, 9000, 36000, 0, 36000, "6 ساعات"),
            (1, "2026-06-03", "08:00", "18:00", "صباحاً", 600, 480, 120, 6000, 9000, 48000, 18000, 66000, "10 ساعات"),
            (1, "2026-06-05", "08:00", "11:00", "صباحاً", 180, 480, 180, 6000, 9000, 48000, 27000, 75000, "جمعة 3 ساعات"),
        ],
    )
    conn.commit()
    conn.close()
    return TemporaryDatabase(path)


@pytest.fixture
def report(db):
    return ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 7), employee_id=1)


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setLayoutDirection(Qt.RightToLeft)
    return app


def test_excel_contains_arabic_headers_values_and_totals(report, tmp_path):
    path = tmp_path / "report.xlsx"
    assert export_excel(report, path) == str(path)
    assert path.exists()

    workbook = load_workbook(path, data_only=True)
    sheet = workbook.active
    assert sheet.title == "التقرير"
    assert sheet.sheet_view.rightToLeft is True
    assert sheet.freeze_panes == "C7"
    assert sheet.page_setup.orientation == "landscape"
    assert sheet.page_setup.fitToWidth == 1
    assert sheet.page_setup.fitToHeight == 0
    assert sheet.print_title_rows == "$1:$6"
    assert sheet.print_area
    assert sheet["A1"].value == report.title
    assert sheet["A2"].value == report.organization_name
    headers = [sheet.cell(row=6, column=column).value for column in range(1, 17)]
    assert headers == [
        "التاريخ", "اليوم", "الرقم الوظيفي", "اسم الموظف", "القسم", "البداية", "النهاية",
        "المدة (دقيقة)", "العادي (دقيقة)", "الإضافي (دقيقة)", "قيمة العادي (قرش)",
        "قيمة الإضافي (قرش)", "الإجمالي (قرش)", "جمعة", "الحالة", "ملاحظات",
    ]
    assert sheet["A7"].value == "2026-06-01"
    assert sheet["C7"].value == "E001"
    assert sheet["D7"].value == "أحمد علي"
    assert sheet["H7"].value == 360
    assert sheet["I7"].value == 360
    assert sheet["K7"].value == 36000
    assert sheet["M7"].value == 36000
    assert sheet["A14"].value == "الإجمالي"
    assert sheet["H14"].value == report.totals.duration_minutes
    assert sheet["M14"].value == report.totals.total_amount_cents
    assert not any(
        digit in str(cell.value)
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
        for digit in "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹"
    )


def test_excel_uses_current_report_paper_orientation_and_margins(report, tmp_path):
    report.print_paper = "A5"
    report.print_orientation = "Portrait"
    report.print_margin_mm = 12.5
    path = tmp_path / "configured-report.xlsx"

    export_excel(report, path)
    sheet = load_workbook(path).active

    assert str(sheet.page_setup.paperSize) == sheet.PAPERSIZE_A5
    assert sheet.page_setup.orientation == "portrait"
    assert sheet.page_margins.left == pytest.approx(12.5 / 25.4)
    assert sheet.page_margins.right == pytest.approx(12.5 / 25.4)
    assert sheet.page_margins.top == pytest.approx(12.5 / 25.4)
    assert sheet.page_margins.bottom == pytest.approx(12.5 / 25.4)


def test_excel_styles_friday_rows_and_uses_navy_gold(report, tmp_path):
    path = tmp_path / "styled-report.xlsx"
    export_excel(report, path)
    sheet = load_workbook(path).active

    assert sheet["A1"].fill.fgColor.rgb[-6:] == "10233F"
    assert sheet["A1"].font.color.rgb[-6:] == "D8B45A"
    assert sheet["A6"].fill.fgColor.rgb[-6:] == "10233F"
    assert sheet["A6"].font.color.rgb[-6:] == "D8B45A"
    friday_row = next(row for row in range(7, 14) if sheet.cell(row=row, column=1).value == "2026-06-05")
    for column in range(1, 17):
        assert sheet.cell(row=friday_row, column=column).fill.fgColor.rgb[-6:] == "FFF2CC"
    assert sheet.cell(row=friday_row, column=2).font.bold is True


def test_excel_treats_user_values_as_literal_text(report, tmp_path):
    report.rows[0].notes = "=1+1"
    path = tmp_path / "literal-report.xlsx"
    export_excel(report, path)
    cell = load_workbook(path, data_only=False).active["P7"]

    assert cell.value == "=1+1"
    assert cell.data_type == "s"


def test_excel_long_notes_expand_rows_so_print_does_not_truncate(report, tmp_path):
    report.rows[0].notes = "ملاحظة طويلة " * 80
    path = tmp_path / "long-note-report.xlsx"
    export_excel(report, path)
    sheet = load_workbook(path).active

    assert sheet.row_dimensions[7].height > 25


def test_pdf_is_a4_has_header_and_embedded_arabic_font(report, tmp_path):
    path = tmp_path / "report.pdf"
    assert export_pdf(report, path) == str(path)
    data = path.read_bytes()

    assert data.startswith(b"%PDF-")
    assert b"/FontFile2" in data
    assert b"/BaseFont" in data
    media_box = re.search(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data)
    assert media_box
    width, height = float(media_box.group(3)), float(media_box.group(4))
    assert sorted((round(width), round(height))) == [595, 842]
    font_files = list((Path(__file__).resolve().parents[1] / "resources" / "fonts").glob("*.ttf"))
    assert font_files, "A bundled TrueType Arabic font is required in resources/fonts"
    assert report.organization_name.encode("utf-8") not in data  # Arabic must be font-encoded, not raw UTF-8.


@pytest.mark.parametrize(
    ("paper", "orientation", "expected_size"),
    [
        ("A5", "Portrait", (420, 595)),
        ("Letter", "Landscape", (792, 612)),
    ],
)
def test_pdf_uses_current_report_paper_and_orientation(report, tmp_path, paper, orientation, expected_size):
    report.print_paper = paper
    report.print_orientation = orientation
    report.print_margin_mm = 12.5
    path = tmp_path / f"{paper}-{orientation}.pdf"

    export_pdf(report, path)
    data = path.read_bytes()

    media_box = re.search(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", data)
    assert media_box
    width, height = float(media_box.group(3)), float(media_box.group(4))
    assert (round(width), round(height)) == expected_size


def test_print_html_is_rtl_escaped_and_highlights_friday(report):
    html = build_print_html(report)

    assert '<html dir="rtl" lang="ar">' in html
    assert 'dir="rtl"' in html
    assert "@page" in html
    assert "size: A4" in html
    assert "margin: 5mm" in html
    assert "friday" in html
    assert "الإجمالي" in html
    assert "شركة الاختبار" in html
    assert "2026-06-05" in html
    assert "36000" not in html  # User-facing money is formatted in currency units.
    assert not any(digit in html for digit in "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")


def test_print_html_uses_current_report_page_settings(report):
    report.print_paper = "A5"
    report.print_orientation = "Portrait"
    report.print_margin_mm = 12.5

    html = build_print_html(report)

    assert "@page { size: A5 portrait; margin: 12.5mm; }" in html
    assert '<html dir="rtl" lang="ar">' in html
    assert not any(digit in html for digit in "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")


def test_print_html_money_units_and_column_widths_match_the_page(report):
    html = build_print_html(report)
    widths_by_column = {}
    for selectors, width in re.findall(
        r"((?:\.report th:nth-child\(\d+\)(?:, )?)+) \{ width: ([\d.]+)%; \}", html
    ):
        for column in re.findall(r"nth-child\((\d+)\)", selectors):
            widths_by_column[int(column)] = float(width)

    assert "قيمة العادي (قرش)" not in html
    assert "قيمة العادي" in html
    assert "360.00 ج.م" in html
    assert len(widths_by_column) == 16
    assert sum(widths_by_column.values()) == 100.0


def test_print_html_escapes_user_content(report):
    html = build_print_html(report)
    report.organization_name = '<script>alert("x")</script>'
    escaped = build_print_html(report)
    assert "<script>" not in escaped
    assert "&lt;script&gt;" in escaped


def _widget(page, cls, object_name=None):
    for widget in page.findChildren(cls):
        if object_name is None or widget.objectName() == object_name:
            return widget
    raise AssertionError(f"Missing {cls.__name__} named {object_name!r}")


def _wait_for_page(page, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if not page.is_busy:
            return
        QTest.qWait(10)
    raise AssertionError("Report page background job did not finish")


def _set_period(page, start, end):
    _widget(page, QDateEdit, "start_date").setDate(start)
    _widget(page, QDateEdit, "end_date").setDate(end)
    page.refresh_report()
    _wait_for_page(page)


def test_reports_page_constructs_with_controls_rtl_and_real_report(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _widget(page, QComboBox, "employee_combo").setCurrentIndex(1)
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    page.show()
    QApplication.processEvents()

    assert page.layoutDirection() == Qt.RightToLeft
    assert _widget(page, QDateEdit, "start_date").date().toPython() == date(2026, 6, 1)
    assert _widget(page, QDateEdit, "end_date").date().toPython() == date(2026, 6, 7)
    assert _widget(page, QComboBox, "report_type").count() == 11
    assert _widget(page, QComboBox, "employee_combo").count() == 3
    assert _widget(page, QComboBox, "department_combo").count() == 3
    assert _widget(page, QLineEdit, "search_edit")
    table = _widget(page, QTableWidget, "report_table")
    assert table.columnCount() == 16
    assert table.rowCount() == 7
    assert table.item(0, 0).text() == "2026-06-01"
    assert page.report.totals.total_amount_cents == 177000
    for name in ("excel_button", "pdf_button", "preview_button", "print_button", "refresh_button"):
        assert isinstance(_widget(page, QPushButton, name), QPushButton)
    page.close()


def test_report_page_defaults_to_a_period_that_contains_seeded_content(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _wait_for_page(page)

    assert page.report is not None
    assert page.report.rows
    assert page.start_date.date().toPython() <= date(2026, 6, 1)
    assert page.end_date.date().toPython() >= date(2026, 6, 7)
    page.close()


def test_long_notes_have_full_hover_text_without_expanding_rows(qapp, db):
    long_note = "ملاحظة طويلة " * 80
    with db.connection() as conn:
        conn.execute("UPDATE attendance SET notes = ? WHERE employee_id = 1 AND work_date = '2026-06-01'", (long_note,))
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 1))
    note_item = next(
        page.report_table.item(row, 15)
        for row in range(page.report_table.rowCount())
        if page.report_table.item(row, 2).text() == "E001"
    )

    assert note_item.toolTip() == long_note
    assert page.report_table.rowHeight(0) <= 32
    page.close()


def test_invalid_period_shows_arabic_error_and_restores_controls(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    _widget(page, QDateEdit, "start_date").setDate(date(2026, 6, 7))
    _widget(page, QDateEdit, "end_date").setDate(date(2026, 6, 1))
    page.refresh_report()
    _wait_for_page(page)

    assert page.report is None
    assert "تاريخ النهاية" in page.status_label.text()
    assert page.refresh_button.isEnabled()
    page.close()


def test_report_type_presets_change_dates_and_filters(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    combo = _widget(page, QComboBox, "report_type")
    start = _widget(page, QDateEdit, "start_date")
    end = _widget(page, QDateEdit, "end_date")

    today = date.today()
    week_start = today - timedelta(days=(today.weekday() + 2) % 7)
    month_end = today.replace(day=monthrange(today.year, today.month)[1])
    for label, expected_start, expected_end in [
        ("يومي", today, today),
        ("أسبوعي", week_start, week_start + timedelta(days=6)),
        ("شهري", today.replace(day=1), month_end),
        ("سنوي", date(today.year, 1, 1), date(today.year, 12, 31)),
    ]:
        combo.setCurrentText(label)
        _wait_for_page(page)
        assert start.date().toPython() == expected_start
        assert end.date().toPython() == expected_end
    page.close()


def test_regular_overtime_and_department_presets_build_filtered_reports(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    combo = _widget(page, QComboBox, "report_type")
    department = _widget(page, QComboBox, "department_combo")

    combo.setCurrentText("عادية")
    _wait_for_page(page)
    assert all(row.regular_minutes > 0 for row in page.report.rows)

    combo.setCurrentText("إضافية")
    _wait_for_page(page)
    assert all(row.overtime_minutes > 0 for row in page.report.rows)

    department.setCurrentIndex(department.findData("الإدارة"))
    combo.setCurrentText("حسب القسم")
    _wait_for_page(page)
    assert {row.employee_id for row in page.report.rows} == {2}
    page.close()


def test_employee_search_filters_visible_table_rows(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    search = _widget(page, QLineEdit, "search_edit")
    search.setText("E001")
    QApplication.processEvents()
    assert sum(not page.report_table.isRowHidden(row) for row in range(page.report_table.rowCount())) == 7
    assert sum(page.report_table.isRowHidden(row) for row in range(page.report_table.rowCount())) == 7
    search.setText("E999")
    QApplication.processEvents()
    assert all(page.report_table.isRowHidden(row) for row in range(page.report_table.rowCount()))
    page.close()


def test_financial_page_constructs_with_real_totals_and_exports(qapp, db, tmp_path):
    page = FinancialReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    page.show()
    QApplication.processEvents()

    assert page.layoutDirection() == Qt.RightToLeft
    assert page.financial_summary["total_amount_cents"] == 201000
    table = _widget(page, QTableWidget, "report_table")
    assert table.columnCount() == 10
    assert table.rowCount() == 2
    assert _widget(page, QPushButton, "excel_button")
    assert _widget(page, QPushButton, "pdf_button")
    assert _widget(page, QPushButton, "preview_button")
    assert _widget(page, QPushButton, "print_button")
    page.close()


def test_individual_and_all_employee_presets_change_the_actual_filter(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    combo = _widget(page, QComboBox, "report_type")
    employees = _widget(page, QComboBox, "employee_combo")

    employees.setCurrentIndex(1)
    combo.setCurrentText("فردي")
    _wait_for_page(page)
    assert {row.employee_id for row in page.report.rows} == {1}

    department = _widget(page, QComboBox, "department_combo")
    department.setCurrentIndex(department.findData("الإدارة"))
    combo.setCurrentText("جميع الموظفين")
    _wait_for_page(page)
    assert employees.currentData() is None
    assert department.currentData() is None
    assert {row.employee_id for row in page.report.rows} == {1, 2}
    page.close()


def test_report_page_highlights_friday_rows(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    table = page.report_table
    friday_row = next(row for row in range(table.rowCount()) if table.item(row, 0).text() == "2026-06-05")
    friday = table.item(friday_row, 0)
    monday = table.item(0, 0)

    assert friday.text() == "2026-06-05"
    assert friday.background().color().name() != monday.background().color().name()
    assert friday.font().bold()
    page.close()


def test_report_page_export_buttons_write_real_files(qapp, db, tmp_path, monkeypatch):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    excel_path = tmp_path / "ui-report.xlsx"
    pdf_path = tmp_path / "ui-report.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(excel_path), ""))

    page.export_excel()
    _wait_for_page(page)
    assert excel_path.exists()
    assert "تم تصدير" in page.status_label.text()

    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(pdf_path), ""))
    page.export_pdf()
    _wait_for_page(page)
    assert pdf_path.read_bytes().startswith(b"%PDF-")
    assert "تم تصدير" in page.status_label.text()
    page.close()


def test_report_page_print_path_uses_a4_landscape_and_exact_5mm_margins(qapp, db, tmp_path):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(tmp_path / "printed-report.pdf"))

    page._configure_printer(printer)
    layout = printer.pageLayout()
    margins = layout.margins(QPageLayout.Millimeter)
    assert layout.pageSize().id() == QPageSize.PageSizeId.A4
    assert layout.orientation() == QPageLayout.Orientation.Landscape
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (5.0, 5.0, 5.0, 5.0)
    page._paint_document(printer)
    assert (tmp_path / "printed-report.pdf").read_bytes().startswith(b"%PDF-")
    assert "اكتمل تجهيز الطباعة" in page.status_label.text()
    page.close()


def test_report_page_printer_uses_current_report_page_settings(qapp, db, tmp_path):
    with db.connection() as conn:
        conn.executemany(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            [
                ("print_paper", "A5"),
                ("print_orientation", "Portrait"),
                ("print_margin_mm", "12.5"),
            ],
        )
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(tmp_path / "configured-printed-report.pdf"))

    page._configure_printer(printer)
    layout = printer.pageLayout()
    margins = layout.margins(QPageLayout.Millimeter)

    assert layout.pageSize().id() == QPageSize.PageSizeId.A5
    assert layout.orientation() == QPageLayout.Orientation.Portrait
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (12.5, 12.5, 12.5, 12.5)
    page._paint_document(printer)
    assert (tmp_path / "configured-printed-report.pdf").read_bytes().startswith(b"%PDF-")
    page.close()


def test_financial_report_page_inherits_current_printer_settings(qapp, db):
    with db.connection() as conn:
        conn.executemany(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            [
                ("print_paper", "Letter"),
                ("print_orientation", "Portrait"),
                ("print_margin_mm", "8.25"),
            ],
        )
    page = FinancialReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    printer = QPrinter(QPrinter.HighResolution)

    page._configure_printer(printer)
    layout = printer.pageLayout()
    margins = layout.margins(QPageLayout.Millimeter)

    assert layout.pageSize().id() == QPageSize.PageSizeId.Letter
    assert layout.orientation() == QPageLayout.Orientation.Portrait
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (8.25, 8.25, 8.25, 8.25)
    page.close()


def test_invalid_print_settings_fall_back_across_excel_html_and_printer(qapp, db, tmp_path):
    with db.connection() as conn:
        conn.executemany(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            [
                ("print_paper", "A3"),
                ("print_orientation", "Diagonal"),
                ("print_margin_mm", "nan"),
            ],
        )
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    path = tmp_path / "fallback-report.xlsx"
    export_excel(page.report, path)
    sheet = load_workbook(path).active
    printer = QPrinter(QPrinter.HighResolution)
    page._configure_printer(printer)
    layout = printer.pageLayout()
    margins = layout.margins(QPageLayout.Millimeter)

    assert (page.report.print_paper, page.report.print_orientation, page.report.print_margin_mm) == (
        "A4",
        "Landscape",
        5.0,
    )
    assert str(sheet.page_setup.paperSize) == sheet.PAPERSIZE_A4
    assert sheet.page_setup.orientation == "landscape"
    assert sheet.page_margins.left == pytest.approx(5 / 25.4)
    assert "@page { size: A4 landscape; margin: 5mm; }" in build_print_html(page.report)
    assert layout.pageSize().id() == QPageSize.PageSizeId.A4
    assert layout.orientation() == QPageLayout.Orientation.Landscape
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (5.0, 5.0, 5.0, 5.0)
    page.close()


def test_closing_busy_page_defers_until_the_worker_finishes(qapp, db):
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    _set_period(page, date(2026, 6, 1), date(2026, 6, 7))
    release = threading.Event()
    page.show()

    def slow_job():
        release.wait(timeout=2)
        return "done"

    page._begin_job(slow_job, lambda result: None, "test", "جارٍ اختبار العملية...")
    page.close()
    assert page.isVisible()
    release.set()
    _wait_for_page(page)

    assert not page.isVisible()
    page.show()
    page.refresh_report()
    _wait_for_page(page)
    assert page.isVisible()
    page.close()


def test_pages_enforce_reports_view_permission(qapp, db, monkeypatch):
    try:
        import sam_core.permissions as permissions
    except ImportError:
        permissions = SimpleNamespace(has_permission=lambda user, permission: False)
        monkeypatch.setitem(sys.modules, "sam_core.permissions", permissions)
    else:
        monkeypatch.setattr(permissions, "has_permission", lambda user, permission: False)
    page = ReportsPage(db, SimpleNamespace(is_active=True, role="viewer"))
    assert page.access_denied is True
    assert not _widget(page, QPushButton, "refresh_button").isEnabled()
    assert "صلاحية" in _widget(page, QLabel, "denial_label").text()
    page.close()
