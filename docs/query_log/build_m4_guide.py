"""Builds docs/RegIntel_M4_Module_Guide.pdf from the M4 entries (Q13-Q17) plus the debrief section."""
import json
import pathlib
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (ListFlowable, ListItem, PageBreak, Paragraph, Preformatted,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

here = pathlib.Path(__file__).parent
entries = {e["id"]: e for e in json.loads((here / "entries.json").read_text(encoding="utf-8"))}
out = here.parent / "RegIntel_M4_Module_Guide.pdf"
ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontSize=16, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4,
                    textColor=colors.HexColor("#1f4e3d"))
P = ParagraphStyle("P", parent=ss["BodyText"], fontSize=9.5, leading=13.5)
C = ParagraphStyle("C", fontName="Courier", fontSize=7.4, leading=9.6,
                   backColor=colors.HexColor("#f4f4f4"), borderPadding=5)
cell = ParagraphStyle("cell", parent=P, fontSize=8.5, leading=11)


def table(rows):
    data = [[Paragraph(escape(c), cell) for c in r] for r in rows]
    n = len(rows[0])
    widths = [34 * mm, 140 * mm] if n == 2 else [24 * mm] + [150 * mm / (n - 1)] * (n - 1)
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#d9ead3")),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def render(story, blocks):
    pending = []

    def flush():
        if pending:
            story.append(ListFlowable([ListItem(Paragraph(escape(b), P)) for b in pending],
                                      bulletType="bullet", leftIndent=12))
            pending.clear()

    for kind, val in blocks:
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


debrief = [
    ["p", "Screen: Portfolio > Debrief tab. A plain-language review of one practice session, built only from numbers in your ledger."],
    ["h", "How it is built (guarded generation)"],
    ["b", "A fact pack is built from the ledger. Every number gets a citation ID (v1, v2 ...)."],
    ["b", "Groq or Gemini may reword it, or the deterministic template path runs. In the demo the LLM keys were blank, so the template produced the text (badge: Deterministic Template Engine, model deterministic-template-v1)."],
    ["b", "A deterministic validator rejects unknown citation IDs, numbers that do not match the pack, banned advice phrases, bullets over 350 characters, and glossary terms outside the approved list. If validation fails, the template output is used."],
    ["h", "What is on the screen"],
    ["t", [["Element", "Meaning"],
           ["Regenerate Debrief", "Builds a new debrief from the current ledger."],
           ["What was sent to the AI", "Shows the exact fact pack (no personal data)."],
           ["Beginner / Expert", "Changes the wording tier."],
           ["Simple / Detailed", "4 highlight cards versus all 7 sections."],
           ["Include my notes (anonymized)", "Optionally adds your private trade reasons to the pack, with personal details masked."],
           ["Plain-Language Overview", "Return 5.55%, ending equity 10,55,484.83 (v23); average cash 81.29% (v6)."],
           ["What Happened / What You Decided", "5 filled orders, fees 415.17; the reasons you recorded per BUY, horizon 'unspecified' because the field was blank."],
           ["Ideas to Explore", "Two fixed generic prompts, not advice and not personalised."],
           ["Recommended Learning Points", "Concepts from an approved glossary list, with Explain in Chat (M3 tutor) and Quick Definition."],
           ["Disclaimer", "Not investment advice; AI-generated notice always shown."],
           ["Past Session Debriefs", "Saved history with delete."]]],
    ["h", "Citation chips (v23, v6 ...)"],
    ["p", "Each chip is an ID into the fact pack, for example v23 = Total Return 5.55%. Previously the tooltip only showed the ID and the cursor was a question mark. Now hovering shows the label, value and source, inline and as a tooltip (DebriefPanel.tsx, describeCitation)."],
    ["h", "Learning points are now metric-driven"],
    ["p", "Before, the template always chose concentration-risk, turnover and drawdown. Now each candidate concept is scored against a threshold on the session's own metric and the top three are shown (debrief_service.py). Only approved glossary terms are used, each point cites a fact-pack value, and it falls back to the old three if fewer than two qualify. The thresholds are illustrative, tunable defaults, not validated."],
    ["t", [["Concept", "Metric", "Threshold"],
           ["Concentration risk", "Top position weight", "25%"],
           ["Turnover", "Turnover", "0.25"],
           ["Drawdown", "Max drawdown", "5%"],
           ["Cash allocation", "Average cash", "50%"],
           ["Transaction costs", "Fee drag", "0.5% of initial capital"],
           ["Volatility", "Annualized volatility", "30%"],
           ["Benchmark", "Excess return vs Nifty", "5 points"]]],
    ["h", "Likely examiner questions"],
    ["b", "Is it AI? In this run it was the template. With keys set an LLM may reword it, but only validator-passing text is shown."],
    ["b", "Are Ideas to Explore personalised? No, they are static text."],
]

changes = [
    ["p", "Code changes made while preparing these explanations. None are committed."],
    ["t", [["Area", "Change"],
           ["AttributionTab.tsx", "'Sum of stock contributions' card now shows the real sum of the holding rows (it used to be totalReturn + feeDrag, a back-solved figure that showed 5.59 instead of 5.50)."],
           ["attribution_service.py", "Portfolio-level beta is now computed from the daily equity curve against Nifty (it used to always return 'Not Available'). Needs at least 200 paired trading days. Not yet checked on the live page; a mostly-cash portfolio will show a small beta."],
           ["DebriefPanel.tsx", "Citation chips show label, value and source on hover."],
           ["debrief_service.py", "Learning points chosen by relevance to the session metrics."]]],
    ["p", "Note: the Q16 and Q17 text in Parts 4 and 5 was written before the first two fixes; where it says the card is back-solved or portfolio beta is unimplemented, those have since been changed as described here."],
    ["h", "Known limits to state honestly"],
    ["b", "A reconciliation residual of about 0.09 points between stock rows plus fees and the headline return is shown, not hidden."],
    ["b", "'Stock choices & timing' is a residual, not evidence of skill, on about five weeks of data."],
    ["b", "Ideas to Explore text is static."],
    ["b", "HHI includes cash and the label 'Alpha' is really excess return versus Nifty (cleanups offered, not applied)."],
]

parts = [("Part 1: Module 4 overview and every term", "Q13"), ("Part 2: Analytics tab", "Q14"),
         ("Part 3: Behaviour tab", "Q15"), ("Part 4: Attribution tab, top cards and holdings", "Q16"),
         ("Part 5: Attribution tab, market, benchmark and baselines", "Q17")]
story = [Paragraph("RegIntel Finance: Module 4 (Virtual Portfolio) Study Guide", H1),
         Paragraph("Everything explained about Module 4 for the examiner presentation, consolidated from the query log. "
                   "Group P45; Module 4: Artham Sinha.", P),
         Spacer(1, 4 * mm), Paragraph("Contents", H2)]
for t, _ in parts:
    story.append(Paragraph(t, P))
story += [Paragraph("Part 6: Session Debrief tab", P), Paragraph("Part 7: Changes made and known limits", P)]
for t, qid in parts:
    story.append(PageBreak())
    story.append(Paragraph(t, H1))
    story.append(Paragraph(f"<i>Question: {escape(entries[qid]['query'])}</i>", P))
    story.append(Spacer(1, 2 * mm))
    render(story, entries[qid]["blocks"])
story.append(PageBreak())
story.append(Paragraph("Part 6: Session Debrief tab", H1))
render(story, debrief)
story.append(PageBreak())
story.append(Paragraph("Part 7: Changes made and known limits", H1))
render(story, changes)
SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                  bottomMargin=16 * mm, title="RegIntel M4 Study Guide").build(story)
print(out)
