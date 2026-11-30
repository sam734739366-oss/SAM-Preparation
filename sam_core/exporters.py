"""Excel, Arabic PDF, and browser/Qt print renderers for report data."""

from __future__ import annotations

from html import escape
from math import ceil
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, A5, LETTER, landscape, portrait
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .reports import ReportData, ReportRow, ReportTotals, western_digits


NAVY = "10233F"
GOLD = "D8B45A"
FRIDAY_FILL = "FFF2CC"
PALE_BLUE = "F3F6FA"
HEADERS = (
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
    "قيمة العادي (قرش)",
    "قيمة الإضافي (قرش)",
    "الإجمالي (قرش)",
    "جمعة",
    "الحالة",
    "ملاحظات",
)
_THIN = Side(style="thin", color="D6DEE8")


def format_money(cents: int, currency: str = "") -> str:
    """Format integer cents for display without performing money arithmetic."""

    sign = "-" if cents < 0 else ""
    value = abs(int(cents))
    text = f"{sign}{value // 100:,}.{value % 100:02d}"
    return western_digits(f"{text} {currency}".strip())


def _row_values(row: ReportRow) -> list[object]:
    return [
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
        row.regular_amount_cents,
        row.overtime_amount_cents,
        row.total_amount_cents,
        "نعم" if row.is_friday else "لا",
        row.status,
        row.notes,
    ]


def _excel_value(value: object) -> object:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else western_digits(value)


def _totals_values(totals: ReportTotals) -> list[object]:
    return [
        "الإجمالي",
        "",
        "",
        "",
        "",
        "",
        "",
        totals.duration_minutes,
        totals.regular_minutes,
        totals.overtime_minutes,
        totals.regular_amount_cents,
        totals.overtime_amount_cents,
        totals.total_amount_cents,
        "",
        "",
        "",
    ]


def export_excel(report: ReportData, path: str | Path) -> str:
    """Write a styled RTL workbook; amount cells remain integer cents."""

    destination = Path(path).expanduser()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "التقرير"
    sheet.sheet_view.rightToLeft = True
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "C7"

    title_font = Font(name="Cairo", size=18, bold=True, color=GOLD)
    header_font = Font(name="Cairo", size=10, bold=True, color=GOLD)
    body_font = Font(name="Cairo", size=10, color=NAVY)
    total_font = Font(name="Cairo", size=10, bold=True, color=NAVY)
    navy_fill = PatternFill("solid", fgColor=NAVY)
    gold_fill = PatternFill("solid", fgColor=GOLD)
    friday_fill = PatternFill("solid", fgColor=FRIDAY_FILL)
    pale_fill = PatternFill("solid", fgColor=PALE_BLUE)
    border = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)

    metadata = (
        (1, report.title, title_font, 30),
        (2, report.organization_name, Font(name="Cairo", size=12, bold=True, color=NAVY), 23),
        (
            3,
            f"الفترة: {report.start.isoformat()} إلى {report.end.isoformat()}",
            body_font,
            21,
        ),
        (
            4,
            f"تاريخ الإنشاء: {report.generated_at}    العملة: {report.currency}",
            body_font,
            21,
        ),
        (5, "جميع المبالغ بالمقادير الصحيحة بالقرش", Font(name="Cairo", size=9, italic=True, color="62748A"), 20),
    )
    for row_number, text, font, height in metadata:
        sheet.merge_cells(start_row=row_number, start_column=1, end_row=row_number, end_column=16)
        cell = sheet.cell(row=row_number, column=1, value=western_digits(text))
        cell.data_type = "s"
        cell.font = font
        cell.alignment = Alignment(horizontal="right", vertical="center", readingOrder=2)
        cell.fill = navy_fill if row_number == 1 else PatternFill("solid", fgColor="FFFFFF")
        sheet.row_dimensions[row_number].height = height

    for column, header in enumerate(HEADERS, start=1):
        cell = sheet.cell(row=6, column=column, value=header)
        cell.font = header_font
        cell.fill = navy_fill
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True, readingOrder=2)
    sheet.row_dimensions[6].height = 34

    first_data_row = 7
    for offset, row in enumerate(report.rows):
        row_number = first_data_row + offset
        note_length = len(western_digits(row.notes))
        note_lines = max(1, ceil(note_length / 30))
        note_font_size = max(6, min(10, 360 / (note_lines * 1.4)))
        note_height = min(409, note_lines * note_font_size * 1.4 + 8)
        for column, value in enumerate(_row_values(row), start=1):
            cell = sheet.cell(row=row_number, column=column, value=_excel_value(value))
            if isinstance(value, str):
                cell.data_type = "s"
            cell.font = body_font
            cell.border = border
            cell.fill = friday_fill if row.is_friday else (pale_fill if offset % 2 else PatternFill("solid", fgColor="FFFFFF"))
            cell.alignment = Alignment(
                horizontal="center" if column in {1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13, 14} else "right",
                vertical="center",
                wrap_text=column in {4, 5, 15, 16},
                readingOrder=2,
            )
            if column in {8, 9, 10, 11, 12, 13}:
                cell.number_format = "#,##0"
            if row.is_friday:
                cell.font = Font(name="Cairo", size=10, bold=True, color=NAVY)
            if column == 16 and note_length > 180:
                cell.font = Font(name="Cairo", size=note_font_size, bold=row.is_friday, color=NAVY)
        sheet.row_dimensions[row_number].height = max(29 if row.is_friday else 25, note_height)

    total_row = first_data_row + len(report.rows)
    for column, value in enumerate(_totals_values(report.totals), start=1):
        cell = sheet.cell(row=total_row, column=column, value=_excel_value(value))
        cell.font = total_font
        cell.fill = gold_fill
        cell.border = border
        cell.alignment = Alignment(horizontal="center" if column > 1 else "right", vertical="center", readingOrder=2)
        if column in {8, 9, 10, 11, 12, 13}:
            cell.number_format = "#,##0"
    sheet.row_dimensions[total_row].height = 28

    widths = (13, 12, 15, 24, 18, 11, 11, 14, 14, 14, 17, 17, 17, 9, 18, 30)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    if report.rows:
        sheet.auto_filter.ref = f"A6:P{total_row - 1}"
    sheet.print_area = f"A1:P{total_row}"
    sheet.print_title_rows = "1:6"
    sheet.page_setup.orientation = report.print_orientation.lower()
    sheet.page_setup.paperSize = {
        "A4": sheet.PAPERSIZE_A4,
        "A5": sheet.PAPERSIZE_A5,
        "Letter": sheet.PAPERSIZE_LETTER,
    }[report.print_paper]
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    margin = report.print_margin_mm / 25.4
    sheet.page_margins = PageMargins(left=margin, right=margin, top=margin, bottom=margin, header=0.2, footer=0.2)
    sheet.print_options.horizontalCentered = True
    sheet.oddFooter.center.text = "صفحة &P من &N"
    sheet.oddFooter.center.size = 9
    sheet.oddFooter.center.font = "Cairo"
    destination.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(destination)
    return str(destination)


def _bundled_font() -> Path:
    font_dir = Path(__file__).resolve().parents[1] / "resources" / "fonts"
    preferred = (
        "Cairo-Regular.ttf",
        "Cairo.ttf",
        "NotoSansArabic-Regular.ttf",
        "NotoNaskhArabic-Regular.ttf",
        "Amiri-Regular.ttf",
    )
    for name in preferred:
        candidate = font_dir / name
        if candidate.is_file():
            return candidate
    candidates = sorted(font_dir.glob("*.ttf")) if font_dir.is_dir() else []
    if candidates:
        return candidates[0]
    raise RuntimeError("تعذر العثور على خط عربي TrueType داخل resources/fonts")


def _register_arabic_font() -> None:
    if "SAMArabic" not in pdfmetrics.getRegisteredFontNames():
        path = _bundled_font()
        pdfmetrics.registerFont(TTFont("SAMArabic", str(path)))
        # Cairo is a variable/static regular file; using it for bold guarantees
        # embedded Arabic glyphs even when a separate bold font is not supplied.
        pdfmetrics.registerFont(TTFont("SAMArabicBold", str(path)))
        pdfmetrics.registerFontFamily(
            "SAMArabic",
            normal="SAMArabic",
            bold="SAMArabicBold",
            italic="SAMArabic",
            boldItalic="SAMArabicBold",
        )


def _rtl_text(value: object) -> str:
    text = western_digits(value)
    return get_display(arabic_reshaper.reshape(text))


def _paragraph(value: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(_rtl_text(value)), style)


def export_pdf(report: ReportData, path: str | Path) -> str:
    """Write a configured PDF with connected, embedded Arabic glyphs."""

    destination = Path(path).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)
    _register_arabic_font()
    base_size = {"A4": A4, "A5": A5, "Letter": LETTER}[report.print_paper]
    page_width, page_height = (
        landscape(base_size) if report.print_orientation == "Landscape" else portrait(base_size)
    )
    margin = report.print_margin_mm * mm
    document = SimpleDocTemplate(
        str(destination),
        pagesize=(page_width, page_height),
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=western_digits(report.title),
        author=western_digits(report.organization_name),
        subject="SAM Preparation",
    )
    title_style = ParagraphStyle(
        "arabic-title", fontName="SAMArabicBold", fontSize=17, leading=22,
        textColor=colors.HexColor("#10233F"), alignment=TA_RIGHT,
    )
    org_style = ParagraphStyle(
        "arabic-org", fontName="SAMArabicBold", fontSize=11, leading=15,
        textColor=colors.HexColor("#92713A"), alignment=TA_RIGHT,
    )
    meta_style = ParagraphStyle(
        "arabic-meta", fontName="SAMArabic", fontSize=8.5, leading=12,
        textColor=colors.HexColor("#33475F"), alignment=TA_RIGHT,
    )
    cell_style = ParagraphStyle(
        "arabic-cell", fontName="SAMArabic", fontSize=5.7, leading=7.4,
        textColor=colors.HexColor("#10233F"), alignment=TA_RIGHT,
    )
    center_style = ParagraphStyle(
        "arabic-center", parent=cell_style, alignment=TA_CENTER,
    )
    header_style = ParagraphStyle(
        "arabic-header", fontName="SAMArabicBold", fontSize=5.8, leading=7.2,
        textColor=colors.HexColor("#F2D99F"), alignment=TA_CENTER,
    )
    total_style = ParagraphStyle(
        "arabic-total", fontName="SAMArabicBold", fontSize=6.2, leading=8,
        textColor=colors.HexColor("#10233F"), alignment=TA_CENTER,
    )

    story = [
        _paragraph(report.title, title_style),
        _paragraph(report.organization_name, org_style),
        _paragraph(f"الفترة: {report.start.isoformat()} إلى {report.end.isoformat()}", meta_style),
        _paragraph(f"تاريخ الإنشاء: {report.generated_at}    العملة: {report.currency}", meta_style),
        Spacer(1, 3 * mm),
    ]
    totals = report.totals
    summary_data = [[
        _paragraph(label, header_style) for label in (
            "إجمالي المدة", "الدقائق العادية", "الدقائق الإضافية",
            "قيمة العادي", "قيمة الإضافي", "الإجمالي المستحق",
        )
    ], [
        _paragraph(f"{totals.duration_minutes} دقيقة", total_style),
        _paragraph(f"{totals.regular_minutes} دقيقة", total_style),
        _paragraph(f"{totals.overtime_minutes} دقيقة", total_style),
        _paragraph(format_money(totals.regular_amount_cents, report.currency), total_style),
        _paragraph(format_money(totals.overtime_amount_cents, report.currency), total_style),
        _paragraph(format_money(totals.total_amount_cents, report.currency), total_style),
    ]]
    summary = Table(summary_data, colWidths=[document.width / 6] * 6, hAlign="RIGHT")
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#10233F")),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F4E5BC")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D8B45A")),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D8B45A")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.extend((summary, Spacer(1, 3 * mm)))

    # Reverse physical column order so the first Arabic field starts on the right.
    table_rows: list[list[object]] = [[_paragraph(value, header_style) for value in reversed(HEADERS)]]
    for row in report.rows:
        values = list(reversed(_row_values(row)))
        table_rows.append([
            _paragraph(value, center_style if index not in {3, 4, 11, 12} else cell_style)
            for index, value in enumerate(values)
        ])
    total_values = list(reversed(_totals_values(totals)))
    table_rows.append([_paragraph(value, total_style) for value in total_values])
    raw_widths = (78, 52, 47, 72, 53, 38, 38, 43, 43, 43, 53, 53, 54, 30, 55, 105)
    scale = document.width / sum(raw_widths)
    table = LongTable(
        table_rows,
        colWidths=[width * scale for width in reversed(raw_widths)],
        repeatRows=1,
        hAlign="RIGHT",
        splitByRow=1,
    )
    commands = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#10233F")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#D8B45A")),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C8D3DF")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
    ]
    for index, row in enumerate(report.rows, start=1):
        fill = "#FFF2CC" if row.is_friday else ("#F3F6FA" if index % 2 == 0 else "#FFFFFF")
        commands.append(("BACKGROUND", (0, index), (-1, index), colors.HexColor(fill)))
    table.setStyle(TableStyle(commands))
    story.append(table)

    def footer(canvas, _document):
        canvas.saveState()
        canvas.setFont("SAMArabic", 7)
        canvas.setFillColor(colors.HexColor("#62748A"))
        canvas.drawRightString(page_width - margin, margin, _rtl_text(f"صفحة {canvas.getPageNumber()}"))
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return str(destination)


def build_print_html(report: ReportData) -> str:
    """Build self-contained RTL HTML suitable for QTextDocument printing."""

    def cell(value: object) -> str:
        return escape(western_digits(value))

    html_headers = tuple(header.replace(" (قرش)", "") for header in HEADERS)
    header = "".join(f"<th>{cell(value)}</th>" for value in html_headers)
    body_rows: list[str] = []
    for row in report.rows:
        values = _row_values(row)
        values[10] = format_money(row.regular_amount_cents, report.currency)
        values[11] = format_money(row.overtime_amount_cents, report.currency)
        values[12] = format_money(row.total_amount_cents, report.currency)
        class_name = ' class="friday"' if row.is_friday else ""
        body_rows.append(
            f"<tr{class_name}>" + "".join(f"<td>{cell(value)}</td>" for value in values) + "</tr>"
        )
    if not body_rows:
        body_rows.append(f'<tr><td colspan="16">{cell("لا توجد بيانات للفترة المحددة")}</td></tr>')
    totals = report.totals
    total_values = _totals_values(totals)
    total_values[10] = format_money(totals.regular_amount_cents, report.currency)
    total_values[11] = format_money(totals.overtime_amount_cents, report.currency)
    total_values[12] = format_money(totals.total_amount_cents, report.currency)
    total_row = "<tfoot><tr>" + "".join(f"<td>{cell(value)}</td>" for value in total_values) + "</tr></tfoot>"
    return f"""<!DOCTYPE html>
<html dir="rtl" lang="ar">
<head>
<meta charset="utf-8">
<title>{cell(report.title)}</title>
<style>
@page {{ size: {report.print_paper} {report.print_orientation.lower()}; margin: {report.print_margin_mm:g}mm; }}
* {{ box-sizing: border-box; }}
body {{ direction: rtl; font-family: Cairo, Tahoma, Arial, sans-serif; color: #10233F; margin: 0; font-size: 10pt; }}
h1 {{ margin: 0 0 2mm; color: #10233F; font-size: 20pt; text-align: right; }}
h2 {{ margin: 0 0 2mm; color: #92713A; font-size: 13pt; text-align: right; }}
p {{ margin: 0 0 1.5mm; text-align: right; }}
.summary {{ width: 100%; border-collapse: collapse; margin: 4mm 0; table-layout: fixed; }}
.summary th {{ background: #10233F; color: #F2D99F; border: 1px solid #D8B45A; padding: 2mm; }}
.summary td {{ background: #F4E5BC; border: 1px solid #D8B45A; padding: 2mm; text-align: center; font-weight: bold; }}
table.report {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
.report th {{ background: #10233F; color: #F2D99F; border: 0.3pt solid #62748A; padding: 1.5mm 0.7mm; font-size: 7pt; }}
.report td {{ border: 0.3pt solid #C8D3DF; padding: 1.3mm 0.7mm; font-size: 7pt; text-align: right; vertical-align: middle; word-wrap: break-word; }}
.report tr:nth-child(even) td {{ background: #F3F6FA; }}
.report tr.friday td {{ background: #FFF2CC; font-weight: bold; }}
.report tfoot td {{ background: #D8B45A !important; font-weight: bold; text-align: center; }}
thead {{ display: table-header-group; }}
tfoot {{ display: table-footer-group; }}
tr {{ break-inside: avoid; page-break-inside: avoid; }}
.report th:nth-child(1) {{ width: 7%; }} .report th:nth-child(2) {{ width: 6%; }}
.report th:nth-child(3) {{ width: 7%; }} .report th:nth-child(4) {{ width: 8%; }}
.report th:nth-child(5) {{ width: 6%; }} .report th:nth-child(6), .report th:nth-child(7) {{ width: 5%; }}
.report th:nth-child(8), .report th:nth-child(9), .report th:nth-child(10) {{ width: 6%; }}
.report th:nth-child(11), .report th:nth-child(12), .report th:nth-child(13) {{ width: 7%; }}
.report th:nth-child(14) {{ width: 4%; }} .report th:nth-child(15) {{ width: 6%; }} .report th:nth-child(16) {{ width: 7%; }}
</style>
</head>
<body dir="rtl">
<h1>{cell(report.title)}</h1>
<h2>{cell(report.organization_name)}</h2>
<p>الفترة: {cell(report.start.isoformat())} إلى {cell(report.end.isoformat())}</p>
<p>تاريخ الإنشاء: {cell(report.generated_at)} &nbsp;&nbsp; العملة: {cell(report.currency)}</p>
<table class="summary" dir="rtl"><thead><tr>
<th>إجمالي المدة</th><th>الدقائق العادية</th><th>الدقائق الإضافية</th><th>قيمة العادي</th><th>قيمة الإضافي</th><th>الإجمالي المستحق</th>
</tr></thead><tbody><tr>
<td>{cell(str(totals.duration_minutes) + " دقيقة")}</td>
<td>{cell(str(totals.regular_minutes) + " دقيقة")}</td>
<td>{cell(str(totals.overtime_minutes) + " دقيقة")}</td>
<td>{cell(format_money(totals.regular_amount_cents, report.currency))}</td>
<td>{cell(format_money(totals.overtime_amount_cents, report.currency))}</td>
<td>{cell(format_money(totals.total_amount_cents, report.currency))}</td>
</tr></tbody></table>
<table class="report" dir="rtl">
<thead><tr>{header}</tr></thead>
<tbody>{''.join(body_rows)}</tbody>
{total_row}
</table>
</body>
</html>"""
