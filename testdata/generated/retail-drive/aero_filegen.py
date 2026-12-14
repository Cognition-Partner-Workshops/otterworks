"""Deterministic fictional engine manufacturing and services documents for the concept-demo drive."""
from __future__ import annotations

import csv
import html
import io
import json
import random
import re
import zipfile
from datetime import datetime, timedelta, timezone

from docx import Document
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from aero_taxonomy import ENGINES, OPERATORS, PROGRAMS, REGIONS

MIME = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "csv": "text/csv",
    "md": "text/markdown",
    "json": "application/json",
    "png": "image/png",
}

BRAND = "GE Aerospace Document Center"
FOOTER = f"{BRAND} · Concept demo · Fictional data"
_FIXED_TIME = datetime(2024, 1, 1, tzinfo=timezone.utc)
_FIXED_NAIVE_TIME = datetime(2024, 1, 1)


def _rng(name: str, seed: int) -> random.Random:
    return random.Random(f"{seed}:{name}")


def _pick(name: str, values: list[str], r: random.Random) -> str:
    return next((value for value in values if value in name), r.choice(values))


def _facts(name: str, r: random.Random) -> dict[str, object]:
    engine_match = re.search(r"ESN-\d{4}-\d{6}", name)
    return {
        "operator": _pick(name, OPERATORS, r),
        "engine": engine_match.group(0) if engine_match else r.choice(ENGINES),
        "program": _pick(name, PROGRAMS, r),
        "region": _pick(name, REGIONS, r),
        "flight_hours": round(r.uniform(1_800, 42_500), 1),
        "cycles": r.randint(900, 21_000),
        "egt_margin": round(r.uniform(18, 96), 1),
        "llp_remaining": round(r.uniform(14, 88), 1),
        "workscope_level": r.randint(1, 5),
        "reliability_index": round(r.uniform(1.08, 1.72), 2),
    }


def _name_year(name: str) -> int:
    years = re.findall(r"(?<!ESN-)\b(20\d\d)\b", name)
    return int(years[-1]) if years else 2025


def _transactions(
    r: random.Random, count: int = 12, start_year: int = 2025
) -> list[dict[str, object]]:
    descriptions = [
        "Borescope inspection — fictional",
        "Line maintenance check — demo record",
        "Fan blade lubrication",
        "Oil sample analysis",
        "Engine wash",
        "Module swap — demo",
    ]
    hours = round(r.uniform(2_200, 24_000), 1)
    rows = []
    for i in range(count):
        added = round(r.uniform(40, 420), 1)
        hours = round(hours + added, 1)
        rows.append({
            "date": (datetime(start_year, 1, 1) + timedelta(days=i * 17)).date().isoformat(),
            "reference": f"WO-DEMO-{i + 1:03d}",
            "description": r.choice(descriptions),
            "hours_since_last": added,
            "total_flight_hours": hours,
        })
    return rows


def _normalize_office(data: bytes) -> bytes:
    """Fix ZIP member timestamps so office files have reproducible bytes."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with src, zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as dst:
        for info in src.infolist():
            normalized = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
            normalized.compress_type = zipfile.ZIP_DEFLATED
            normalized.external_attr = info.external_attr
            normalized.create_system = info.create_system
            normalized.flag_bits = info.flag_bits
            dst.writestr(normalized, src.read(info.filename), compress_type=zipfile.ZIP_DEFLATED,
                         compresslevel=9)
    return out.getvalue()


def _xlsx(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    wb = Workbook()
    wb.properties.title = name
    wb.properties.creator = "Document Center Demo"
    wb.properties.created = _FIXED_NAIVE_TIME
    wb.properties.modified = _FIXED_NAIVE_TIME
    ws = wb.active
    ws.title = "Engine Status"
    ws.append(["Metric", "Value", "Units / Notes"])
    for label, value, note in [
        ("Fictional operator", facts["operator"], "Synthetic entity"),
        ("Engine serial number", facts["engine"], "Fictional tracking key"),
        ("Engine program", facts["program"], "Concept-demo program"),
        ("Time since new", facts["flight_hours"], "Flight hours"),
        ("Cycles since new", facts["cycles"], "Cycles"),
        ("EGT margin", facts["egt_margin"], "Degrees C"),
        ("Life-limited parts remaining", facts["llp_remaining"], "Percent"),
        ("Workscope level", facts["workscope_level"], "1 = light, 5 = full overhaul"),
        ("Reliability index", facts["reliability_index"], "Illustrative ratio"),
    ]:
        ws.append([label, value, note])
    activity = wb.create_sheet("Maintenance Activity")
    activity.append(["Date", "Work Order", "Description", "Hours Since Last", "Total Flight Hours"])
    for tx in _transactions(r, 10, start_year=_name_year(name)):
        activity.append(list(tx.values()))
    for sheet in wb.worksheets:
        sheet.freeze_panes = "A2"
        sheet.column_dimensions["A"].width = 29
        sheet.column_dimensions["B"].width = 34
        sheet.column_dimensions["C"].width = 33
    buf = io.BytesIO()
    wb.save(buf)
    return _normalize_office(buf.getvalue())


def _docx(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    doc = Document()
    doc.core_properties.title = name
    doc.core_properties.author = "Document Center Demo"
    doc.core_properties.last_modified_by = ""
    doc.core_properties.created = _FIXED_TIME
    doc.core_properties.modified = _FIXED_TIME
    doc.add_heading(name, level=0)
    doc.add_paragraph(
        f"Fictional concept-demo document for {BRAND}. "
        "All parties and figures in this file are synthetic."
    )
    doc.add_heading("Review Summary", level=1)
    doc.add_paragraph(
        f"{facts['operator']} operates {facts['engine']} on the "
        f"{facts['program']} program. The illustrative time since new is "
        f"{facts['flight_hours']:,.1f} flight hours over {facts['cycles']:,} cycles."
    )
    table = doc.add_table(rows=0, cols=2)
    table.style = "Light Shading Accent 1"
    for label, value in [
        ("Region", facts["region"]),
        ("EGT margin", f"{facts['egt_margin']} C"),
        ("Life-limited parts remaining", f"{facts['llp_remaining']}%"),
        ("Workscope level", facts["workscope_level"]),
        ("Reliability index", facts["reliability_index"]),
    ]:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = str(value)
    doc.add_heading("Controls and Next Steps", level=1)
    for item in [
        "Confirm the synthetic build record packet and supporting checklist are complete.",
        "Record the workscope rationale and route findings through the documented review path.",
        "Reconcile the illustrative figures before any training or presentation use.",
    ]:
        doc.add_paragraph(item, style="List Bullet")
    footer = doc.sections[0].footer.paragraphs[0]
    footer.alignment = 1
    footer.add_run(FOOTER)
    buf = io.BytesIO()
    doc.save(buf)
    return _normalize_office(buf.getvalue())


def _pptx(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    prs = Presentation()
    prs.core_properties.title = name
    prs.core_properties.author = "Document Center Demo"
    prs.core_properties.last_modified_by = ""
    prs.core_properties.created = _FIXED_TIME
    prs.core_properties.modified = _FIXED_TIME
    title = prs.slides.add_slide(prs.slide_layouts[0])
    title.shapes.title.text = name
    title.placeholders[1].text = f"{BRAND} · Concept demo"
    summary = prs.slides.add_slide(prs.slide_layouts[1])
    summary.shapes.title.text = "Illustrative Fleet Snapshot"
    frame = summary.placeholders[1].text_frame
    frame.text = f"Fictional operator: {facts['operator']}"
    for line in [
        f"Program: {facts['program']} · Region: {facts['region']}",
        f"Flight hours: {facts['flight_hours']:,.1f} · Cycles: {facts['cycles']:,}",
        f"EGT margin: {facts['egt_margin']} C · LLP remaining: {facts['llp_remaining']}%",
    ]:
        frame.add_paragraph().text = line
    controls = prs.slides.add_slide(prs.slide_layouts[1])
    controls.shapes.title.text = "Review Controls"
    notes = controls.placeholders[1].text_frame
    notes.text = "All records are synthetic and intended for a concept demo."
    for line in [
        "Validate the build record packet and release checklist.",
        "Document workscope rationale and finding disposition.",
        "Review quarterly reliability and non-conformance indicators.",
    ]:
        notes.add_paragraph().text = line
    buf = io.BytesIO()
    prs.save(buf)
    return _normalize_office(buf.getvalue())


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#525f70"))
    canvas.drawCentredString(LETTER[0] / 2, 0.38 * inch, FOOTER)
    canvas.restoreState()


def _invariant_canvas(*args, **kwargs):
    kwargs["invariant"] = 1
    return pdfcanvas.Canvas(*args, **kwargs)


def _pdf(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="CenterNote", parent=styles["Normal"], alignment=TA_CENTER))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, title=name,
                            rightMargin=0.65 * inch, leftMargin=0.65 * inch,
                            topMargin=0.7 * inch, bottomMargin=0.7 * inch)
    rows = [
        ["Review field", "Illustrative value"],
        ["Fictional operator", str(facts["operator"])],
        ["Engine serial number", str(facts["engine"])],
        ["Program / region", f"{facts['program']} / {facts['region']}"],
        ["Flight hours / cycles", f"{facts['flight_hours']:,.1f} / {facts['cycles']:,}"],
        ["EGT margin / LLP remaining", f"{facts['egt_margin']} C / {facts['llp_remaining']}%"],
        ["Workscope / reliability", f"{facts['workscope_level']} / {facts['reliability_index']}"],
    ]
    table = Table(rows, colWidths=[1.65 * inch, 4.8 * inch], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#00003d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#aeb8c6")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#f1f4f8")]),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story = [
        Paragraph(html.escape(name), styles["Title"]),
        Paragraph(FOOTER,
                  styles["CenterNote"]),
        Spacer(1, 0.18 * inch),
        Paragraph("Engine and service review", styles["Heading2"]),
        Paragraph(
            f"This synthetic review covers {html.escape(str(facts['operator']))} and "
            f"{html.escape(str(facts['engine']))}. Values are illustrative and contain "
            "no real operator or engine data.",
            styles["BodyText"],
        ),
        Spacer(1, 0.12 * inch),
        table,
        Spacer(1, 0.18 * inch),
        Paragraph("Control checklist", styles["Heading2"]),
        Paragraph(
            "• Confirm build record evidence and authorized release review.<br/>"
            "• Record workscope rationale, EGT margin and life-limited parts checks.<br/>"
            "• Escalate findings through the approved quality workflow.",
            styles["BodyText"],
        ),
    ]
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer,
              canvasmaker=_invariant_canvas)
    return buf.getvalue()


def _csv(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["date", "work_order", "fictional_operator", "program",
                     "description", "hours_since_last", "total_flight_hours"])
    for tx in _transactions(r, start_year=_name_year(name)):
        writer.writerow([
            tx["date"], tx["reference"], facts["operator"], facts["program"],
            tx["description"], f"{tx['hours_since_last']:.1f}", f"{tx['total_flight_hours']:.1f}",
        ])
    return buf.getvalue().encode("utf-8")


def _md(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    lines = [
        f"# {name}",
        "",
        f"> {BRAND} concept demo — all figures and entities are fictional.",
        "",
        "## Review summary",
        f"- Fictional operator: {facts['operator']}",
        f"- Engine serial number: {facts['engine']}",
        f"- Program: {facts['program']} ({facts['region']})",
        f"- Illustrative time since new: {facts['flight_hours']:,.1f} flight hours",
        f"- Cycles since new: {facts['cycles']:,}",
        "",
        "## Engine health and quality controls",
        f"- EGT margin: {facts['egt_margin']} C",
        f"- Life-limited parts remaining: {facts['llp_remaining']}%",
        f"- Workscope level: {facts['workscope_level']} (illustrative 1–5 scale)",
        f"- Reliability index: {facts['reliability_index']}",
        "- Verify source records, document exceptions, and retain the review evidence.",
        "",
        "## Synthetic activity sample",
        "| Date | Work order | Description | Hours since last |",
        "|---|---|---|---:|",
    ]
    for tx in _transactions(r, 4, start_year=_name_year(name)):
        lines.append(
            f"| {tx['date']} | {tx['reference']} | {tx['description']} | "
            f"{tx['hours_since_last']:.1f} |"
        )
    return ("\n".join(lines) + "\n").encode("utf-8")


def _json(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    obj = {
        "title": name,
        "organization": BRAND,
        "classification": "concept-demo fictional data",
        "operator": facts["operator"],
        "engine_serial_number": facts["engine"],
        "program": facts["program"],
        "region": facts["region"],
        "flight_hours": facts["flight_hours"],
        "cycles": facts["cycles"],
        "egt_margin_c": facts["egt_margin"],
        "llp_remaining_pct": facts["llp_remaining"],
        "workscope_level": facts["workscope_level"],
        "reliability_index": facts["reliability_index"],
        "maintenance_events": _transactions(r, 8, start_year=_name_year(name)),
    }
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _png(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    values = [round(r.uniform(0.75, 1.35) * facts["reliability_index"], 3) for _ in range(8)]
    figure = Figure(figsize=(7, 4), dpi=100)
    FigureCanvasAgg(figure)
    ax = figure.add_subplot(111)
    ax.plot(range(8), values, color="#00003d", marker="o", linewidth=2)
    y = _name_year(name)
    ax.set_xticks(
        range(8),
        [f"{yy} {q}" for yy in (y, y + 1) for q in ("Q1", "Q2", "Q3", "Q4")],
        rotation=35,
    )
    ax.axhline(1.0, color="#4181ff", linestyle="--", linewidth=1, label="Illustrative threshold")
    ax.set_title(name, color="#00003d")
    ax.set_ylabel("Illustrative ratio / index")
    ax.set_xlabel("Quarter")
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8)
    figure.tight_layout()
    buf = io.BytesIO()
    figure.savefig(buf, format="png", dpi=100, metadata={"Software": "Document Center Demo"})
    figure.clear()
    return buf.getvalue()


_BUILDERS = {
    "xlsx": _xlsx,
    "docx": _docx,
    "pptx": _pptx,
    "pdf": _pdf,
    "csv": _csv,
    "md": _md,
    "json": _json,
    "png": _png,
}


def build(ext: str, name: str, seed: int, kind: str | None = None) -> tuple[bytes, str]:
    """Return deterministic ``(bytes, mime_type)`` for a supported file type."""
    ext = ext.lower().lstrip(".")
    if ext not in _BUILDERS:
        raise ValueError(f"unsupported document type: {ext}")
    if kind not in (None, "chart"):
        raise ValueError(f"unsupported document kind: {kind}")
    if kind == "chart" and ext != "png":
        raise ValueError("chart kind is supported only for png files")
    return _BUILDERS[ext](name, _rng(name, seed)), MIME[ext]
