# Module 2 — Market Intelligence (how it works)
Original owner: Yash Parkhi. Now co-owned by Yash and Parth (Yash leads market intelligence).
Related guides: `docs/TEAM_M1_M2_Parth_Yash.md`, `docs/EXAMINER_QA_Whole_Project.md`, `docs/M2_CONTRACT.md`, `docs/M2_REPORT.md`.

## 1. Purpose
Show what is known about a company and market **without advice**: end-of-day prices, a parameter scorecard to compare companies, validated summaries, and filing question answering with citations.

## 2. Features and how each works
| Feature | Mechanism | Key rule |
|---|---|---|
| Provenance | Each value carries a class; a derived value takes the **weakest** input class | Users see how trustworthy a number is |
| NSE calendar | `services/market/calendar.py`, IST | Dates are real trading days |
| Price refresh | `price_refresh.py` idempotent; `refresh_scheduler.py` after 16:45 IST, only if `PRICE_REFRESH_ENABLED` | Off by default; run record kept |
| Real-price stats | `real_prices.py` uses only real EOD bars (never `demo-seed`) | |
| Status | `market_status.py` gives truthful data status for the status bar and admin Data Sources | |
| Dashboard | `dashboard_service.py`: overview, sectors, movers | |
| Compare | `compare_service.py`, `parameters.py`, `formula_registry.py` | **No scores, no ranks, no "best"** |
| Insights | `m2_comparison/insights.py` deterministic InsightEngine | Facts from numbers |
| Summary | `llm/fact_pack.py` → Groq → Gemini → template, checked by `summary_validator.py` | Model only rewords a fact pack |
| Filing Q&A | `m2_rag/` router, retriever, qa_service, validator | Answers cite page and quote |
| Coverage | `coverage.py`, `sector_groups.py` | Which companies have filings |

## 3. Summary pipeline (guarded generation)
Fact pack built from our database → try Groq → on error/invalid try Gemini → on error/invalid use `template_summarizer.py` → validator checks numbers and advice wording at each step. A model sentence reaches the user only if it passes.

## 4. Filing Q&A pipeline
1. `company_resolver.py`: which company, and is a filing available.
2. `router.py`: rule-based classifier into six routes.
3. `retriever.py`: ablation modes B0 dense text only; B1 + company filter; B2 + BM25 keyword search fused by RRF (k = 60) and table chunks; B3 (default) + knowledge-graph evidence.
4. `qa_service.py` composes the answer with citations.
5. `validator.py` post-checks it.

## 5. Tech stack
FastAPI, SQLAlchemy, SQLite, bge-small embeddings, BM25/lexical, RRF, Groq and Gemini clients behind `llm/client_interface.py`, ECharts and React for charts and pages.

## 6. Data model
`models/instruments.py`, `market.py`, `metrics.py`, `sanity.py`, plus M1 facts and chunks read for Q&A. Data: 33 companies in 12 sectors, 86,485 daily bars.

## 7. API (`/v1`)
`GET /market/status|overview|sectors|movers`; `GET /instruments`, `/{id}`, `/{id}/summary`; `POST /compare`, `/compare/summary`; `GET /compare/prices`, `/compare/shareholding`; `POST /chat/query`; admin `GET /admin/market/runs`, `POST /admin/market/refresh`, `GET /admin/network-status`.

## 8. Frontend
`Home.tsx`, `MarketsPage.tsx`, `StockPage.tsx`, `Compare.tsx`, `Chat.tsx`, admin `DataSources.tsx`, `Coverage.tsx`.

## 9. Logging and audit
JSON logs with `request_id`. Refresh run records show each price refresh. LLM failures are logged and trigger fallback; no keys are ever logged.

## 10. Admin touchpoints
Data Sources (status, runs, manual refresh), Coverage. Manual refresh and summary/Q&A routes may call external services; keep keys blank for template-only runs.

## 11. Scripts
`refresh_prices.py`, `ingest_price_history.py`, `import_universe.py`, `seed_all_20_companies.py`, `eval_summary.py`, `eval_chat.py`.

## 12. Tests
`tests/unit/`: `test_compare_prices_adjustment`, `test_compare_real_values`, `test_m2_4c_insights`, `test_m2_4e_summary`, `test_fix2_market_refresh`, `test_fix3_summary_sources`, `test_provenance_values`, `test_sector_groups`. `tests/api/`: `test_m2_4_summary`, `test_m2_5_chat`, `test_m2_7_dashboard`.

## 13. Limits
Prices are end of day only; some companies have partial shareholding (shown as such); no live-model latency or faithfulness measured (failover tested with mocks); runs locally.

## 14. Two-minute explanation
"Module 2 shows markets and companies without advice. Prices come from end-of-day bars on NSE trading days, refreshed idempotently. Compare puts parameters side by side with provenance and never ranks. Summaries are built from a fact pack that a model may only reword; a validator decides, and a template is the fallback. Filing Q&A retrieves with dense plus keyword search fused by RRF and graph evidence, and every answer cites a page and quote."
