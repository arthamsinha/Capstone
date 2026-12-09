# RegIntel Finance — Examiner Question Bank (Whole Project)
**For all four members.** Guide: Dr. Sarika Bobde.
Team: Parth Pandya (M1+M2, lead extraction and validation), Yash Parkhi (M1+M2, lead ingestion and market intelligence), Shreya Pawar (M3+M4, lead tutor and interface), Artham Sinha (M3+M4, lead portfolio and platform).
Last checked against the repository on 2026-12-02. Detail guides: `docs/TEAM_M1_M2_Parth_Yash.md` and `docs/TEAM_M3_M4_Shreya_Artham.md`.

**Tag after each question** shows who should answer first: [P] Parth, [Y] Yash, [S] Shreya, [A] Artham, [All]. Anyone may add.

---

## 0. The project in 30 seconds (everyone memorises this)

RegIntel Finance is an evidence-grounded platform for Indian listed and IPO-bound companies. Every fact shown is tied to a document version, page, verbatim quote and bounding box. Language models are used only inside a guard: a model may *propose* or *reword*, a deterministic validator decides, and a template is shown if the check fails. It has four modules: M1 filing intelligence, M2 market intelligence, M3 learning (glossary and tutor), M4 virtual portfolio. It teaches and informs; it never gives investment advice. It runs locally today; hosting is planned.

## 0.1 Numbers to know

| Item | Value |
|---|---|
| Companies / sectors | 33 / 12 |
| Accepted facts | 506 (379 from the page-verified annual-report importer) |
| Daily price bars | 86,485 |
| Relation types / checks | 6 / 6 (C1–C6) |
| Chunking | target 400, max 600, overlap 50; tables ≤ 25 rows, header repeated |
| Embeddings / fusion | bge-small-en-v1.5 384-d; Reciprocal Rank Fusion k = 60 |
| Gold set | 48 relations from 3 RHPs — evaluation **pending** |
| Glossary / intents | 78 terms / 10 intents |
| Fee rule | round(0.001·q·p + 20, 0.01) |
| Security | bcrypt cost 12; 15-min HS256 JWT; rotating hashed refresh tokens; HMAC-SHA256 OTP |
| Isolation test | 23 of 23 cross-user attempts blocked |
| Backend tests | 652 of 655 loadable pass |
| REST operations | 112 under `/v1` |
| Debriefs | 20 of 20 template debriefs pass the validator |

## 0.2 The four honest limits (say them before you are asked)

1. **LLM extraction accuracy is pending.** The gold set and locked protocol exist; the run has not been done. Earlier simulated scores were withdrawn.
2. **No live-model latency or faithfulness has been measured.** Failover drills used mocked clients.
3. **The one-call ingestion pipeline is not wired end to end**; stages run individually.
4. **It runs locally.** Hosting, Redis/Celery workers and the Neo4j path are planned or not exercised.

---

## 1. Problem, motivation and literature

**Q1. What problem are you solving?** [P]
Facts about Indian companies sit inside long filings (DRHP, RHP, annual reports). Retail learners cannot verify them, and general chatbots answer without showing a source. We bind each fact to its page and quote and refuse to show what we cannot support.

**Q2. Why not just use ChatGPT or a general RAG chatbot?** [Y]
General models can invent numbers and quotes and may give advice. RAG helps with stale knowledge but still lets the model write the final claim. We add a deterministic validator after generation and a template fallback, and facts come from validated data, not from model memory.

**Q3. What is new compared with the literature you reviewed?** [Y]
Related work improves retrieval for financial question answering, benchmarks relation extraction, and studies financial-literacy tools. We combine, in one system, Indian regulatory filings, evidence-bound facts, an explicit no-advice design and per-user privacy controls. This is a gap in the literature we reviewed, **not** a claim that nobody anywhere has these features.

**Q4. What are your objectives?** [P]
O1 to O5 in the report: ingest and version filings; validated evidence-bound facts; market and compare views without advice; learning tools; a private virtual portfolio. (Use the exact wording from Chapter 1 / slide 5.)

**Q5. Why Indian filings specifically?** [Y]
Indian entity names (Ltd/Pvt, promoter groups, CIN/ISIN identifiers) and filing formats need local handling; most benchmark work is US-centric.

---

## 2. Architecture and design decisions

**Q6. Explain the architecture.** [Y]
React 18/TypeScript client → FastAPI service (`backend/app/main.py`, 20-plus routers under `/v1`) → SQLite via SQLAlchemy → a guarded layer for models (Gemini, Groq). A shared response envelope carries a request ID. Background work uses a transactional outbox; Celery tasks exist but need a Redis worker we do not run locally.

**Q7. What is "guarded generation"?** [All]
LLM proposes or rewrites → deterministic validator checks → if it fails, a deterministic template is shown. Used for extraction candidates (M1), summaries (M2), tutor paraphrase (M3), debriefs (M4).

**Q8. Why SQLite and not PostgreSQL?** [A]
Local-first, zero setup for a capstone demo. Models are written so PostgreSQL (including pgvector types) can replace it. We do not claim production-scale performance.

**Q9. Why a deterministic validator instead of a second LLM judging the first?** [P]
A rule is repeatable, explainable and free; an LLM judge can be wrong in the same way as the generator. Our checks are narrow (quote is a substring, number appears in the source, type combination allowed), so rules suffice.

**Q10. Why a transactional outbox?** [Y]
The fact and its graph-update event are written in the same database transaction, so the graph can never miss an accepted fact. A worker projects events afterwards; the graph can also be rebuilt from SQL (`scripts/rebuild_graph.py`).

**Q11. Is the graph really in Neo4j?** [Y]
The Neo4j writer is implemented but not exercised. The system runs an in-memory graph rebuilt from SQL at startup. Say that plainly.

**Q12. How do you handle model outages?** [Y]
Summaries try Groq, then Gemini, then a deterministic template. The tutor and debriefs fall back to templates. We tested this with mocked clients, not with live outages.

---

## 3. Module 1 — Filing intelligence

**Q13. Walk me through the M1 pipeline.** [P/Y]
Registry (SHA-256) → parse (pdfplumber, OCR fallback) → chunk → index (embeddings + lexical) → LLM candidates → verbatim-quote guard → entity resolution → six checks → review queue → outbox → graph.

**Q14. Why SHA-256 content addressing?** [Y]
Identity is the bytes, so the same file can never be stored twice, and a newer filing becomes a new version in a lineage rather than a silent overwrite.

**Q15. How does parsing handle scanned PDFs?** [Y]
pdfplumber first; pages without a text layer go to Tesseract / RapidOCR. Every block keeps page and bounding box so evidence can be highlighted.

**Q16. Why those chunk sizes?** [Y]
Target 400 tokens keeps a passage focused; 600 is the cap; 50 overlap avoids cutting a sentence's meaning. Tables stay together up to 25 rows with the header repeated so a row is never separated from its column names.

**Q17. Why hybrid retrieval and what is RRF?** [Y]
Dense vectors find meaning; lexical search finds exact names and numbers. Reciprocal Rank Fusion adds 1/(k + rank) from each list (k = 60), so we combine rankings without tuning score weights.

**Q18. Which relations do you extract and why only six?** [P]
OWNS, PROMOTER_OF, SUBSIDIARY_OF, SUPPLIES_TO, AUDITS, LENDS_TO. A closed set makes validation possible, because each relation has defined entity types and positive cues. A candidate that does not fit is not extracted.

**Q19. How do you stop the model inventing a quote?** [P]
Each candidate must carry an `evidence_quote`; if it is not a verbatim substring of the chunk, it is dropped before anything else.

**Q20. Explain the six checks.** [P]
C1 entities appear in the passage; C2 a relation cue is present and negation absent; C3 the (subject, relation, object) types are in the allowed matrix; C4 numbers appear in the text, percentages are 0–100, ownership ≤ 100; C5 period valid and not after the filing date unless projected; C6 conflicting values across versions are flagged as CONFLICT, not overwritten.

**Q21. How does entity resolution avoid wrong merges?** [P]
Order: exact CIN/ISIN, then exact approved alias, then RapidFuzz suggestions that always go to a human, then new pending entity. A type guard stops a person being treated as a company. Fuzzy matches are never auto-merged.

**Q22. What does the human review queue do?** [P]
Reviewer actions: accept, reject, edit and accept, merge entity, approve or reject alias, pick conflict winner, keep both. Optimistic locking prevents two reviewers silently overwriting each other. Decisions are stored and exportable.

**Q23. What is your extraction accuracy?** [P]
**We do not claim one.** A 48-relation gold set from three RHPs with a locked protocol is ready; the run is pending. We withdrew earlier numbers because the test harness built predictions from the gold data, which is not a fair evaluation.

**Q24. Where do revenue and profit come from?** [Y]
Not from the LLM. A page-verified annual-report importer (`scripts/import_annual_report_figures.py`) loads 379 facts, each tied to a page and quote.

**Q25. Why did you withdraw the earlier scores — is the work credible?** [P]
Withdrawing is the credible choice: a score from a flawed harness would mislead. The audit (`docs/audit/AUDIT.md`) recorded this; we chose to report "pending" rather than a number we cannot defend.

**Q26. Does the one-click ingestion work?** [Y]
Individual stages work through their routes and scripts. The one-call orchestrator (`pipeline_service.py`) calls the chunk and extract steps with outdated signatures and does not run end to end. It is recorded in the audit as a known issue.

---

## 4. Module 2 — Market intelligence

**Q27. What data does M2 use?** [Y]
End-of-day NSE prices (86,485 daily bars), the filing-derived facts, and the importer figures. Prices are never real-time and the UI shows freshness.

**Q28. What is provenance in M2?** [Y]
Each value has a provenance class. A value computed from several inputs takes the weakest input's class, so a derived number cannot look more certain than its source.

**Q29. Why does Compare not rank or score?** [Y]
A score or "best" would be investment advice, which we explicitly avoid. It shows parameters side by side with their sources.

**Q30. How is the daily price refresh protected from double runs?** [Y]
It is idempotent, uses the NSE trading calendar in IST, leaves a run record, and the in-process scheduler (after 16:45 IST) is off unless `PRICE_REFRESH_ENABLED` is set.

**Q31. How do summaries stay truthful?** [Y]
A fact pack is built from our data; Groq (then Gemini) may only reword it; `summary_validator.py` checks numbers and advice wording; otherwise a template summary is used.

**Q32. How does filing Q&A work?** [Y]
A rule-based router classifies the question into six routes; the retriever finds passages (modes B0–B3: dense only; plus company filter; plus BM25 and RRF with tables; plus graph evidence); an answer cites page and quote; a validator post-checks it.

**Q33. What do B0–B3 mean?** [Y]
Ablation modes to show the contribution of each component. B3 (default) is the full system.

**Q34. Shareholding data is missing for some companies — why?** [Y]
We show partial shareholding with a note rather than hiding or inventing data.

---

## 5. Module 3 — Learning

**Q35. What does M3 do?** [S]
A 78-term glossary, computed worked examples using real company figures, and a tutor chatbot. It explains concepts; it does not advise.

**Q36. How does the tutor work?** [S]
Mask personal data → classify one of ten intents → advice/prediction requests get a fixed redirect with **no model call** → otherwise glossary and example lookup → optional model paraphrase → validator → answer or template.

**Q37. What if the user asks "Should I buy this stock?"** [S]
The intent is ADVICE_REQUEST; the tutor redirects to how to evaluate such a question and never calls a model.

**Q38. How do you prevent the model adding numbers?** [S]
`TermParaphraseValidator` and `ChatValidator` extract numbers from the reply and compare them to allowed values, and check banned phrases. A failure triggers the template fallback.

**Q39. How are worked examples produced?** [S]
By `example_engine.py` using Python `Decimal`, from company figures resolved by `context_resolver.py`. The numbers are computed, not generated.

**Q40. How do you know the tutor is good?** [S]
Unit and resilience tests pass; expert-review and usefulness-survey outputs are in `eval/`. We have **not** measured faithfulness of model-paraphrased answers or live latency. Quote only what those files actually contain.

**Q41. How is the glossary kept correct?** [S]
Terms are written by us; unknown questions are queued; an admin drafts, approves or rejects terms in the console.

**Q42. How is privacy handled in chat?** [S]
Personal data is masked before storage or sending; sessions are owner-scoped; a user can delete sessions; `audit_privacy_payloads.py` audits payloads and the UI has a "what was sent" drawer.

---

## 6. Module 4 — Virtual portfolio

**Q43. What is M4?** [A]
A virtual portfolio where learners practise with fake money. No broker, no real orders.

**Q44. Why a double-entry append-only ledger?** [A]
Money history must be auditable. Each order writes balanced entries; ORM hooks and database triggers block update and delete. Corrections are new entries.

**Q45. How do you prevent two orders spending the same cash?** [A]
The order engine locks rows during execution and enforces cash ≥ 0 (BUY: cash − q·p − fee ≥ 0).

**Q46. What is the fee?** [A]
fee = round(0.001·q·p + 20, 0.01): 0.1 percent of value plus 20 rupees, to paise. One simple rule shown in the order preview.

**Q47. Why Decimal and not float?** [A]
Float rounding errors accumulate in money calculations; Decimal is exact.

**Q48. What analytics do you compute?** [A]
Equity curve, return, volatility (needs at least three returns), maximum drawdown, HHI concentration. Allocation percentages use Hare–Niemeyer rounding so they sum to exactly 100.

**Q49. What is the replay clock?** [A]
A learner can view/trade as of a past date through `get_view_date`. Known gap: some analytics, behaviour and order dates do not yet all use it.

**Q50. How is the debrief controlled?** [A]
Facts come from the ledger; a model may only narrate them; `DebriefValidator` checks six things (required sections, length, banned phrases, glossary IDs on a whitelist, citation and numeric reconciliation, polarity of comparison words); on failure a template debrief is used. 20 of 20 template debriefs pass; an injected invented figure is rejected. Live-model quality is not measured.

**Q51. Is this a trading app?** [A]
No. Virtual money, descriptive analytics, advice wording blocked.

---

## 7. Security, privacy and ethics

**Q52. How are passwords stored?** [A]
bcrypt cost 12, with a length policy and blocklist (NIST SP 800-63B style).

**Q53. How do tokens work?** [A]
15-minute HS256 access token kept in memory; refresh tokens are random, stored hashed, rotated on each use; reuse of an old one revokes the whole family.

**Q54. How are OTP codes protected?** [A]
Emailed one-time codes, HMAC-SHA256, with expiry and DB-backed rate limits.

**Q55. How do you stop one user reading another's data?** [A]
Owner scoping inside every ORM query for per-user data; a foreign ID returns 404 (not 403) so existence is not revealed. 23 of 23 cross-user attempts were blocked in tests.

**Q56. What do you log, and what never?** [A]
Structured JSON logs with a request ID (`X-Request-ID`) on every line. Never passwords, tokens, OTP codes or API keys. Audit data lives in tables (`auth_events`, `ledger_entry`, `validation_result`, `review_decision`, run records).

**Q57. What about API keys?** [A]
Kept in environment variables, never in code, logs, tests or the frontend bundle. CORS is never `*`.

**Q58. Ethical considerations?** [All]
No advice or prediction; honest labelling of data freshness and provenance; masked personal data; human review for uncertain facts; transparent limits (pending evaluation).

**Q59. What does the admin console allow, and how is it safeguarded?** [A]
Users, glossary, unknown terms, feedback, usage, ingest, requests, coverage, review, data sources, health. All behind `require_admin`; an admin cannot change/disable/delete themselves; the last active admin can never be demoted, disabled or deleted. Debug routes exist only when `ENVIRONMENT == "development"`.

---

## 8. Testing and evaluation

**Q60. How did you test?** [A]
652 of 655 loadable backend tests pass (API, unit, E2E slice), frontend Vitest, plus lint tests for colour tokens and contrast. 112 REST operations are covered by the OpenAPI export (`docs/openapi.json`).

**Q61. What are the 3 tests that do not pass?** [A]
State exactly what `pytest` reports when you run it before the viva; do not guess. (Run the suite the day before and note the three names.)

**Q62. What is *not* evaluated?** [All]
Extraction precision/recall (pending), live-model faithfulness and latency, and end-to-end load/performance. We say so.

**Q63. How would you evaluate extraction?** [P]
Run the locked protocol on the 48-relation gold set from three RHPs, report precision, recall and F1 per relation type, with the quote-guard and six checks as separate ablations.

**Q64. Why only 48 relations?** [P]
A small, carefully verified, locked set is better than a large noisy one for a first honest evaluation; growing it is future work.

---

## 9. Limitations, deployment and future work

**Q65. What would you do with more time?** [All]
Run the extraction evaluation and grow the gold set; measure live-model latency and faithfulness; complete replay-clock coverage in analytics; fix the one-call pipeline; host the system; exercise the Neo4j path and a Redis/Celery worker.

**Q66. Is it deployed?** [A]
No. It runs locally. The deployment slide describes the plan, not a live service.

**Q67. Can it scale?** [A]
Not claimed. SQLite and an in-process graph suit a demo; scaling would need PostgreSQL, a managed graph, queues and caching.

**Q68. What is the biggest risk in the system?** [P]
Wrong extraction slipping into accepted facts. Mitigations: closed relation set, verbatim-quote guard, six checks, human review. Residual risk is unmeasured until the evaluation runs.

---

## 10. Hard or hostile questions — model answers

**H1. "Your accuracy is not reported, so how do I know this works?"** [P]
"It works in the sense that each guard is tested: the quote guard, the six checks, the review queue. What we cannot yet say is how often the model's proposals are right. We prepared a locked evaluation and did not report a number we could not defend."

**H2. "Isn't a template answer just a hardcoded response?"** [S/A]
"Yes, deliberately. When validation fails we prefer a plainer correct answer to a fluent unverified one."

**H3. "Your pipeline is broken."** [Y]
"The one-call orchestrator is not wired end to end and is recorded as a known issue. Each stage runs through its own route or script, and that is how the data was loaded."

**H4. "Why should I believe the numbers in the paper?"** [All]
"Every figure in the report traces to the repository or a test: facts, bars and companies from the database, test counts from pytest. Unmeasured items are marked pending or not measured."

**H5. "This is a wrapper around an LLM."** [All]
"The LLM is a small, replaceable part. Most of the system is deterministic: registry, parsing, indexing, six checks, review, ledger, analytics, validators."

**H6. "Who did what?"** [All]
Pairs: Parth + Yash on M1 + M2, Shreya + Artham on M3 + M4. Leads: Parth extraction and validation; Yash ingestion and market intelligence; Shreya tutor and interface; Artham portfolio and platform. Each of us can explain the other's part at overview level.

**H7. "Could this give investment advice by accident?"** [S]
"We block it at three places: advice/prediction intents never reach a model, validators reject banned phrases, and Compare shows no scores or rankings."

**H8. "What happens if Gemini or Groq keys are removed?"** [Y]
"The system runs on deterministic templates; features that need a model fall back. Extraction of new relations needs the model."

---

## 11. Where to find proof during the viva

| Claim | Where |
|---|---|
| Six checks | `backend/app/services/m1_validation/checks.py` |
| Entity resolution order | `services/m1_extraction/entity_resolver.py` |
| Extraction prompt | `backend/app/prompts/extract_v1.md` |
| Retrieval modes | `services/m2_rag/retriever.py` |
| Summary failover | `services/llm/summary_service.py` |
| Tutor flow | `services/m3_learning/chatbot_service.py` |
| Ledger and orders | `services/m4_portfolio/order_service.py`, `models/portfolio.py` |
| Debrief checks | `services/m4_portfolio/debrief_service.py` |
| Auth | `services/auth/*` |
| Logging | `core/logging.py`, `core/middleware.py` |
| Admin safeguards | `services/auth/admin_users.py` |
| Audit findings | `docs/audit/AUDIT.md` |
| Evaluation material | `eval/` |
| API list | `docs/openapi.json` |

## 12. Last-day checklist

* Run `pytest` once; write down the three failing names (Q61).
* Run the front end and the API; check the demo path in each guide.
* Keys: decide whether live model calls are on for the demo; if not, blank them.
* Re-read sections 0.1 and 0.2 together.
* Update deck slides 20 and 21 if you present the pair split.
