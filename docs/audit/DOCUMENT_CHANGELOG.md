# Document Changelog: Paper and Report Revision (1 December 2026)

- **Inputs:** `docs/audit/AUDIT.md` (findings 1–19).
- **Previous versions kept as** `docs/paper/*_v1.docx` / `*_v1.pdf`.
- **Builders:** `docs/paper/build/`.
- **Not changed:** the repo docs listed in AUDIT.md, and the administrative placeholders (PRNs, venue, plagiarism report, learning outcomes). The end-term deck was revised afterwards (see the deck section below).

## Applies to both the IEEE paper and the project report

| Topic | Before | After | Audit finding |
|---|---|---|---|
| **M1 extraction results** | Held-out precision 61.9%→93.75%, false-accept rate 38.1%→6.25%, F1, results table and figure | Withdrawn and explained. The prepared real evaluation is described instead (3 RHPs, 5,493 chunks, 760 in scope, 48-relation gold set, protocol locked by hash) and marked pending. | 1, 3, 17 |
| **Statistical tests** | Wilson intervals, Fisher p = 0.050 / 1e-4 | Removed | 1 |
| **"Order of magnitude"** | Claimed for false accepts | Removed | 1 |
| **Where facts come from** | Implied LLM + validator for all facts | 379 of 506 facts come from the page-verified annual-report importer. 127 are curated relations, of which 45 have paraphrased quotes. The LLM proposes corporate relations only. | 2, 16 |
| **Extraction sources** | "Pattern rules and a schema-constrained LLM" | LLM relation candidates plus a verbatim-quote guard. Rules only support mention detection. | 3 |
| **Parser** | Docling | pdfplumber, with Tesseract/RapidOCR for scanned pages. Docling is now cited only as related work. Pipeline figure relabelled. | new (code check) |
| **M3 tutor** | 100% numeric faithfulness, 100% definition and formula exactness, 2.4%→0% unsupported claims | Measured results only: 36/36 redirects, 0 banned phrases, 64 template answers and 36 redirects with 0 model calls, latency. Described as a routing and template test. | 4, 5 |
| **M4 debrief** | "20 debriefs 100% faithful"; LLM about 850 ms; template about 200× faster | 20 template debriefs pass the validator and an injected invented figure is rejected. Live-model latency and faithfulness are stated as not measured. The 4.2 ms template figure is kept. | 6 |
| **Replay look-ahead** | "Prevents look-ahead bias" / "look-ahead-safe replay"; TC7 Pass | Describes which services apply the clock and which do not (analytics, behaviour, order dates). TC7 narrowed, with a footnote. | 7 |
| **Retrieval and parsing performance** | "Under 15 ms for 20,000 chunks" and 0.22 s/page presented as measured | 0.22 s/page on a 2-page sample. The 20,000-chunk size is an analytical estimate with latency not measured. The real index has 135 chunks. | 8, 10 |
| **Celery** | "Worker carries only a health-check task" | The tasks exist and are called correctly, but they need a Redis worker the local setup doesn't run. The corpus was loaded by scripts, and the one-call pipeline stops after parsing. | 9, 18 |
| **Concurrency** | "100 random concurrent orders" | 2 concurrent orders plus 100 random sequential orders | 11 |
| **Limitations** | Short list (the report had lost most of it) | Full list grouped into evaluation, data and implementation, the same in both documents | 12 |
| **Novelty (G1)** | Absolute ("no single evidence chain") | Scoped to the systems reviewed | 12 |
| **Deployment** | "Deployed system" | "Implemented system, run locally". The report's deployment section is now marked as planned hosting. | 13 |
| **Comparison tables** | "No" for features prior papers don't report; RegIntel "Yes" for page evidence | "N/R" (not reported); RegIntel page evidence "Partial", with the reason | 15, 16 |
| **Data counts** | 497 facts / 521 evidence rows / 86,148 bars (30 Nov) | 506 / 530 / 86,485 (1 Dec), plus the 135-chunk index | — |
| **Test results** | 671 passed | 652 passed and 3 known failures (re-run 1 Dec); 19 tests not loadable on this machine; earlier runs labelled as earlier runs | 2 (verified results) |
| **Gemini key** | — | Not mentioned in the documents (operational) | 19 |

## Report only

- **Section 3.3 Limitations:** rewritten in full.
- **Table 4.1:** "Docling" replaced with "pdfplumber, Tesseract/RapidOCR".
- **Table 4.2:** the rationale now cites hallucination literature instead of the withdrawn 38.1% figure.
- **Table 7.2:** the "Measured" column is now "Measured or estimated".
- **Table 7.4:** verification summary updated.
- **Chapter 8:**
  - 8.1 now separates measurements, functional tests and the pending evaluation.
  - 8.2's new table lists each result with its type: measured, tested, verified or pending.
  - 8.3 analysis rewritten.
  - The held-out results figure is removed.
- **Part B:** M1 testing and deployment rows, the M3 testing row, and the M4 objective and testing rows corrected.
- **Chapter 10:** conclusion and future prospects rewritten.
- **Block and use-case diagrams:** "verified debrief" changed to "validated debrief".

## Paper only

- **Abstract** rewritten.
- **Section V-B** is now "Extraction Evaluation Status".
- **Tables renumbered:** III is latency, IV is the comparison, V is verification.
- **Section VII** is split into evaluation, data and implementation limitations.
- **Section VIII** no longer has the statistical-validation subsection.
- **Sections IX–XI** rewritten.

## Page counts

- **Paper:** 7 pages (unchanged).
- **Report:** 32 pages (was 31).

## End-term deck (`RegIntel_Finance_Endterm_PPT.pptx`; previous version kept as `_v1.pptx`)

Still 26 slides. Every slide was rendered and checked.

| Slide | Change |
|---|---|
| 4 Literature survey | "No X" limitations reworded as "not reported" |
| 5 Gaps | G1 scoped to the reviewed systems |
| 6 Requirements | "Hybrid search under 15 ms" changed to "runs on a laptop, no GPU" |
| 7 Architecture | Storage: runs locally; PostgreSQL + pgvector implemented but not exercised |
| 8 Pipeline | C1 and C6 reworded to match the code; figure relabelled (pdfplumber, LLM + quote guard) |
| 10 Algorithms | "Look-ahead-safe replay" changed to "Replay clock", with its gap stated; the validation card says where figures come from |
| 11 Technologies | pdfplumber instead of Docling; pytest 652 pass, 3 known failures |
| 12 Company Intelligence | "Most show a verbatim quotation" |
| 14 Results | Withdrawn extraction chart replaced by a measured/tested results table and a "pending evaluation" panel; speaker notes explain the withdrawal |
| 15 Verification | Today's test counts; tutor row is now routing with 0 model calls; concurrency wording; earlier runs labelled |
| 16 Deployment | Title says the deployment is planned and the system runs locally today |
| 19 Writing | Wilson/Fisher line replaced with "Unsupported figures withdrawn after a December audit" |
| 20, 21 Individual | Replay clock and validated debrief; pdfplumber; LLM relation candidates with quote guard |
| 23 Publication | Paper title matches the paper; key result no longer cites withdrawn numbers |
| 24 Future | Leads with running the prepared evaluation and fixing the replay clock and ingestion |

**Follow-up (1 Dec):** the "Communication, Presentation and Programming Ethics" slide was removed (the agenda item "Communication and presentation skills" was removed with it). Publication Details now shows only the implementation paper, with its authors. The deck now has 25 slides.

## 60-page project report (`RegIntel_Finance_Project_Report_Long.docx` / `.pdf`, 2 Dec)

- **What it is:** a new long version, built from the earlier long draft (`docs/paper/build/report/content.py`, 61 pages, written before the audit). The 32-page report is unchanged.
- **Corrections:** every correction in the tables above is applied (`patch_long.py` makes them; the result is `content_long.py`).
- **New material in the long version:**
  - Section 3.3 Limitations, grouped by evaluation, data and implementation.
  - Table 7.2: accepted facts by source.
  - Section 10.3: Extraction Evaluation Status, with inputs, gold relations by company, arms, scoring and locking.
  - Section 10.4: Corrections After the December Audit, a table of the withdrawn or restated claims.
- **Structure changes to fit 60 pages:**
  - Applications is now Section 10.7.
  - Conclusion and Future Prospects are now one chapter (12 chapters in all).
  - Appendices sit under Publication Details.
  - The integration-gates table became a sentence in Chapter 6.
  - Four figures are drawn smaller: Gantt chart, two screenshots, latency chart.
  - Body text size and margins are unchanged.
- **Publication Details:** lists only the implementation paper, matching the deck.
- **Size:** 60 pages (8 front-matter pages + 52 numbered pages).
