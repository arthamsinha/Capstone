# Module 4 — Virtual Portfolio Simulation (how it works)
Original owner: Artham Sinha. Now co-owned by Artham and Shreya (Artham leads the portfolio and platform).
Related guides: `docs/TEAM_M3_M4_Shreya_Artham.md`, `docs/EXAMINER_QA_Whole_Project.md`, `docs/M4_CONTRACT.md`, `docs/M4_REPORT.md`.

## 1. Purpose
Let a learner practise with **virtual** money. No broker, no real orders, no advice. Everything the learner sees is computed from an auditable ledger.

## 2. Core mechanics
| Piece | File | Behaviour |
|---|---|---|
| Portfolio and orders | `services/m4_portfolio/order_service.py` (`OrderExecutionEngine`) | Create, preview, execute, list, delete; **row-locked** execution |
| Ledger | `models/portfolio.py` (`ledger_entry`) | Double-entry, **append-only** via ORM hooks and DB triggers |
| Cash rule | order engine | BUY: cash − q·p − fee ≥ 0, never negative |
| Fee | order engine | `round(0.001·q·p + 20, 0.01)` |
| Quotes | `quote_service.py` | Dated quote; one adjusted total-return series for execution, valuation and analytics (no dividend double-counting) |
| Analytics | `analytics_service.py` | Equity curve, return, volatility (≥ 3 returns), max drawdown, HHI concentration |
| Allocation | analytics | Hare–Niemeyer rounding so weights total exactly 100 |
| Replay | `simulation_clock.py`, `scenario_service.py` | `get_view_date` lets a learner replay a past date |
| Behaviour | `behaviour_service.py` | Descriptive trading patterns |
| Attribution | `attribution_service.py` | Return sources and baselines |
| Decision journal | `order_decision_snapshot` | Why the learner traded, with context |
| Debrief | `debrief_service.py` | Session narrative, validated, template fallback |
| Extras | `goals_service.py`, `stress_service.py`, `report_service.py` | Practice goals, hindsight stress view, printable report |

## 3. Order lifecycle
Preview (fee and cash after, no write) → execute (lock rows, check cash and holdings, write order + balanced ledger entries + holding update + decision snapshot in one transaction) → analytics read from the ledger. Duplicate submissions return the existing order (idempotent handling in `execute_order`).

## 4. Debrief pipeline (guarded generation)
Facts from the ledger → fact pack → model only if allowed (per-user rate limit) → `DebriefValidator` checks six things: required sections, length limits, banned phrases, glossary term IDs on a whitelist, citation and numeric reconciliation, polarity of comparison words → if any fails, `build` the deterministic template debrief. Stored in `session_debrief` with its source.

## 5. Tech stack
FastAPI, SQLAlchemy (sync session in the engine), SQLite with triggers, Python `Decimal`, React + ECharts for tabs and charts.

## 6. Data model
`portfolio`, `order`, `ledger_entry`, `holding`, `session_debrief`, `order_decision_snapshot` (`models/portfolio.py`).

## 7. API (`/v1/portfolios`)
Create/list portfolio; `GET /quote/lookup`; `GET|DELETE /{id}`; `GET /{id}/orders`; `POST /{id}/orders/preview`; `POST /{id}/orders`; `GET /{id}/analytics|equity-curve|behaviour|attribution|decisions|export|goals|stress-test|report`; `POST /{id}/debrief`; `GET /{id}/debriefs`; `DELETE /{id}/debriefs/{debrief_id}`.

## 8. Frontend
`pages/Portfolio.tsx`, `PortfolioPage.tsx`; `components/portfolio/`: header, tabs, `HoldingsTable`, `OrdersTable`, `OrderTicketModal`, `CreatePortfolioModal`, `AnalyticsTab`, `BehaviourTab`, `AttributionTab`, `DecisionsTab`, `DebriefPanel`, `ExtrasTab`, `PracticeGoalsWidget`, `HindsightStressWidget`, `WhatWasSentDrawer`, `GlossaryExplainModal`.

## 9. Security and ownership
Portfolios are owner-scoped (`db/owner_scope.py`): a foreign ID returns 404; 23 of 23 cross-user attempts were blocked in tests. Auth: bcrypt cost 12, 15-minute JWT, rotating hashed refresh tokens (see `services/auth/`).

## 10. Logging and audit
JSON logs with `request_id`; the ledger itself is the audit trail; `order_decision_snapshot` and `session_debrief` record decisions and narratives; the "What was sent" drawer shows exactly what a model would receive. No secrets in logs.

## 11. Admin touchpoints
No dedicated M4 admin page; portfolio data is user-scoped. Admin Users (platform) can inspect and manage accounts under the safety rules (no self-demotion, last admin protected).

## 12. Scripts
`seed_m4_demo.py` (demo data).

## 13. Tests
`tests/unit/`: `test_m4_1_ledger_schema`, `test_m4_2_order_engine`, `test_m4_3_analytics`, `test_m4_4a_behaviour`, `test_m4_4b_debrief`, `test_m4_5_acceptance`, `test_m4_8_return_attribution`, `test_m4_9_decision_journal`, `test_m4_10_optional_extras`, `test_m4_11_acceptance`; `tests/api/test_owner_isolation`.

## 14. Limits
Replay clock gaps: some analytics, behaviour and order dates do not all use `get_view_date`. Debriefs were exercised through mocked model clients only; 20 of 20 template debriefs pass the validator and an injected invented figure is rejected, but live-model quality and latency are not measured. Not a trading platform.

## 15. Two-minute explanation
"Module 4 is a virtual portfolio. Each order writes balanced entries to an append-only ledger, enforced in code and by database triggers. The engine locks rows so two orders cannot spend the same cash, charges one fee rule, and never lets cash go negative. Analytics come from the ledger with exact decimal maths, a learner can replay a past date, and a debrief explains the session, checked by six rules with a template fallback. Data is private to the owner."
