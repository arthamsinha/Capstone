# RegIntel Finance — Module 1 + Module 2 Guide
**For: Parth Pandya (lead: extraction and validation) and Yash Parkhi (lead: ingestion and market intelligence)**
Guide: Dr. Sarika Bobde. Last checked against the repository on 2026-12-02.

> Paths are relative to the repo root. `backend/app/...` is the FastAPI code, `frontend/src/...` the React code.
> Where something is not finished or not measured, this guide says so. Say the same thing in the viva.

---

## 0. The one-minute picture

RegIntel Finance is an **evidence-grounded** platform for Indian listed and IPO-bound companies. Every fact shown to a user is bound to **a document version, a page, a verbatim quote and a bounding box**.

The same rule holds across the whole product, which we call **guarded generation**:

1. An LLM may only *propose* (M1: relation candidates) or *rewrite* (M2: a summary from a fact pack).
2. A **deterministic validator** decides whether the output is allowed.
3. If it fails, a **template** answer is shown instead. The user never sees an unvalidated model sentence.

Module map:

| Module | Job | Owners |
|---|---|---|
| **M1** Filing intelligence | PDF → parsed pages → chunks → candidate facts → validated facts → review → graph | Parth + Yash |
| **M2** Market intelligence | Prices, calendar, company pages, compare scorecard, summaries, filing Q&A | Parth + Yash |
| M3 Learning | Glossary and tutor | Shreya + Artham |
| M4 Portfolio | Virtual ledger and orders | Shreya + Artham |

**Who leads what inside the pair**

| Person | Lead area | Files they should know best |
|---|---|---|
| Parth | M1 extraction, entity resolution, six checks, review queue, extraction evaluation | `services/m1_extraction/*`, `services/m1_validation/*`, `services/m1_review/*`, `eval/*` |
| Yash | M1 ingestion + indexing + importer + graph; all of M2 (market, compare, filing Q&A) | `services/m1_ingestion/*`, `services/m1_graph/*`, `scripts/import_annual_report_figures.py`, `services/market/*`, `services/m2_*`, `services/llm/*` |

Both of you must be able to explain the other's part at overview level (sections 1, 2 and 6 are the shared story).

---

## 1. Tech stack (M1 + M2)

| Layer | Technology | Why it is there |
|---|---|---|
| API | **FastAPI** (Python 3.12), Pydantic v2 | Typed request/response models; OpenAPI is exported to `docs/openapi.json` |
| Database | **SQLite** locally (`data/regintel.db`), SQLAlchemy 2 ORM; PostgreSQL + pgvector types exist in the models | Local-first demo; models are written so Postgres can replace SQLite |
| PDF parsing | **pdfplumber**; **Tesseract / RapidOCR** fallback for scanned pages | Text, tables and word boxes with page numbers |
| Embeddings | **BAAI/bge-small-en-v1.5**, 384 dimensions | Small, runs on CPU |
| Lexical search | Keyword / full-text scoring | Exact terms such as "CIN", names, numbers |
| Fusion | **Reciprocal Rank Fusion**, k = 60 | Combines dense + lexical without tuning weights |
| LLM (M1) | **Gemini**, schema-constrained JSON output | Proposes relation candidates only |
| LLM (M2) | **Groq → Gemini → template** failover | Rewrites a fact pack into a summary |
| Entity matching | **RapidFuzz** | Fuzzy name suggestions, never auto-merged |
| Graph | In-memory graph rebuilt from SQL at startup; **Neo4j** writer path implemented but not exercised | Cytoscape sub-graph for the UI and retrieval |
| Queue | Transactional **outbox** table; Celery tasks exist | Celery needs a Redis worker that is **not run locally** |
| Frontend | React 18, TypeScript 5, Vite 5, Tailwind 3, ECharts, Cytoscape.js | Company page, graph view, compare, charts |
| Tests | pytest (652 of 655 loadable backend tests pass), Vitest for the frontend | See section 9 |

---

## 2. Module 1 — Filing intelligence

### 2.1 Pipeline, stage by stage

```
PDF upload ──► M1.1 Registry ──► M1.2 Parse ──► M1.3 Chunk + Index
                                                     │
        M1.9 Graph ◄── M1.8 Outbox ◄── M1.7 Review ◄─┴─► M1.4 LLM candidates
                                                          M1.5 Entity resolution
                                                          M1.6 Six checks (C1–C6)
```

| Stage | What happens | Key numbers / rules |
|---|---|---|
| **Registry** | File is hashed with **SHA-256**; the hash is the identity. Re-uploading the same bytes returns the same record. A newer filing of the same company becomes a new *version* in a lineage. | Content-addressed, so duplicates cannot exist |
| **Parse** | pdfplumber extracts page text, tables and word boxes. Pages with no text layer go to Tesseract / RapidOCR. | Every block keeps `page` + `bbox` |
| **Chunk** | Section-aware chunks. | target **400** tokens, max **600**, overlap **50**; tables ≤ **25 rows** per chunk with the **header repeated** |
| **Index** | Each chunk gets a 384-d embedding (bge-small) and is stored for lexical search. | Hybrid retrieval later fuses the two with RRF (k = 60) |
| **LLM candidates** | Gemini is shown one chunk and a closed relation list and returns JSON. | Closed set: `OWNS`, `PROMOTER_OF`, `SUBSIDIARY_OF`, `SUPPLIES_TO`, `AUDITS`, `LENDS_TO`. Prompt: `backend/app/prompts/extract_v1.md` |
| **Quote guard** | Every candidate carries an `evidence_quote`. If it is not a verbatim substring of the chunk, the candidate is dropped. | Stops invented evidence |
| **Entity resolution** | Mentions are normalised, then matched in a fixed order (below). | Fuzzy matches are **never auto-merged** |
| **Six checks** | Deterministic validation (below). | A fact is accepted only if it passes |
| **Review queue** | Anything uncertain goes to a human. | Optimistic locking prevents two reviewers overwriting each other |
| **Outbox → graph** | Accepted facts write an `outbox_event` in the same transaction; a worker projects it into the graph. | Graph can always be rebuilt from SQL (`scripts/rebuild_graph.py`) |

**Entity resolution order** (`services/m1_extraction/entity_resolver.py`):
1. Exact **CIN or ISIN** → auto-resolved.
2. Exact normalised **approved alias** → auto-resolved.
3. **RapidFuzz** suggestions → `NEEDS_REVIEW` (never merged automatically).
4. Genuinely new entity → created as `PENDING`, `NEEDS_REVIEW`.
5. **Type guard**: a PERSON cannot sit where a COMPANY is required (`type_guard.py`).

**The six checks** (`services/m1_validation/checks.py`, all pure functions):

| # | Check | Passes when |
|---|---|---|
| C1 | ENTITY_EVIDENCE | Both entity mentions appear in the cited passage |
| C2 | RELATION_SUPPORT | A positive cue for the relation is present and negation is absent |
| C3 | TYPE_CONSTRAINT | The (subject type, relation, object type) triple is in the allowed ontology matrix |
| C4 | NUMERIC_CONSISTENCY | Number appears in the text, a % is within 0–100, ownership ≤ 100 |
| C5 | TEMPORAL_CONSISTENCY | Period is valid and not after the filing date (unless marked projected) |
| C6 | CONFLICT_DETECTION | Same fact with a different value across versions is flagged `CONFLICT`, not silently overwritten |

Fact status values: `CANDIDATE`, `ACCEPTED`, `REJECTED`, `CONFLICT`, `NEEDS_REVIEW` (`models/validation.py`).
Review actions: `ACCEPT`, `REJECT`, `EDIT_AND_ACCEPT`, `MERGE_ENTITY`, `APPROVE_ALIAS`, `REJECT_ALIAS`, `PICK_CONFLICT_WINNER`, `KEEP_BOTH` (`models/review.py`).

### 2.2 Where the financial figures come from (say this clearly)

Revenue, profit and similar **financial figures do not come from the LLM**. They come from a **page-verified annual-report importer**, `backend/app/scripts/import_annual_report_figures.py` (**379 facts**), where each figure is tied to a page and quote. The LLM path is only for *relations* (ownership, promoter, subsidiary, supplier, auditor, lender).

Current data: **33 companies in 12 sectors, 506 accepted facts**, **86,485 daily price bars**.

### 2.3 M1 file-by-file

| File | What it does |
|---|---|
| `services/m1_ingestion/registry_service.py` | SHA-256 registry, version lineage, duplicate detection |
| `services/m1_ingestion/storage.py` | Stores the PDF bytes on disk by hash |
| `services/m1_ingestion/parsing_service.py` | pdfplumber + OCR fallback; writes pages, blocks, tables with bbox |
| `services/m1_ingestion/chunking_service.py` | Section-aware chunking (400 / 600 / 50; table rule) |
| `services/m1_ingestion/embedding_service.py` | bge-small embeddings, 384-d |
| `services/m1_ingestion/pipeline_service.py` | One-call orchestrator for admin / batch use. **Known issue — see 2.5** |
| `services/m1_extraction/chunk_selector.py` | Chooses which chunks are worth sending to the LLM |
| `services/m1_extraction/rule_matcher.py` | Cheap rule-based pre-filter |
| `services/m1_extraction/gemini_service.py` | Gemini call with a response schema |
| `services/m1_extraction/guard_service.py` | Verbatim-quote guard on every candidate |
| `services/m1_extraction/extraction_service.py` | Runs the extraction and stores an extraction run |
| `services/m1_extraction/normalizer.py` | Indian company / person name normaliser; CIN and ISIN regexes |
| `services/m1_extraction/entity_resolver.py` | Tiered entity resolution (2.1) |
| `services/m1_extraction/type_guard.py` | Person-vs-company guard |
| `services/m1_validation/checks.py` | The six pure checks |
| `services/m1_validation/validation_service.py` | Runs the checks and accepts facts transactionally |
| `services/m1_facts/facts_service.py` | Public fact reads, with evidence |
| `services/m1_review/review_service.py` | Review queue, decisions, optimistic locking |
| `services/m1_graph/graph_store.py` | In-memory graph store and the Neo4j client |
| `services/m1_graph/graph_service.py` | Cytoscape sub-graph retrieval and rebuilds |
| `services/m1_graph/outbox_worker.py` | Consumes `outbox_event` rows to keep the graph in sync |
| `repositories/*_repository.py` | Database access, one file per area |
| `models/{filings,parsing,indexing,extraction,entities,validation,review,graph}.py` | Tables |
| `prompts/extract_v1.md` | The extraction prompt (versioned) |
| `workers/{celery_app,tasks}.py` | Celery wiring (not run locally) |

### 2.4 M1 API routes (`/v1`)

| Route | Purpose |
|---|---|
| `POST /filings`, `POST /filings/json` | Upload a filing |
| `GET /filings/{version_id}`, `/pdf`, `/pages/{n}`, `/tables/{table_id}` | Read the stored filing, a page, a table |
| `POST /filings/{version_id}/parse`, `/index` | Run parsing and indexing |
| `GET /extraction-runs/{run_id}` | One extraction run |
| `GET /review/items`, `/items/{id}`; `POST /items/{id}/decision`, `/sync` | Review queue |
| `/companies`, `/facts`, `/evidence`, `/entities` | Public facts with evidence, entities |
| `/ingestion-requests`, `/jobs` | Ingestion requests and job status |

### 2.5 Known limits — be honest

* **LLM extraction accuracy is not measured yet.** A 48-relation gold set from three RHPs and a locked protocol are prepared (`eval/`), but the run is **pending**. Earlier simulated scores were withdrawn because the harness built predictions from the gold data. Do not quote any extraction precision/recall.
* **The one-call ingestion pipeline (`pipeline_service.py`) does not run end to end.** Parsing works, but the chunk and extract steps call `ChunkingService.create_chunks` and `run_extraction` with signatures that no longer match. Step-by-step routes and scripts work. This is recorded as finding 18 in `docs/audit/AUDIT.md`. Say: "pipeline is not wired end to end yet; stages run individually."
* Neo4j projection is implemented but **not exercised**; the in-memory graph is what runs.
* Celery tasks exist, but no Redis worker is run locally.
* The system **runs locally**; hosting is planned.

---

## 3. Module 2 — Market intelligence

### 3.1 What M2 does

| Feature | How it works | Rule to remember |
|---|---|---|
| **Market data and provenance** | Each price/value carries a provenance class. A value derived from several inputs takes the **weakest** class. | Users can see how trustworthy a number is |
| **NSE trading calendar** | `services/market/calendar.py`, in IST | "Data as of" dates are real trading days |
| **EOD price refresh** | `price_refresh.py` is **idempotent**; `refresh_scheduler.py` runs it after **16:45 IST** only if `PRICE_REFRESH_ENABLED` is on | Off by default |
| **Parameter scorecard (Compare)** | `compare_service.py`, `parameters.py`, `formula_registry.py` | **No scores, no ranks, no "best stock"** — parameters side by side |
| **Insights** | `m2_comparison/insights.py`, deterministic `InsightEngine` | Plain facts from numbers |
| **Summary** | `llm/fact_pack.py` builds a fact pack → Groq, else Gemini, else template → `summary_validator.py` checks it | Failover order Groq → Gemini → template |
| **Filing Q&A** | Six routes in `m2_rag/router.py`; hybrid retrieval + graph (modes B0–B3 for ablation); `validator.py` post-checks | Answers cite page and quote |
| **Dashboard** | `market/dashboard_service.py` | Overview, sectors, movers |

Filing Q&A retrieval modes (`retriever.py`, used for ablation): **B0** dense search only, text chunks, no company filter; **B1** dense + company filter; **B2** adds BM25 keyword search fused with RRF and includes table chunks; **B3** (default) adds knowledge-graph evidence.

### 3.2 M2 file-by-file

| File | What it does |
|---|---|
| `services/market/calendar.py` | NSE calendar, IST |
| `services/market/price_refresh.py` | Idempotent EOD refresh, writes a run record |
| `services/market/refresh_scheduler.py` | Opt-in in-process scheduler |
| `services/market/real_prices.py` | Statistics only from real EOD bars (never the `demo-seed` rows) |
| `services/market/market_status.py` | Truthful data-status for the status bar and admin Data Sources page |
| `services/market/coverage.py`, `services/sector_groups.py` | Sector groups and filing coverage |
| `services/market/parameters.py`, `formula_registry.py` | The scorecard definitions and formulas |
| `services/market/compare_service.py` | Builds the comparison table |
| `services/market/dashboard_service.py` | Market overview |
| `services/m2_comparison/insights.py` | Deterministic insights |
| `services/llm/fact_pack.py` | Fact pack builder |
| `services/llm/{groq_client,gemini_client}.py`, `client_interface.py` | Model clients |
| `services/llm/summary_service.py` | Orchestrates failover |
| `services/llm/summary_validator.py` | Deterministic post-check (no new numbers, no advice) |
| `services/llm/template_summarizer.py` | Deterministic fallback summary |
| `services/m2_rag/company_resolver.py` | Which company, and is a filing available |
| `services/m2_rag/router.py` | Intent router, six routes |
| `services/m2_rag/retriever.py` | Hybrid retrieval, B0–B3 |
| `services/m2_rag/qa_service.py` | Orchestration |
| `services/m2_rag/validator.py` | Post-check |
| `scripts/{refresh_prices,ingest_price_history,import_universe,seed_corpus}.py` | Data scripts |

### 3.3 M2 API routes (`/v1`)

| Route | Purpose |
|---|---|
| `GET /market/status`, `/overview`, `/sectors`, `/movers` | Dashboard |
| `GET /instruments`, `/{id}`, `/{id}/summary` | Instruments and the validated summary |
| `POST /compare`, `/compare/summary`; `GET /compare/prices`, `/compare/shareholding` | Scorecard, summary, price chart, partial shareholding |
| `POST /chat/query` | Filing Q&A |
| `/companies/...` | Company page data |

### 3.4 Frontend for M1 + M2

`pages/Home.tsx`, `MarketsPage.tsx`, `Company.tsx`, `StockPage.tsx`, `Compare.tsx`, `Chat.tsx` (filing Q&A), and `pages/admin/Review.tsx`, `Ingest.tsx`, `Coverage.tsx`, `DataSources.tsx`, `Requests.tsx`, `Health.tsx`.

### 3.5 Known limits

* No live-model **latency** or **faithfulness** has been measured; failover was exercised with mocked clients.
* Prices are **end of day**, never real-time; the UI shows freshness warnings.
* Some companies show **partial shareholding** instead of full data; the page says so rather than hiding it.
* Compare deliberately never says "buy", "better" or "best".

---

## 4. Logging process

Implemented in `backend/app/core/logging.py` and `backend/app/core/middleware.py`. (This section documents what exists; it is not a new feature.)

1. **Start-up**: `lifespan()` in `main.py` calls `setup_logging(settings.LOG_LEVEL)`. `LOG_LEVEL` defaults to `INFO`.
2. **Format**: `StructuredJSONFormatter` writes one JSON object per line with `timestamp`, `level`, `logger`, `message`, `request_id`, `exception` and any extra fields.
3. **Request ID**: `RequestIdMiddleware` reads `X-Request-ID` from the request or creates one, stores it in the `request_id_ctx` ContextVar, and returns it in the response header. Every log line inside that request carries it. The same ID is in the **response envelope**, so a user-reported error can be traced.
4. **Loggers**: modules use `logging.getLogger(__name__)` under the `regintel.*` / `app.*` names (for example `entity_resolver.py` uses `logger = logging.getLogger(__name__)`).
5. **Errors**: `register_exception_handlers` (`core/errors.py`) turns exceptions into the standard error envelope; unexpected errors are logged with the exception text, and the client only gets a generic message.
6. **Rule**: **no secret, token, OTP code or password is ever logged** — only environment variable *names*.
7. **Audit trail beyond log lines** (stored in the database, which is what you show in a demo):
   * `extraction run` records (which chunks, which model, counts);
   * `validation_result` rows (which check passed/failed, with the diagnostic);
   * `review_decision` rows (who decided what, when) — exportable with `scripts/export_review_decisions.py`;
   * `outbox_event` rows with `PENDING / PROCESSED / FAILED`;
   * market refresh **run records** (`GET /admin/market/runs`).
8. **How to read a failure**: take the `request_id` from the error response → search the JSON log for it → follow the stack to the service file → check the matching `validation_result` or run record.

*Gaps to admit:* logs go to the console/file only; there is no central log store or alerting yet.

---

## 5. Admin section (M1 + M2 parts)

All admin routes sit behind `require_admin` (`api/v1/admin.py`, `admin_users.py`). Non-admins get an access-denied response; the debug router is mounted only when `ENVIRONMENT == "development"`.

| Admin page (`frontend/src/pages/admin/`) | What it is for | Backend route |
|---|---|---|
| **Overview** | Counts and health at a glance | `/admin/coverage` and related |
| **Ingest** | Start an ingestion of a filing | `POST /admin/ingest` |
| **Requests** | User requests for a company to be added | `GET /admin/ingestion-requests` |
| **Coverage** | Which companies have filings / facts | `GET /admin/coverage` |
| **Review** | Human review queue: accept, reject, edit, merge entity, pick conflict winner | `/review/items`, `/items/{id}/decision` |
| **Data Sources** | Truthful market data status and refresh runs | `GET /admin/network-status`, `/admin/market/runs`, `POST /admin/market/refresh` |
| **Health** | Service status | `/health` |
| *Users, Glossary, Terms feedback, Terms usage, Unknown terms* | Belong to the M3 + M4 pair | see the other guide |

**Admin safety rules** (user management, `services/auth/admin_users.py`): an admin cannot change their own role, disable themselves or delete themselves; the last active admin can never be demoted, disabled or deleted.

**Demo order for the admin console**: Coverage → Ingest (explain, do not run live unless prepared) → Review (open one item, show evidence, make a decision) → Data Sources (show the last refresh run).

> LLM calls: the Ingest, Compare-summary and Filing-Q&A routes can call Groq/Gemini. Do not trigger them in a demo unless the keys are intended to be on. Blank the keys to run on templates only.

---

## 6. Presentation — what to say

### 6.1 Rules for both of you
* One sentence per idea. Numbers: say them exactly as in section 2.2 and 7.
* Never say "accurate", "99%" or any extraction score. Say "the evaluation is prepared and pending".
* Never say the platform gives advice. It "shows evidence and parameters; it does not rank or recommend".
* Hand-offs: finish with a link sentence to the next speaker.

### 6.2 Parth — script (about 3–4 minutes, M1 validation side)

**Opening (slides 1–3).**
"Good morning. Our project is RegIntel Finance. The problem is simple: facts about Indian companies sit inside very long filings such as DRHPs and annual reports, and general chatbots answer without showing where a fact came from. Our design rule is that nothing is shown unless we can point to the page and the exact quote."

**M1 pipeline (slide 8).**
"This is Module 1. A filing is hashed, parsed, chunked and indexed. A language model is then asked a narrow question: which of six relation types does this passage state, and what is the exact quote? We only allow six relations: owns, promoter of, subsidiary of, supplies to, audits and lends to.
The model's answer is a proposal. First, the quote must be a verbatim substring of the chunk, otherwise it is dropped. Then entity resolution: exact ID or approved alias is automatic; a fuzzy match is only a suggestion and always goes to a human.
Then six deterministic checks: entities present, relation cue present and no negation, allowed type combination, numbers consistent, dates valid, and conflicts across versions flagged rather than overwritten. Only a fact that passes is accepted. Anything doubtful goes to the review queue with optimistic locking."

**Honest evaluation (slide 14, your part).**
"We prepared a 48-relation gold set from three RHPs and locked the protocol. The run is pending. We withdrew earlier numbers because our harness built predictions from the gold data, which would not be a fair test. So we do not claim an extraction score today."

**Individual contribution (slides 20–21).**
"I designed entity resolution, the six checks, the review queue, and the evaluation protocol and gold set. Financial figures are not from the LLM; they come from a page-verified importer, which Yash will describe."

**Likely questions**
* *Why not trust the model?* — Models can invent a quote; the verbatim guard and six checks catch that.
* *Why not auto-merge similar names?* — Two companies can have near-identical names; a wrong merge corrupts the graph, so a person decides.
* *What accuracy?* — Pending, and why.

### 6.3 Yash — script (about 4–5 minutes, ingestion and M2)

**Literature, gaps, requirements, architecture (slides 4–7).**
"Existing work improves retrieval for finance question answering, but few systems combine Indian regulatory filings, a no-advice design and per-user privacy. That is a gap in the literature we reviewed, not a claim that nobody has any of these. Our architecture is a React client, a FastAPI service, a SQLite store, and a guarded layer for models."

**Ingestion and indexing (slide 10).**
"Each file is identified by its SHA-256 hash, so duplicates cannot exist, and newer filings link into a version lineage. We parse with pdfplumber and fall back to OCR for scanned pages. Chunks are about 400 tokens, at most 600, with 50 overlap. Tables are kept together, up to 25 rows, with the header repeated. Search fuses dense bge-small embeddings and lexical search with reciprocal rank fusion."

**Guarded generation (slide 9).**
"For summaries we build a fact pack from our own data. A model — Groq first, then Gemini — may only reword it. A validator checks that no new number or advice appears. If it fails, a deterministic template is shown."

**Company intelligence and market (slides 12–13, with Shreya on the UI).**
"We cover 33 companies in 12 sectors with 506 accepted facts and 86,485 daily price bars. Financial figures come from a page-verified annual-report importer, 379 facts, not the LLM. Compare shows parameters side by side with no scores or ranks. Prices are end of day, and the calendar uses NSE trading days in IST."

**Individual contribution (slides 20–21).**
"I built the filing registry, parsing and indexing, the importer, the graph, the market data and calendar, compare, and filing Q&A."

**Likely questions**
* *Why no ranking in Compare?* — It would become advice, which we avoid by design.
* *Is the graph in Neo4j?* — The Neo4j path is implemented; the in-memory graph rebuilt from SQL is what runs.
* *Does it run in the cloud?* — It runs locally; hosting is planned.
* *Is the ingestion one-click?* — Stages run individually; the one-call orchestrator is a known issue.

### 6.4 Live demo (shared, 3 minutes)
1. Company page → click a fact → evidence panel (page, quote, bbox).
2. Graph view of the company.
3. Compare two companies → show provenance and "no ranking".
4. Filing Q&A question → answer with citations (only if keys are intentionally on, otherwise show the template path).
5. Admin → Review → one decision.

---

## 7. Numbers cheat sheet (M1 + M2)

| Item | Value |
|---|---|
| Companies / sectors | 33 / 12 |
| Accepted facts | 506 |
| Importer facts (annual reports) | 379 |
| Daily price bars | 86,485 |
| Chunk size | target 400, max 600, overlap 50; tables ≤ 25 rows |
| Embedding | bge-small-en-v1.5, 384-d |
| RRF constant | k = 60 |
| Relation types | 6 |
| Deterministic checks | 6 (C1–C6) |
| Gold set | 48 relations, 3 RHPs — evaluation **pending** |
| Backend tests | 652 of 655 loadable pass |
| REST operations under `/v1` | 112 |
| Refresh schedule | after 16:45 IST, opt-in |

---

## 8. Slide distribution — this pair's slides (deck: `docs/paper/RegIntel_Finance_Endterm_PPT.pptx`, 25 slides)

Full four-person split is in the other guide; the table below is the whole deck so both files agree.

| # | Slide | Speaker | Say |
|---|---|---|---|
| 1 | Title | Parth | Team, guide, project name |
| 2 | Agenda | Parth | Four modules, flow of the talk |
| 3 | Problem statement | Parth | Facts buried in filings; no provenance in chatbots |
| 4 | Literature survey | **Yash** | Finance RAG, extraction benchmarks, learning |
| 5 | Research gaps and objectives | **Yash** | Gaps are about the reviewed literature |
| 6 | Requirements | **Yash** | Functional and non-functional list |
| 7 | High-level architecture | **Yash** | Client, API, store, guarded layer |
| 8 | Extraction pipeline (M1) | **Parth** | Section 6.2 |
| 9 | Guarded AI generation | **Yash** | Fact pack → model → validator → template |
| 10 | Algorithms and techniques | **Parth** (checks, resolution) + **Yash** (hybrid retrieval) | Split the slide by half |
| 11 | Technologies used | Shreya | Frontend row; Yash adds backend/data row if asked |
| 12 | Company intelligence | **Yash** | 33 companies, 12 sectors |
| 13 | Home and market overview | Shreya (UI) — **Yash** answers data questions | |
| 14 | Testing: measured results | Artham; **Parth** says the extraction-pending paragraph | |
| 15 | Verification summary | Artham | |
| 16 | Deployment | Artham | |
| 17 | Security and maintenance | Artham | |
| 18 | Source code, style, ethics | Artham | |
| 19 | Team coordination | Shreya | |
| 20 | Individual aim | **Parth**, **Yash** (one minute each) | |
| 21 | Individual contribution | **Parth**, **Yash** | |
| 22 | Publication details | Shreya | |
| 23 | Future aspects | Artham; **Parth** adds the evaluation run | |
| 24 | References | Not presented | |
| 25 | Thank you / demo | Shreya hosts; demo section 6.4 shared | |

**Count for this pair:** Parth speaks on 1, 2, 3, 8, 10 (half), 14 (part), 20, 21, 23 (part). Yash speaks on 4, 5, 6, 7, 9, 10 (half), 12, 20, 21.

> Note: slides 20 and 21 in the deck are still written per module (M1 Parth, M2 Yash, M3 Shreya, M4 Artham). If you present the pair split, update those two slides so each pair member's text matches sections 0 and 6.

---

## 9. Where to look: tests, evaluation, docs

* Tests: `backend/tests/api/` (`test_filings`, `test_parsing`, `test_indexing`, `test_extraction`, `test_entities`, `test_validation`, `test_review`, `test_graph_projection`, `test_m1_vertical_slice_e2e`, `test_m1_12_coverage_onboarding`, `test_m2_4_summary`, `test_m2_5_chat`, `test_m2_7_dashboard`) and `backend/tests/unit/` (`test_compare_*`, `test_m2_4c_insights`, `test_m2_4e_summary`, `test_fix2_market_refresh`, `test_import_annual_report_figures`, `test_provenance_values`).
* Evaluation: `eval/` (gold data, `run_eval.py`, `metrics.py`, `FROZEN.md`, `REPORT.md`, `m1_real/`).
* Docs: `docs/M1_CONTRACT.md`, `M1_REPORT.md`, `M2_CONTRACT.md`, `M2_REPORT.md`, `CODE_MAP.md`, `docs/audit/AUDIT.md`.
* Run it: see `README.md` and `docs/RUN_NOTES.md`.
