"""Build the M1 relation gold set from the three RHPs' own text (no LLM involved).

Each row names a page; the quote is cut programmatically from that page's text (whitespace-normalised, via pypdf)
around the first occurrence of the subject name, so it is verbatim by construction. A team member must still open
each page and tick `verified_by` before scoring.

Usage: .venv/Scripts/python.exe eval/m1_real/build_gold.py
"""
import hashlib
import json
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
PDF = {
    "Waaree Energies Limited": "data/storage/raw/U29299MH1990PLC059468.pdf",
    "Premier Energies Limited": "data/storage/raw/U40106TG1995PLC019749.pdf",
    "Vikram Solar Limited": "data/storage/raw/U18100WB2005PLC106557.pdf",
}

# (company, relation, subject, object, page) — object None means the issuer itself.
ROWS = [
    # Waaree: promoters (p.26 summary), statutory auditors (p.110 changes in auditors), subsidiaries (pp.283-292)
    ("Waaree Energies Limited", "PROMOTER_OF", "Hitesh Chimanlal Doshi", None, 26),
    ("Waaree Energies Limited", "PROMOTER_OF", "Viren Chimanlal Doshi", None, 26),
    ("Waaree Energies Limited", "PROMOTER_OF", "Pankaj Chimanlal Doshi", None, 26),
    ("Waaree Energies Limited", "PROMOTER_OF", "Waaree Sustainable Finance Private Limited", None, 26),
    ("Waaree Energies Limited", "AUDITS", "S R B C & CO LLP", None, 110),
    ("Waaree Energies Limited", "AUDITS", "Shah Gupta & Co.", None, 110),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Clean Energy Solutions Private Limited", None, 283),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Power Private Limited", None, 284),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaneep Solar One Private Limited", None, 284),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Sangam Solar One Private Limited", None, 285),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Energy Storage Solutions Private Limited", None, 286),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Forever Energies Private Limited", None, 286),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Green Aluminium Private Limited", None, 287),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Rasila International Pte. Limited", None, 288),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Renewable Technologies Limited", None, 288),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Solar Americas Inc.", None, 289),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Indosolar Limited", None, 290),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waaree Energies Middle East FZE", None, 291),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Waasang Solar One Private Limited", None, 291),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Sunsational Solar Private Limited", None, 292),
    ("Waaree Energies Limited", "SUBSIDIARY_OF", "Sunsantional Energy Private Limited", None, 292),
    # Premier: promoters (p.27), auditors (p.115), subsidiaries (pp.296-306)
    ("Premier Energies Limited", "PROMOTER_OF", "Surender Pal Singh Saluja", None, 27),
    ("Premier Energies Limited", "PROMOTER_OF", "Chiranjeev Singh Saluja", None, 27),
    ("Premier Energies Limited", "AUDITS", "Deloitte Haskins & Sells", None, 115),
    ("Premier Energies Limited", "AUDITS", "Sharad & Associates", None, 115),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "Premier Energies Photovoltaic Private Limited", None, 296),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "Premier Energies International Private Limited", None, 298),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "Premier Energies Global Environment Private Limited", None, 300),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "Premier Solar Powertech Private Limited", None, 302),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "Premier Photovoltaic Gajwel Private Limited", None, 303),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "Premier Photovoltaic Zaheerabad Private Limited", None, 304),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "Premier Energies Photovoltaic LLC", None, 305),
    ("Premier Energies Limited", "SUBSIDIARY_OF", "IBD Solar Powertech Private Limited", None, 306),
    # Vikram: promoters (p.370), auditors (p.118), subsidiaries (pp.338-345)
    ("Vikram Solar Limited", "PROMOTER_OF", "Gyanesh Chaudhary", None, 370),
    ("Vikram Solar Limited", "PROMOTER_OF", "Vikram Capital Management Private Limited", None, 370),
    ("Vikram Solar Limited", "PROMOTER_OF", "Gyanesh Chaudhary Family Trust", None, 370),
    ("Vikram Solar Limited", "AUDITS", "G A R V & Associates", None, 118),
    ("Vikram Solar Limited", "AUDITS", "Kedia Singhania & Co.", None, 118),
    ("Vikram Solar Limited", "AUDITS", "Singhi & Co.", None, 118),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "VSL Powerhive Private Limited", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "VSL Green Power Private Limited", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "Vikram Solar Foundation", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "VSL Recycle Services Private Limited", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "Vikram Solar Pte. Ltd.", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "Vikram Solar US Inc.", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "Vikram Solar GmbH", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "Solarcode Vikram Management GmbH", None, 338),
    ("Vikram Solar Limited", "SUBSIDIARY_OF", "Solarcode Vikram Solarkraftwerk 1 GmbH", None, 338),
]


def main() -> None:
    readers = {c: PdfReader(str(ROOT / p)) for c, p in PDF.items()}
    out, problems = [], []
    for i, (company, rel, subj, obj, page) in enumerate(ROWS, 1):
        text = " ".join((readers[company].pages[page - 1].extract_text() or "").split())
        pos = text.find(subj)
        if pos < 0:
            problems.append(f"{company} p{page}: '{subj}' not found verbatim")
            quote = ""
        else:
            quote = text[max(0, pos - 80): pos + len(subj) + 120]
        out.append(dict(gold_id=f"g{i:02d}", company=company, relation=rel, subject=subj,
                        object=obj or company, page=page, pdf=PDF[company], quote=quote,
                        drafted_by="Claude (from RHP text, no LLM extraction output)", verified_by=""))
    path = ROOT / "eval" / "m1_real" / "gold_relations.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    print(len(out), "rows written;", "sha256", hashlib.sha256(path.read_bytes()).hexdigest())
    for p in problems:
        print("PROBLEM:", p)


main()
