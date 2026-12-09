"""Read-only check: does each fact's evidence quote appear in its source PDF?

Usage: python check_quotes.py <repo_root> <out_json> [--all]
Without --all, checks only facts not created by the annual-report importer.
"""
import json, re, sqlite3, sys, time
from pathlib import Path
from pypdf import PdfReader

root = Path(sys.argv[1]); out = Path(sys.argv[2]); check_all = "--all" in sys.argv
db = sqlite3.connect(f"file:{root/'data'/'regintel.db'}?mode=ro", uri=True)
rows = db.execute("""
select f.fact_id, f.relation_type, coalesce(r.model_id,'(seed)'), e.page, e.quote, v.storage_ref, d.title
from fact f left join extraction_run r on r.run_id=f.extraction_run_id
join fact_evidence fe on fe.fact_id=f.fact_id join evidence e on e.evidence_id=fe.evidence_id
join document_version v on v.version_id=e.version_id join document d on d.document_id=v.document_id
""").fetchall()
if not check_all:
    rows = [r for r in rows if r[2] != "annual_report_import"]

def pdf(ref):
    for base in (root/"data"/"storage", root/"data"):
        if (base/ref).exists(): return base/ref
    return None

norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
readers, pagecache, fulltext = {}, {}, {}

def page_text(ref, p):
    key = (ref, p)
    if key not in pagecache:
        if ref not in readers:
            readers[ref] = PdfReader(str(pdf(ref)))
        rd = readers[ref]
        pagecache[key] = norm(rd.pages[p - 1].extract_text()) if 1 <= p <= len(rd.pages) else ""
    return pagecache[key]

results = []
t0 = time.time()
for fid, rel, src, page, quote, ref, title in rows:
    q = norm(quote)
    status = "no_quote" if not q else "not_found"
    found_page = None
    if q and pdf(ref):
        probe = q[:60]  # leading 60 normalised chars, robust to line-wrap differences
        for p in [page, page - 1, page + 1, page - 2, page + 2]:
            if p and probe in page_text(ref, p):
                status, found_page = ("exact_page" if p == page else "near_page"), p
                break
    elif q:
        status = "pdf_missing"
    results.append(dict(fact_id=fid, relation=rel, source=src, page=page, found_page=found_page,
                        status=status, doc=title, pdf=ref, quote=quote))

# second pass: search the whole document for quotes not found near the cited page
for r in (results if "--full" in sys.argv else []):
    if r["status"] != "not_found":
        continue
    ref = r["pdf"]
    if ref not in fulltext:
        rd = readers.get(ref) or PdfReader(str(pdf(ref)))
        fulltext[ref] = [norm(pg.extract_text()) for pg in rd.pages]
    probe = norm(r["quote"])[:60]
    hits = [i + 1 for i, t in enumerate(fulltext[ref]) if probe in t]
    if hits:
        r["status"], r["found_page"] = "other_page", hits[0]

summary = {}
for r in results:
    summary.setdefault(r["source"], {}).setdefault(r["status"], 0)
    summary[r["source"]][r["status"]] += 1
out.write_text(json.dumps(dict(summary=summary, seconds=round(time.time() - t0), results=results), indent=1))
print(json.dumps(summary, indent=1))
