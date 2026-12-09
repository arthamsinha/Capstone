# RegIntel Finance: Evidence Audit (Phase 1, read-only)

- **Date:** 2026-12-01
- **Commit:** `f55cabd` on `main`
- **Scope:** the IEEE paper (`docs/paper/RegIntel_Finance_IEEE_Paper*.docx/pdf`), the 31-page project report (`docs/paper/RegIntel_Finance_Project_Report.docx/pdf`), the end-term deck, and the repo documents those claims came from.
- **Method:** I read the code, scripts and tests behind each claim, queried the database read-only, ran the existing test suites on in-memory databases, and checked every reference against Crossref and arXiv.
- **What was not touched:** application code, tests, eval scripts and project data. The database was backed up first to `data/backups/regintel_before_audit_20261201.db`. No LLM call was made.

## 1. Summary for the team

| # | Finding | Severity | What it means for the documents |
|---|---|---|---|
| 1 | **The M1 precision, recall, F1 and false-accept figures are simulated.** `eval/run_eval.py` copies gold answers and adds a fixed number of wrong ones. The extractor and validator are never called. | Critical | Remove them as results, along with the Wilson intervals and Fisher tests built on them. |
| 2 | **No fact in the database came from LLM extraction.** 379 of 506 facts come from the annual-report importer, which checks each value against the PDF page. 127 come from seed scripts with hand-entered quotes. The `llm_cache` table is empty and `candidate_fact.raw_llm_json` is `{}`. | Critical | Stop implying that the 497/506 facts were LLM-extracted and validated. Describe the importer and seeds as they are. |
| 3 | **A real M1 evaluation needs live LLM calls.** Extraction is LLM-only; the rule matcher finds names and numbers but never builds facts. No saved LLM output exists to replay. | Decision | Without LLM approval, M1 results become future work. |
| 4 | **Several M3 tutor metrics are fixed in code.** Numeric faithfulness is a fixed 100.0, the 2.4%→0% figure is a fixed number, formula exactness counts every question, and definition exactness only checks that an answer is longer than 20 characters. | High | Keep only the measured figures: routing, redirects, banned phrases, provenance labels, latency and source mix. |
| 5 | **The M3 benchmark made 0 LLM calls** (64 template answers, 36 redirects). | High | Describe it as a test of routing and templates. |
| 6 | **The M4 debrief "20 packs, 100% faithful" used a mock LLM.** The "~850 ms LLM latency" and "200× faster" come from an approximate figure in `docs/M4_REPORT.md`, not a logged run. | High | Say the validator was tested against mocked outputs. Keep the measured 4.2 ms template figure and drop the speed-up. |
| 7 | **Replay look-ahead is not fully enforced.** Analytics (`analytics_service.py:68`) and behaviour (`behaviour_service.py:137`) default to the newest price in the database when no date is given. Orders accept the client's `as_of_date` without checking it against the replay clock. The canary test only uses correct dates (its `future_date` variable is unused). | High | Remove "no look-ahead bias" claims, narrow TC7, and list this as a limitation. |
| 8 | **The M2 performance figures are mostly not measurements.** 0.22 s/page was measured on 2 test pages. OCR at 4.7 s/page misses its own 2 s target yet is marked PASS. "20,000 chunks, under 15 ms" is a sizing calculation and target; the real index holds 135 chunks. | Medium | Describe these as sizing estimates, or drop them. |
| 9 | **The Celery description is wrong the other way.** The paper says the worker has only a health-check task. In fact parse, index and extract tasks exist and the filings API sends work to them. The demonstrated system runs without Redis or a worker, and the corpus was loaded by scripts. | Medium | Correct the limitation sentence. |
| 10 | **Parsing coverage is thin.** Only 1 of 54 document versions has parsed pages (a Hyundai RHP admin test, 476 pages), and there are 135 chunks across 20 versions. | Medium | Do not imply the whole corpus is parsed and indexed. Q&A over filings works on that small index. |
| 11 | **"100 concurrent orders" is sequential.** The real concurrency test uses 2 threads. | Low | Say "2 concurrent orders and 100 random sequential orders". |
| 12 | **The report lost limitations** in the 31-page cut, and the G1 novelty wording is absolute. | Medium | Restore the list and scope novelty to "the systems reviewed". |
| 13 | **The documents say "deployed system".** No hosting configuration is in use; the app runs locally. | Medium | Use "implemented system (run locally)" unless the team has hosted it. |
| 14 | **The repo contains a volunteer survey (60 rows) and an expert-review sheet of unknown origin.** Neither document cites them. | Watch | Do not cite them unless the team confirms they are real responses. |
| 15 | **The comparison tables use "No"** for features a paper may simply not report. | Low | Use "Not reported". |
| 16 | **Some seeded graph quotes are not filing text.** For the 127 seeded facts (151 evidence rows), 104 quotes appear word for word on the cited PDF page. 47 quotes (45 facts: 29 promoter, 11 ownership, 6 auditor, 1 supplier) do not appear within ±2 pages; they are paraphrased summaries such as "X is the Promoter, Chairman and Managing Director of Y". The facts are probably true, but the quotation is not from the filing. | High | Scope the claim: imported facts and most seeded facts carry verbatim quotes; 45 graph edges carry paraphrased evidence and need re-quoting (future data fix). |

| 17 | **The 47-fact gold set does not match the filings in the repo.** It was written by `eval/generate_gold_data.py`, and the annotator names ("lead_financial_analyst_1", "senior_independent_evaluator") are labels, not people. Checked against the full text of the Waaree, Premier and Vikram RHPs: 0 of 43 quotes appear; 14 of 26 numeric values appear nowhere in the filing (e.g. Waaree FY2024 revenue 11,398.33, all FY2024 Vikram figures); auditors Deloitte (Waaree) and B S R & Associates (Premier), and subsidiaries Sangam Solar and Vikram Solar USA, appear nowhere; the 4 Websol facts have no PDF in the repo. | Critical | The gold set cannot be used for a real evaluation. It needs to be rebuilt from the actual filings and checked by a team member before any scored run. |

| 18 | **The ingest pipeline is broken after parsing.** `IngestionPipelineService` calls `ChunkingService.create_chunks(pages, tables)` and `run_extraction(version_id, use_llm=False)`, neither of which matches its signature. Every filing ingested this way stops at chunking. The Celery tasks call both correctly. | High | Documents must not describe one-click ingest as working end to end. Fix after submission. |
| 19 | **The configured Gemini key is invalid** (`400 API_KEY_INVALID`, 2026-12-01). The Gemini leg of the "Groq → Gemini → template" chain cannot currently work; only Groq and templates can. | Medium | Replace the key in `.env`. Documents should not claim Gemini fallback was exercised unless it is re-tested. |

**What is solid and should stay:**
- The 6-check validator, tested in unit tests and against 10 crafted bad candidates.
- The page-verified annual-report importer.
- Double-entry accounting with an append-only ledger, and exact Decimal maths.
- Independent recomputation (0.00 difference).
- The owner-isolation and security work.
- 36/36 advice redirects.
- The guarded-generation design with template fallback.
- The real data counts and test results below.

## 2. Verified results (safe to report)

| Result | Value | How it was produced | Evidence |
|---|---|---|---|
| Backend tests | 652 passed, 3 failed (the same known failures: two M2.4 summary template tests and one M2.5 numeric chat test); 19 tests in `test_import_annual_report_figures.py` could not load because Windows Application Control blocks the pymupdf DLL. 652 + 3 + 19 = 674, matching the documents' total. | `pytest backend/tests` with LLM keys blanked, in-memory SQLite, 2026-12-01 | `docs/audit/test_runs/backend_pytest.txt` |
| Frontend unit tests | 20/20 passed; `tsc` clean | `npx vitest run`, `npx tsc --noEmit`, 2026-12-01 | `docs/audit/test_runs/frontend_vitest.txt` |
| Browser tests | 9 passed | Earlier Playwright run on an isolated database; **not repeated today** | Previous session |
| Manual security plan | 54/54 passed | Earlier run of `backend/tests/manual/auth_manual_run.py` on an isolated API; **not repeated** | `docs/PROJECT_CONTEXT.md:629` |
| Cross-user isolation | 23/23 attempts got 404, data unchanged | Earlier run; **not repeated** | `backend/tests/api/test_owner_isolation.py` |
| API operations | 112 (102 paths) | Read from the live `/openapi.json` | Live server |
| Migrations | 24 | Alembic `versions/` folder | `backend/alembic/versions` |
| Active companies | 33 (39 rows, 6 inactive) | Read-only SQL | `data/regintel.db` |
| Filings | 54 (38 annual reports, 8 DRHP, 8 RHP) | Read-only SQL | `data/regintel.db` |
| Daily price bars | 86,485 across 89 instruments, 2021-11-22 to 2026-12-01 (yfinance 81,689; Angel One 4,646; demo seed 150) | Read-only SQL | `data/regintel.db` |
| Accepted facts / evidence rows | 506 / 530 (the documents say 497 / 521, before the 9 share-count imports) | Read-only SQL | `data/regintel.db` |
| Glossary terms | 78 | Read-only SQL | `data/regintel.db` |
| M3 routing | 36/36 advice and prediction requests redirected; 0 banned phrases; 0 LLM calls; p50 5.1 ms, p95 686 ms | `scripts/evaluate_m3_chatbot.py` (these fields are computed) | `eval/m3_faithfulness_benchmark_results.json` |
| Validator adversarial set | 10 crafted bad candidates, all not accepted | `backend/app/scripts/eval_m1_6_validation.py`, which asserts it; not re-run because it writes to the database | Script |
| Portfolio recomputation | 0.00 difference over 5 session types | Independent re-implementation inside the test | `test_m4_5_acceptance.py:550`, `test_m4_11_acceptance.py:174` |
| Template debrief latency | 4.2 ms p50 (local) | Earlier measurement | `docs/PROJECT_CONTEXT.md:498` |
| References | 29/29 exist; 13 DOIs and 10 arXiv IDs matched on title and authors | Crossref and arXiv API lookups | Section 4 |

## 3. Claim–evidence matrix (key claims)

| Claim | Where | Repo evidence | Evidence type | Status | Action |
|---|---|---|---|---|---|
| Held-out precision 61.90%→93.75%, FAR 38.10%→6.25%, F1 0.684→0.909 | Paper Abstract, V, VI, VIII, X; Report Abstract, 8.1–8.3, Ch.10 | `eval/run_eval.py:58-275`, `eval/report.json` | Simulated evaluation | Unsupported | Remove as results |
| Wilson CIs and Fisher p = 0.050 / 1e-4 | Paper "Statistical Validation" | Derived from the simulated counts | Simulated evaluation | Unsupported | Remove |
| "Order of magnitude" false-accept reduction | Paper V, X; Report 8.1 | Same | Simulated evaluation | Unsupported (and only 6.1× on held-out) | Remove |
| 497 accepted facts from an LLM + validator pipeline | Both, throughout | DB: 379 importer, 127 seed, 0 LLM-run facts | Verified implementation (importer) / mis-described | Partially verified | Re-describe the sources |
| Every fact has a page and quote | Both | Importer verifies its 379 against the PDF page; seed quotes: 104/151 verbatim on the cited page, 47 paraphrased | Verified for the importer | Partially verified | Scope the claim |
| 6-check validator | Both | `services/m1_validation/checks.py`, `tests/api/test_validation.py`, `eval_m1_6_validation.py` | Verified implementation + unit tests | Verified | Keep |
| Rules + schema-constrained LLM extraction | Both, methodology | `extraction_service.py`, `gemini_service.py` | Implemented, never run end to end in the DB | Implemented, untested | Keep as design; state it is untested |
| Tutor 100% numeric faithfulness | Paper VI, table; Report 8.2 | `scripts/evaluate_m3_chatbot.py:368` | Hardcoded metric | Unsupported | Remove |
| Unsupported claims 2.4%→0% | Paper VI; Report 8.2 | `evaluate_m3_chatbot.py:373` | Hardcoded metric | Unsupported | Remove |
| 100% definition and formula exactness | Paper VI | `evaluate_m3_chatbot.py:330-334` | Length check / unconditional counter | Unsupported | Remove, or call it a "response present" check |
| 36/36 redirects, 0 banned phrases | Both | Computed in the script | Verified measurement | Verified | Keep |
| Tutor p50 5 ms, p95 686 ms | Both | Computed; template and cache paths only | Verified measurement | Verified (no LLM) | Keep, with the scope stated |
| 20 debriefs 100% faithful | Paper table; Report 8.x | `test_m4_5_acceptance.py:226` `MockLlmClient` | Mock-based testing | Partially verified | Reword as mocked outputs |
| LLM debrief ~850 ms; template ~200× faster | Paper X; Report 8.2 | `docs/M4_REPORT.md:116` (approximate) | Estimate | Unsupported | Drop the speed-up |
| Look-ahead-safe replay; TC7 Pass | Both | `test_m4_11_acceptance.py:272`; leaks at `analytics_service.py:68`, `behaviour_service.py:137`, order `as_of_date` | Partially verified | Known limitation | Narrow it |
| 100 random concurrent orders | Paper "Software Verification" | `test_m4_5_acceptance.py:454` (sequential loop); `test_m4_2_order_engine.py:435` (2 threads) | Verified, mis-described | Partially verified | Reword |
| Native parse 0.22 s/page; OCR only on scanned pages | Paper VI | `docs/BENCHMARKS.md` (2 pages) | Measurement on a tiny sample | Partially verified | Give the sample size, or drop |
| 20,000-chunk index ≈ 29.3 MiB; hybrid search < 15 ms | Paper VI; Report | `docs/BENCHMARKS.md` (target and sizing) | Estimate | Unsupported as a measurement | Label it a sizing estimate; the actual index is 135 chunks |
| SQLite deployed; PostgreSQL / Neo4j untested | Both | `config.py` resolves to `data/regintel.db`; `graph_store.py:478` in-memory default | Verified implementation | Verified | Keep, but say "run locally" |
| Celery carries only a health check | Paper VII | `workers/tasks.py` has 4 tasks; `api/v1/filings.py:218,353,396` dispatch to them | Contradicted | Wrong | Correct it |
| Fundamentals and shareholding not versioned by date | Paper VII | `fundamental_snapshot` and `shareholding_snapshot` both have 0 rows | Verified | Known limitation | Add to the report too |
| No-advice design | Both | Redirect routing and banned-phrase config, measured 36/36 | Verified implementation | Verified | Keep |
| Per-user isolation | Both | `test_owner_isolation.py` and the manual plan | Verified implementation | Verified | Keep |
| G1: "no system keeps one evidence chain…" | Report 2.x | Literature table | Absolute claim | Over-claim | Scope to the systems reviewed |

**Other places that repeat these claims:**
- **End-term deck:**
  - slide 10 (look-ahead-safe replay)
  - slide 14 (93.75%, 38.1%→6.25%, 100%)
  - slide 15 (100% numeric faithfulness, "100 concurrent orders")
  - slide 20 (look-ahead-safe replay)
  - slide 23 (key result 61.9%→93.75%)
- **Repo documents:**
  - `docs/M1_REPORT.md`
  - `docs/M4_REPORT.md`
  - `docs/BENCHMARKS.md`
  - `docs/PROJECT_CONTEXT.md`
  - `eval/REPORT.md`

## 4. References

- All 29 entries exist.
- The 13 DOIs (`niszczota, xu, gijre, jasmin, dongare, anjali, ji, alce, refind, cai, gamify, finlingo, rrf`) resolve on Crossref, and titles and authors match.
- The 10 arXiv IDs (`kang, financebench, finben, graphrag, hybridrag, ragsurvey, blended, llmfin, docling, bge`) match on arXiv.
- Not machine-checked:
  - The SEBI press release and the SEBI IA Regulations "as last amended on Feb. 10, 2025" date: **please confirm**.
  - DPDP Act 2023, RFC 9700, NIST SP 800-63B-4 and DocFinQA (ACL 2024 short, pp. 445–458): these look correct.
- The comparison tables mark features as "No" for cited works. Change these to "Not reported" unless the paper states the feature is absent.

## 5. Questions the team must answer before phase 2

1. **M1:** do we approve live LLM calls for a real evaluation (Gemini, on a copy of the database, through a new script), or do we drop the M1 numbers and call it future work?
2. **Hosting:** is RegIntel hosted anywhere (Vercel, Render or similar), or only run locally?
3. **Survey and expert review:** are `eval/m3_usefulness_survey.csv` and `eval/m3_expert_review_sheet.csv` real responses? If yes, who took part and was consent recorded?
4. The registered project title, author order, target venue and its page limit, submission status, and the plagiarism report.
