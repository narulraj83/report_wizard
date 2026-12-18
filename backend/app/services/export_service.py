"""Excel / PDF / CSV export.

Rows are streamed from the query engine in chunks (EXPORT_CHUNK_SIZE). Exports larger than the
chunk size are produced in a background thread; the client polls the export status and then
downloads the file.
"""
from __future__ import annotations

import csv
import logging
import re
import threading
import uuid
from datetime import date, datetime
from itertools import islice
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import CurrentUser
from app.models.report import ReportExport
from app.schemas.report_config import DisplayRow, ReportConfig, ResultColumn
from app.services.report_service import ExportPayload, log_execution, stream_report

log = logging.getLogger("clms.export")
FORMATS = {"xlsx": "Excel", "pdf": "PDF", "csv": "CSV"}
PDF_MAX_ROWS = 25000


def _safe_name(title: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", title).strip("_")[:60]
    return s or "report"


def _fmt_display(v: Any, col: ResultColumn | None) -> str:
    if v is None:
        return ""
    if col is not None and col.format in ("currency", "number") and isinstance(v, (int, float)):
        return f"{v:,.2f}"
    if col is not None and col.format == "hours" and isinstance(v, (int, float)):
        return f"{v:,.2f}"
    if col is not None and col.data_type == "date" and isinstance(v, str) and len(v) == 10:
        try:
            return date.fromisoformat(v).strftime("%d-%b-%Y")
        except ValueError:
            return v
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, int):
        return f"{v:,}" if col is not None and col.format == "integer" else str(v)
    return str(v)


def _group_label(d: DisplayRow, payload: ExportPayload) -> str:
    f = payload.module.fields.get(d.field or "")
    name = f.display_name if f else d.field
    val = d.value if d.value not in (None, "") else "(blank)"
    suffix = f"  ({d.count} records)" if d.count is not None else ""
    return f"{name}: {val}{suffix}" + ("  (continued)" if d.continued else "")


def _subtotal_label(d: DisplayRow) -> str:
    vals = [str(v) if v not in (None, "") else "(blank)" for v in (d.group or {}).values()]
    label = f"Subtotal - {vals[-1] if vals else ''}"
    return label + (f"  ({d.count} records)" if d.count is not None else "")


# --------------------------------------------------------------------------- Excel
def write_xlsx(payload: ExportPayload, path: Path, title: str, user: CurrentUser | None) -> int:
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Report")
    cols = payload.columns
    head = list(islice(payload.items, 300))  # sample rows for width optimisation

    widths = []
    for c in cols:
        w = max(len(c.label) + 2, 10)
        for d in head:
            if d.kind == "data" and d.row:
                w = max(w, min(len(_fmt_display(d.row.get(c.key), c)) + 2, 60))
        widths.append(w)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    try:
        ws.freeze_panes = "A7"
    except Exception:  # pragma: no cover
        pass

    def cell(value, **style):
        c = WriteOnlyCell(ws, value=value)
        for k, v in style.items():
            setattr(c, k, v)
        return c

    title_font = Font(bold=True, size=14, color="1F3864")
    ws.append([cell(title, font=title_font)])
    ws.append([cell(settings.COMPANY_NAME, font=Font(bold=True, color="444444"))])
    gen = f"Generated: {datetime.now():%d-%b-%Y %H:%M}" + (f"  by {user.full_name}" if user else "")
    ws.append([cell(gen, font=Font(italic=True, color="666666"))])
    filt = "; ".join(payload.applied_filters) or "None"
    ws.append([cell(f"Filters: {filt}", font=Font(color="666666"))])
    ws.append([cell(f"Total records: {payload.total_rows:,}", font=Font(color="666666"))])

    thin = Side(style="thin", color="B4C6E7")
    header_fill = PatternFill("solid", fgColor="1F3864")
    ws.append([cell(c.label, font=Font(bold=True, color="FFFFFF"), fill=header_fill,
                    alignment=Alignment(horizontal="center", vertical="center", wrap_text=True),
                    border=Border(bottom=thin)) for c in cols])

    group_fill = PatternFill("solid", fgColor="D9E1F2")
    sub_fill = PatternFill("solid", fgColor="EDF2F9")
    total_fill = PatternFill("solid", fgColor="FFF2CC")

    def value_cell(v, c: ResultColumn, **extra):
        style: dict[str, Any] = dict(extra)
        if c.data_type == "date" and isinstance(v, str) and len(v) == 10:
            try:
                v = date.fromisoformat(v)
                style["number_format"] = "DD-MMM-YYYY"
            except ValueError:
                pass
        elif c.data_type == "datetime" and isinstance(v, str):
            try:
                v = datetime.fromisoformat(v)
                style["number_format"] = "DD-MMM-YYYY HH:MM"
            except ValueError:
                pass
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            style["number_format"] = "#,##0.00" if c.format in ("currency", "number", "hours") or isinstance(v, float) else "#,##0"
        if c.align:
            style.setdefault("alignment", Alignment(horizontal=c.align))
        return cell(v, **style)

    count = 0

    def emit(d: DisplayRow):
        nonlocal count
        if d.kind == "header":
            indent = "    " * (d.level - 1)
            ws.append([cell(indent + _group_label(d, payload), font=Font(bold=True, color="1F3864"), fill=group_fill)]
                      + [cell(None, fill=group_fill) for _ in cols[1:]])
        elif d.kind == "subtotal":
            vals = d.values or {}
            row = []
            for i, c in enumerate(cols):
                if c.key in vals:
                    row.append(value_cell(vals[c.key], c, font=Font(bold=True, italic=True), fill=sub_fill))
                elif i == 0:
                    row.append(cell(_subtotal_label(d), font=Font(bold=True, italic=True), fill=sub_fill))
                else:
                    row.append(cell(None, fill=sub_fill))
            ws.append(row)
        else:
            count += 1
            ws.append([value_cell((d.row or {}).get(c.key), c) for c in cols])

    for d in head:
        emit(d)
    for d in payload.items:
        emit(d)

    gt = payload.grand_total
    if gt:
        bold = Font(bold=True)
        row = []
        for i, c in enumerate(cols):
            if c.key in gt and (c.key != "_rows" or c.kind == "aggregate"):
                row.append(value_cell(gt[c.key], c, font=bold, fill=total_fill, border=Border(top=Side(style="medium"))))
            elif i == 0:
                row.append(cell(f"Grand Total ({gt.get('_rows', count):,} records)", font=bold, fill=total_fill,
                                border=Border(top=Side(style="medium"))))
            else:
                row.append(cell(None, fill=total_fill, border=Border(top=Side(style="medium"))))
        ws.append(row)
    wb.save(path)
    return count


# --------------------------------------------------------------------------- CSV
def write_csv(payload: ExportPayload, path: Path, config: ReportConfig) -> int:
    cols = list(payload.columns)
    keys = [c.key for c in cols]
    # Grouped detail reports: include group fields so the CSV is self-describing
    lead = [g for g in config.group_by if g not in keys] if not payload.summary_mode else []
    count = 0
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, quoting=csv.QUOTE_MINIMAL)
        w.writerow([payload.module.fields[g].display_name for g in lead] + [c.label for c in cols])
        for d in payload.items:
            if d.kind != "data" or d.row is None:
                continue
            w.writerow([_csv_val(d.row.get(k)) for k in lead + keys])
            count += 1
    return count


def _csv_val(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return v


# --------------------------------------------------------------------------- PDF
class _NumberedCanvas(rl_canvas.Canvas):
    """Canvas that knows the total page count to print 'Page x of y'."""

    def __init__(self, *args, **kwargs):
        self._meta = kwargs.pop("meta", {})
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._draw_frame(total)
            super().showPage()
        super().save()

    def _draw_frame(self, total):
        w, h = self._pagesize
        self.setFont("Helvetica-Bold", 9)
        self.setFillColor(colors.HexColor("#1F3864"))
        self.drawString(12 * mm, h - 10 * mm, settings.COMPANY_NAME)
        self.setFont("Helvetica", 8)
        self.drawRightString(w - 12 * mm, h - 10 * mm, self._meta.get("title", ""))
        self.setStrokeColor(colors.HexColor("#B4C6E7"))
        self.line(12 * mm, h - 12 * mm, w - 12 * mm, h - 12 * mm)
        self.line(12 * mm, 11 * mm, w - 12 * mm, 11 * mm)
        self.setFillColor(colors.HexColor("#666666"))
        self.drawString(12 * mm, 7 * mm, self._meta.get("footer", ""))
        self.drawRightString(w - 12 * mm, 7 * mm, f"Page {self._pageNumber} of {total}")


def write_pdf(payload: ExportPayload, path: Path, title: str, user: CurrentUser | None, units_text: str = "") -> int:
    pagesize = landscape(A4)
    doc = SimpleDocTemplate(str(path), pagesize=pagesize, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=16 * mm, bottomMargin=15 * mm, title=title, author=settings.COMPANY_NAME)
    styles = getSampleStyleSheet()
    cell_style = ParagraphStyle("cell", parent=styles["Normal"], fontSize=7, leading=8.5)
    story: list = [
        Paragraph(f"<b>{_esc(title)}</b>", ParagraphStyle("t", parent=styles["Title"], fontSize=15, alignment=0,
                                                          textColor=colors.HexColor("#1F3864"))),
        Paragraph(f"{_esc(settings.COMPANY_NAME)}{(' - ' + _esc(units_text)) if units_text else ''}", styles["Normal"]),
        Paragraph(f"Generated {datetime.now():%d-%b-%Y %H:%M}" + (f" by {_esc(user.full_name)}" if user else "")
                  + f" &nbsp;|&nbsp; Records: {payload.total_rows:,}", styles["Normal"]),
        Paragraph("<b>Parameters / filters:</b> " + _esc("; ".join(payload.applied_filters) or "None"), styles["Normal"]),
        Spacer(1, 4 * mm),
    ]
    cols = payload.columns
    avail = pagesize[0] - 24 * mm
    raw_w = [max(c.width or 120, 60) for c in cols]
    scale = avail / sum(raw_w)
    col_w = [w * scale for w in raw_w]
    header = [Paragraph(f"<b>{_esc(c.label)}</b>", ParagraphStyle("h", parent=cell_style, textColor=colors.white))
              for c in cols]

    def as_cell(v, c):
        s = _fmt_display(v, c)
        return Paragraph(_esc(s), cell_style) if len(s) > 22 else s

    count = 0
    data: list = [header]
    styles_cmds: list = []

    def flush():
        nonlocal data, styles_cmds
        if len(data) <= 1:
            return
        t = Table(data, colWidths=col_w, repeatRows=1)
        base = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3864")),
            ("FONTSIZE", (0, 0), (-1, -1), 7),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#B4C6E7")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FC")]),
        ]
        for i, c in enumerate(cols):
            if c.align == "right":
                base.append(("ALIGN", (i, 1), (i, -1), "RIGHT"))
        t.setStyle(TableStyle(base + styles_cmds))
        story.append(t)
        data = [header]
        styles_cmds = []

    for d in payload.items:
        if count >= PDF_MAX_ROWS:
            story.append(Paragraph(f"<i>Output truncated at {PDF_MAX_ROWS:,} rows - use Excel or CSV for full data.</i>",
                                   styles["Normal"]))
            break
        r = len(data)
        if d.kind == "header":
            data.append([Paragraph(("&nbsp;" * 4 * (d.level - 1)) + "<b>" + _esc(_group_label(d, payload)) + "</b>", cell_style)]
                        + [""] * (len(cols) - 1))
            styles_cmds += [("SPAN", (0, r), (-1, r)), ("BACKGROUND", (0, r), (-1, r), colors.HexColor("#D9E1F2"))]
        elif d.kind == "subtotal":
            vals = d.values or {}
            row = [vals.get(c.key) for c in cols]
            data.append([(_subtotal_label(d) if i == 0 and cols[0].key not in vals else _fmt_display(v, cols[i]))
                         for i, v in enumerate(row)])
            styles_cmds += [("BACKGROUND", (0, r), (-1, r), colors.HexColor("#EDF2F9")),
                            ("FONTNAME", (0, r), (-1, r), "Helvetica-BoldOblique")]
        else:
            data.append([as_cell((d.row or {}).get(c.key), c) for c in cols])
            count += 1
        if len(data) >= 400:
            flush()
    gt = payload.grand_total
    if gt:
        r = len(data)
        data.append([(_fmt_display(gt.get(c.key), c) if c.key in gt and (c.key != "_rows" or c.kind == "aggregate") else
                      (f"Grand Total ({gt.get('_rows', count):,} records)" if i == 0 else "")) for i, c in enumerate(cols)])
        styles_cmds += [("BACKGROUND", (0, r), (-1, r), colors.HexColor("#FFF2CC")),
                        ("FONTNAME", (0, r), (-1, r), "Helvetica-Bold")]
    flush()
    if count == 0 and not gt:
        story.append(Paragraph("No records match the report criteria.", styles["Normal"]))
    meta = {"title": title, "footer": f"CLMS Dynamic Report Wizard - {datetime.now():%d-%b-%Y %H:%M}"}
    doc.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, meta=meta, **k))
    return count


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------------------- orchestration
def generate_file(db: Session, config: ReportConfig, user: CurrentUser | None, fmt: str, params: dict | None,
                  *, title: str, report_id: int | None = None, path: Path | None = None) -> tuple[Path, int]:
    fmt = fmt.lower()
    if fmt not in FORMATS:
        raise ValueError(f"Unsupported export format '{fmt}'")
    payload = stream_report(db, config, user, params=params, chunk_size=settings.EXPORT_CHUNK_SIZE)
    path = path or settings.export_dir / f"{_safe_name(title)}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.{fmt}"
    if fmt == "xlsx":
        rows = write_xlsx(payload, path, title, user)
    elif fmt == "csv":
        rows = write_csv(payload, path, config)
    else:
        units_text = ""
        if user and user.unit_ids is not None:
            from app.models.clms import Unit

            units_text = ", ".join(u.name for u in db.query(Unit).filter(Unit.id.in_(user.unit_ids)).all())
        rows = write_pdf(payload, path, title, user, units_text)
    return path, rows


def _run_export(export_id: str, config: ReportConfig, user: CurrentUser, fmt: str, params: dict, title: str,
                report_id: int | None) -> None:
    db = SessionLocal()
    started = datetime.now()
    exp = db.get(ReportExport, export_id)
    report = None
    try:
        from app.models.report import ReportMaster

        report = db.get(ReportMaster, report_id) if report_id else None
        exp.status = "RUNNING"
        db.commit()
        path, rows = generate_file(db, config, user, fmt, params, title=title, report_id=report_id)
        exp.status, exp.file_path, exp.file_name, exp.row_count = "COMPLETED", str(path), path.name, rows
        exp.completed_at = datetime.now()
        db.commit()
        log_execution(db, user_id=user.id, execution_type="EXPORT", status="SUCCESS", report=report, config=config,
                      row_count=rows, duration_ms=int((datetime.now() - started).total_seconds() * 1000),
                      export_format=fmt, started_at=started)
    except Exception as exc:  # noqa: BLE001
        log.exception("Export %s failed", export_id)
        db.rollback()
        exp = db.get(ReportExport, export_id)
        exp.status, exp.error_message, exp.completed_at = "FAILED", str(exc)[:1000], datetime.now()
        db.commit()
        log_execution(db, user_id=user.id, execution_type="EXPORT", status="FAILED", report=report, config=config,
                      error=str(exc), export_format=fmt, started_at=started)
    finally:
        db.close()


def create_export(db: Session, config: ReportConfig, user: CurrentUser, fmt: str, params: dict | None, *,
                  title: str, report_id: int | None, total_rows: int, background: bool | None = None) -> ReportExport:
    fmt = fmt.lower()
    if fmt not in FORMATS:
        raise ValueError(f"Unsupported export format '{fmt}'")
    exp = ReportExport(id=str(uuid.uuid4()), report_id=report_id, user_id=user.id, export_format=fmt,
                       status="PENDING", created_by=user.id)
    db.add(exp)
    db.commit()
    run_bg = background if background is not None else total_rows > settings.EXPORT_CHUNK_SIZE
    args = (exp.id, config, user, fmt, params or {}, title, report_id)
    if run_bg:
        threading.Thread(target=_run_export, args=args, daemon=True, name=f"export-{exp.id[:8]}").start()
    else:
        _run_export(*args)
        db.refresh(exp)
    return exp
