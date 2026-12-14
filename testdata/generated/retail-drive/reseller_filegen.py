"""Deterministic fictional technology-solutions documents for the concept-demo drive."""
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

from reseller_taxonomy import CLIENTS, QUOTES, MONTHS, PRODUCTS, REGIONS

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

FOOTER = "CDW Document Center · Concept demo · Fictional data"
_FIXED_TIME = datetime(2024, 1, 1, tzinfo=timezone.utc)
_FIXED_NAIVE_TIME = datetime(2024, 1, 1)


def _rng(name: str, seed: int) -> random.Random:
    return random.Random(f"{seed}:{name}")


def _pick(name: str, values: list[str], r: random.Random) -> str:
    return next((value for value in values if value in name), r.choice(values))


def _facts(name: str, r: random.Random) -> dict[str, object]:
    quote_match = re.search(r"QT-\d{4}-\d{6}", name)
    return {
        "client": _pick(name, CLIENTS, r),
        "quote": quote_match.group(0) if quote_match else r.choice(QUOTES),
        "product": _pick(name, PRODUCTS, r),
        "region": _pick(name, REGIONS, r),
        "contract_value": round(r.uniform(18_000, 1_250_000), 2),
        "margin": round(r.uniform(3.25, 11.75), 3),
        "discount": round(r.uniform(42, 88), 1),
        "attach_rate": round(r.uniform(14, 43), 1),
        "risk_band": r.randint(1, 5),
        "book_to_bill": round(r.uniform(1.08, 1.72), 2),
    }


def _name_year(name: str) -> int:
    years = re.findall(r"(?<!QT-)\b(20\d\d)\b", name)
    return int(years[-1]) if years else 2025


def _transactions(
    r: random.Random, count: int = 12, start_year: int = 2025
) -> list[dict[str, object]]:
    descriptions = [
        "Hardware order — fictional",
        "Invoice payment — demo record",
        "Managed services fee",
        "Partner rebate credit",
        "Software renewal",
        "Configuration services — demo",
    ]
    balance = round(r.uniform(22_000, 240_000), 2)
    rows = []
    for i in range(count):
        amount = round(r.uniform(-18_000, 34_000), 2)
        balance = round(balance + amount, 2)
        rows.append({
            "date": (datetime(start_year, 1, 1) + timedelta(days=i * 17)).date().isoformat(),
            "reference": f"ORD-DEMO-{i + 1:03d}",
            "description": r.choice(descriptions),
            "amount_usd": amount,
            "balance_usd": balance,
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
    ws.title = "Deal Summary"
    ws.append(["Metric", "Value", "Units / Notes"])
    for label, value, note in [
        ("Fictional customer", facts["client"], "Synthetic entity"),
        ("Quote ID", facts["quote"], "Fictional tracking key"),
        ("Product", facts["product"], "Solution category"),
        ("Contract value", facts["contract_value"], "USD"),
        ("Gross margin", facts["margin"], "Percent"),
        ("Discount off list", facts["discount"], "Percent"),
        ("Services attach rate", facts["attach_rate"], "Percent"),
        ("Delivery risk band", facts["risk_band"], "1 = low, 5 = elevated"),
        ("Book-to-bill ratio", facts["book_to_bill"], "Illustrative ratio"),
    ]:
        ws.append([label, value, note])
    activity = wb.create_sheet("Order Activity")
    activity.append(["Date", "Reference", "Description", "Amount USD", "Balance USD"])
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
        "Fictional concept-demo document for CDW Document Center. "
        "All parties and figures in this file are synthetic."
    )
    doc.add_heading("Review Summary", level=1)
    doc.add_paragraph(
        f"{facts['client']} is associated with {facts['quote']} for the "
        f"{facts['product']} solution. The illustrative contract value is "
        f"${facts['contract_value']:,.2f} at {facts['margin']:.3f}%."
    )
    table = doc.add_table(rows=0, cols=2)
    table.style = "Light Shading Accent 1"
    for label, value in [
        ("Region", facts["region"]),
        ("Discount off list", f"{facts['discount']}%"),
        ("Services attach rate", f"{facts['attach_rate']}%"),
        ("Delivery risk band", facts["risk_band"]),
        ("Book-to-bill ratio", facts["book_to_bill"]),
    ]:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = str(value)
    doc.add_heading("Controls and Next Steps", level=1)
    for item in [
        "Confirm the synthetic quote packet and supporting checklist are complete.",
        "Record the pricing rationale and route exceptions through the documented review path.",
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
    title.placeholders[1].text = "CDW Document Center · Concept demo"
    summary = prs.slides.add_slide(prs.slide_layouts[1])
    summary.shapes.title.text = "Illustrative Deal Snapshot"
    frame = summary.placeholders[1].text_frame
    frame.text = f"Fictional customer: {facts['client']}"
    for line in [
        f"Solution: {facts['product']} · Region: {facts['region']}",
        f"Contract value: ${facts['contract_value']:,.2f} · Margin: {facts['margin']:.3f}%",
        f"Discount: {facts['discount']}% · Services attach: {facts['attach_rate']}%",
    ]:
        frame.add_paragraph().text = line
    controls = prs.slides.add_slide(prs.slide_layouts[1])
    controls.shapes.title.text = "Review Controls"
    notes = controls.placeholders[1].text_frame
    notes.text = "All records are synthetic and intended for a concept demo."
    for line in [
        "Validate the quote packet and bill of materials.",
        "Document approval rationale and exception handling.",
        "Review quarterly delivery risk and bookings indicators.",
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
        ["Fictional customer", str(facts["client"])],
        ["Quote ID", str(facts["quote"])],
        ["Solution / region", f"{facts['product']} / {facts['region']}"],
        ["Contract value / margin", f"${facts['contract_value']:,.2f} / {facts['margin']:.3f}%"],
        ["Discount / services attach", f"{facts['discount']}% / {facts['attach_rate']}%"],
        ["Risk band / book-to-bill", f"{facts['risk_band']} / {facts['book_to_bill']}"],
    ]
    table = Table(rows, colWidths=[1.65 * inch, 4.8 * inch], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#150404")),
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
        Paragraph("CDW Document Center · Concept demo · Fictional data",
                  styles["CenterNote"]),
        Spacer(1, 0.18 * inch),
        Paragraph("Deal and account review", styles["Heading2"]),
        Paragraph(
            f"This synthetic review covers {html.escape(str(facts['client']))} and "
            f"{html.escape(str(facts['quote']))}. Values are illustrative and contain "
            "no real customer or order data.",
            styles["BodyText"],
        ),
        Spacer(1, 0.12 * inch),
        table,
        Spacer(1, 0.18 * inch),
        Paragraph("Control checklist", styles["Heading2"]),
        Paragraph(
            "• Confirm contract terms and bill-of-materials review.<br/>"
            "• Record pricing rationale, discount and margin checks.<br/>"
            "• Escalate exceptions through the approved deal desk workflow.",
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
    writer.writerow(["date", "order_ref", "fictional_customer", "product",
                     "description", "amount_usd", "balance_usd"])
    for tx in _transactions(r, start_year=_name_year(name)):
        writer.writerow([
            tx["date"], tx["reference"], facts["client"], facts["product"],
            tx["description"], f"{tx['amount_usd']:.2f}", f"{tx['balance_usd']:.2f}",
        ])
    return buf.getvalue().encode("utf-8")


def _md(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    lines = [
        f"# {name}",
        "",
        "> CDW Document Center concept demo — all figures and entities are fictional.",
        "",
        "## Review summary",
        f"- Fictional customer: {facts['client']}",
        f"- Quote reference: {facts['quote']}",
        f"- Solution: {facts['product']} ({facts['region']})",
        f"- Illustrative contract value: ${facts['contract_value']:,.2f}",
        f"- Gross margin: {facts['margin']:.3f}%",
        "",
        "## Pricing and delivery controls",
        f"- Discount off list: {facts['discount']}%",
        f"- Services attach rate: {facts['attach_rate']}%",
        f"- Delivery risk band: {facts['risk_band']} (illustrative 1–5 scale)",
        f"- Book-to-bill ratio: {facts['book_to_bill']}",
        "- Verify source records, document exceptions, and retain the review evidence.",
        "",
        "## Synthetic activity sample",
        "| Date | Reference | Description | Amount USD |",
        "|---|---|---|---:|",
    ]
    for tx in _transactions(r, 4, start_year=_name_year(name)):
        lines.append(
            f"| {tx['date']} | {tx['reference']} | {tx['description']} | "
            f"{tx['amount_usd']:.2f} |"
        )
    return ("\n".join(lines) + "\n").encode("utf-8")


def _json(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    obj = {
        "title": name,
        "organization": "CDW Document Center",
        "classification": "concept-demo fictional data",
        "client": facts["client"],
        "quote_id": facts["quote"],
        "product": facts["product"],
        "region": facts["region"],
        "contract_value_usd": facts["contract_value"],
        "gross_margin_pct": facts["margin"],
        "discount_pct": facts["discount"],
        "services_attach_pct": facts["attach_rate"],
        "delivery_risk_band": facts["risk_band"],
        "book_to_bill_ratio": facts["book_to_bill"],
        "orders": _transactions(r, 8, start_year=_name_year(name)),
    }
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _png(name: str, r: random.Random) -> bytes:
    facts = _facts(name, r)
    values = [round(r.uniform(0.75, 1.35) * facts["book_to_bill"], 3) for _ in range(8)]
    figure = Figure(figsize=(7, 4), dpi=100)
    FigureCanvasAgg(figure)
    ax = figure.add_subplot(111)
    ax.plot(range(8), values, color="#150404", marker="o", linewidth=2)
    y = _name_year(name)
    ax.set_xticks(
        range(8),
        [f"{yy} {q}" for yy in (y, y + 1) for q in ("Q1", "Q2", "Q3", "Q4")],
        rotation=35,
    )
    ax.axhline(1.0, color="#cc0000", linestyle="--", linewidth=1, label="Illustrative threshold")
    ax.set_title(name, color="#150404")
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
