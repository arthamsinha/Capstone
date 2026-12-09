# Module 1 — Filing Intelligence (how it works)
Original owner: Parth Pandya. Now co-owned by Parth and Yash (Parth leads extraction and validation, Yash leads ingestion, indexing, importer and graph).
Related guides: `docs/TEAM_M1_M2_Parth_Yash.md`, `docs/EXAMINER_QA_Whole_Project.md`, `docs/M1_CONTRACT.md`, `docs/M1_REPORT.md`.

## 1. Purpose
Turn regulatory PDFs (DRHP, RHP, prospectus, annual report) into **validated, evidence-bound facts**: each fact points to a document version, page, verbatim quote and bounding box. Every other module reads from this store.

## 2. End-to-end flow
```
Upload ─► Registry ─► Parse ─► Chunk ─► Index ─► LLM candidates ─► Quote guard
                                                         │
Graph ◄─ Outbox ◄─ Review ◄─ Six checks ◄─ Entity resolution ◄──┘
```
1. **Registry** (`services/m1_ingestion/registry_service.py`, `storage.py`): SHA-256 of the file bytes is its identity. Same bytes = same record. A newer filing for the same company becomes a new *version* in a lineage.
2. **Parse** (`parsing_service.py`): pdfplumber extracts page text, tables and word boxes; pages without a text layer use Tesseract / RapidOCR. Output keeps `page` and `bbox` per block.
3. **Chunk** (`chunking_service.py`): section-aware; target 400 tokens, max 600, overlap 50; tables up to 25 rows with the header row repeated.
4. **Index** (`embedding_service.py`): bge-small-en-v1.5 embeddings (384-d) plus lexical search; M2 later fuses them with Reciprocal Rank Fusion (k = 60).
5. **Candidates** (`m1_extraction/gemini_service.py`, prompt `prompts/extract_v1.md`): Gemini sees one chunk and the closed relation list and returns schema-constrained JSON. Closed set: OWNS, PROMOTER_OF, SUBSIDIARY_OF, SUPPLIES_TO, AUDITS, LENDS_TO. Unclear = extract nothing.
6. **Quote guard** (`guard_service.py`): each candidate's `evidence_quote` must be a verbatim substring of the chunk, else it is dropped.
7. **Entity resolution** (`entity_resolver.py`, `normalizer.py`, `type_guard.py`): exact CIN/ISIN → exact approved alias → RapidFuzz suggestion (always goes to review, never auto-merged) → new pending entity. A PERSON cannot fill a COMPANY slot.
8. **Six checks** (`m1_validation/checks.py`, `validation_service.py`): C1 entities in passage; C2 relation cue present, negation absent; C3 allowed type triple; C4 numeric consistency (%, ≤ 100, number in text); C5 temporal consistency; C6 conflict across versions. Only passing facts become `ACCEPTED`.
9. **Review** (`m1_review/review_service.py`): uncertain items wait for a human; optimistic locking stops overwrites.
10. **Outbox and graph** (`m1_graph/*`): accepting a fact writes an `outbox_event` in the same transaction; a worker projects it to the graph. The graph can be rebuilt from SQL (`scripts/rebuild_graph.py`).

## 3. Financial figures are not from the LLM
`backend/app/scripts/import_annual_report_figures.py` loads page-verified figures (379 facts). The LLM path is for relations only. Current data: 33 companies, 12 sectors, 506 accepted facts.

## 4. Tech stack
FastAPI, Pydantic v2, SQLAlchemy 2, SQLite (Postgres/pgvector types in models), pdfplumber, Tesseract/RapidOCR, bge-small-en-v1.5, RapidFuzz, Gemini (schema output), in-memory graph (Neo4j writer implemented, not exercised), Celery tasks (no Redis worker run locally), React + Cytoscape.js for the graph UI.

## 5. Data model (`backend/app/models/`)
`filings.py`, `parsing.py` (pages, blocks, tables), `indexing.py` (`chunk`, embeddings), `extraction.py` (runs, `CandidateFact`), `entities.py` (entities, aliases, resolution decisions), `validation.py` (`fact`, `evidence`, `fact_evidence`, `validation_result`, `outbox_event`), `review.py` (`review_item`, `review_decision`), `graph.py`.
Fact status: CANDIDATE, ACCEPTED, REJECTED, CONFLICT, NEEDS_REVIEW. Review actions: ACCEPT, REJECT, EDIT_AND_ACCEPT, MERGE_ENTITY, APPROVE_ALIAS, REJECT_ALIAS, PICK_CONFLICT_WINNER, KEEP_BOTH.

## 6. API (`backend/app/api/v1/`)
`filings.py` (upload, read PDF/page/table, parse, index), `extraction.py` (`GET /extraction-runs/{id}`), `review.py` (items, decision, sync), `facts.py`, `evidence.py`, `entities.py`, `companies.py`, `ingestion_requests.py`, `jobs.py`, admin ingest in `admin.py`.

## 7. Frontend
Company page and graph (`pages/Company.tsx`), evidence panel, admin `Review.tsx`, `Ingest.tsx`, `Coverage.tsx`, `Requests.tsx`.

## 8. Logging and audit
Structured JSON logs with `request_id` (see core files). Database audit: extraction runs, `validation_result` (which check, why), `review_decision`, `outbox_event` (PENDING/PROCESSED/FAILED). `scripts/export_review_decisions.py` exports decisions.

## 9. Admin touchpoints
Ingest, Requests, Coverage, Review (all behind `require_admin`).

## 10. Scripts
`batch_ingest.py`, `ingest_real_downloaded_pdf.py`, `import_annual_report_figures.py`, `import_universe.py`, `load_company_registry.py`, `rebuild_graph.py`, `eval_m1_4_candidates.py`, `eval_m1_5_resolution.py`, `eval_m1_6_validation.py`, `seed_corpus.py`.

## 11. Tests and evaluation
`backend/tests/api/`: `test_filings`, `test_parsing`, `test_indexing`, `test_extraction`, `test_entities`, `test_validation`, `test_review`, `test_graph_projection`, `test_m1_vertical_slice_e2e`, `test_m1_12_coverage_onboarding`. Evaluation material in `eval/` (48-relation gold set, locked protocol, `run_eval.py`, `metrics.py`).

## 12. Limits (state honestly)
- LLM extraction accuracy **pending**; earlier simulated scores withdrawn.
- One-call `pipeline_service.py` does not run end to end (chunk and extract calls use outdated signatures); stages run individually. Recorded in `docs/audit/AUDIT.md`.
- Neo4j not exercised; Celery needs Redis; runs locally.

## 13. How to explain it in two minutes
"A filing is hashed, parsed, chunked and indexed. A model proposes relations with exact quotes from a closed list of six. We drop any quote that is not verbatim, resolve entities by ID and approved alias only, run six deterministic checks, and send anything doubtful to a human. Accepted facts update a graph through an outbox. Financial figures come from a page-verified importer, not the model. The extraction accuracy evaluation is prepared but pending."
