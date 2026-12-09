"""Builds docs/RegIntel_Query_Log.pdf from docs/query_log/entries.json.
Run: .venv/Scripts/python.exe docs/query_log/build_query_log.py
To log a new query, append an object to entries.json and re-run."""
import json
import pathlib
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (ListFlowable, ListItem, PageBreak, Paragraph,
                                Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle)

here = pathlib.Path(__file__).parent
entries = json.loads((here / "entries.json").read_text(encoding="utf-8"))
out = here.parent / "RegIntel_Query_Log.pdf"
ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=17, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4,
                    textColor=colors.HexColor("#1f4e3d"))
P = ParagraphStyle("P", parent=ss["BodyText"], fontSize=9.5, leading=13.5)
Q = ParagraphStyle("Q", parent=P, backColor=colors.HexColor("#f1f5ef"), borderPadding=6)
C = ParagraphStyle("C", fontName="Courier", fontSize=7.4, leading=9.6,
                   backColor=colors.HexColor("#f4f4f4"), borderPadding=5)
cell = ParagraphStyle("cell", parent=P, fontSize=8.5, leading=11)


def table(rows):
    data = [[Paragraph(escape(c), cell) for c in r] for r in rows]
    widths = [34 * mm, 140 * mm] if len(rows[0]) == 2 else [24 * mm] + [75 * mm] * (len(rows[0]) - 1)
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#d9ead3")),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


story = [Paragraph("RegIntel Finance: Query Log", H1),
         Paragraph("A running record of questions asked about the project, with the answers and "
                   "file locations. Regenerated from docs/query_log/entries.json.", P),
         Spacer(1, 4 * mm), Paragraph("Contents", H2)]
for e in entries:
    story.append(Paragraph(f"{e['id']} ({e['date']}): {escape(e['title'])}", P))

for e in entries:
    story.append(PageBreak())
    story.append(Paragraph(f"{e['id']}: {escape(e['title'])}", H1))
    story.append(Paragraph(f"<b>Date:</b> {e['date']}<br/><b>Asked:</b> {escape(e['query'])}", Q))
    pending = []

    def flush():
        if pending:
            story.append(ListFlowable([ListItem(Paragraph(escape(b), P)) for b in pending],
                                      bulletType="bullet", leftIndent=12))
            pending.clear()

    for kind, val in e["blocks"]:
        if kind != "b":
            flush()
        if kind == "h":
            story.append(Paragraph(escape(val), H2))
        elif kind == "p":
            story.append(Paragraph(escape(val), P))
            story.append(Spacer(1, 2 * mm))
        elif kind == "t":
            story.append(table(val))
            story.append(Spacer(1, 2 * mm))
        elif kind == "c":
            story.append(Preformatted(val, C))
            story.append(Spacer(1, 2 * mm))
        elif kind == "b":
            pending.append(val)
    flush()

SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                  topMargin=16 * mm, bottomMargin=16 * mm, title="RegIntel Finance Query Log").build(story)
print(out)
