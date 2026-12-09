# RegIntel Finance — Module 3 + Module 4 Guide
**For: Shreya Pawar (lead: tutor and interface) and Artham Sinha (lead: portfolio and platform)**
Guide: Dr. Sarika Bobde. Last checked against the repository on 2026-12-02.

> Paths are relative to the repo root. `backend/app/...` is the FastAPI code, `frontend/src/...` the React code.
> Where something is not finished or not measured, this guide says so. Say the same thing in the viva.

---

## 0. The one-minute picture

RegIntel Finance is an **evidence-grounded** platform. Its rule is **guarded generation**: a model may only *reword* facts we already hold, a **deterministic validator** decides whether the wording is allowed, and a **template** is shown if it is not. Module 3 teaches finance terms; Module 4 lets a learner practise with a **virtual** portfolio. Neither gives investment advice.

| Module | Job | Owners |
|---|---|---|
| M1 Filing intelligence | PDFs → validated facts | Parth + Yash |
| M2 Market intelligence | Prices, compare, filing Q&A | Parth + Yash |
| **M3** Learning | Glossary, worked examples, tutor chatbot | Shreya + Artham |
| **M4** Portfolio simulation | Ledger, orders, analytics, debrief, replay | Shreya + Artham |
| **Platform** | Accounts, security, API shell, CI, shared documents | Artham |

**Who leads what inside the pair**

| Person | Lead area | Files to know best |
|---|---|---|
| Shreya | M3 tutor + glossary + M3 evaluation; UI for the tutor and portfolio pages | `services/m3_learning/*`, `config/` glossary files, `frontend/src/pages/{Terms,Portfolio,PortfolioPage,Chat}.tsx`, `components/{terms,portfolio}/*`, `scripts/evaluate_m3_chatbot.py` |
| Artham | M4 ledger, orders, analytics, debrief, replay clock; accounts, security, API, CI, shared documents | `services/m4_portfolio/*`, `models/portfolio.py`, `services/auth/*`, `services/email/*`, `core/*`, `db/*` |

Both of you must be able to explain the other's part at overview level (sections 1, 2.1, 3.1 and 6 are the shared story).

---

## 1. Tech stack (M3 + M4 + platform)

| Layer | Technology | Why it is there |
|---|---|---|
| API | **FastAPI** (Python 3.12), Pydantic v2 | Typed contracts; shared response envelope with request ID |
| Database | **SQLite** (`data/regintel.db`), SQLAlchemy 2 | Local-first; same models can move to PostgreSQL |
| Money maths | Python **`Decimal`** | No floating-point rounding in cash, fees or worked examples |
| Ledger integrity | **ORM hooks + database triggers** | Entries can be appended, never edited or deleted |
| Concurrency | Row-locked order engine | Two orders cannot spend the same cash |
| Allocation rounding | **Hare–Niemeyer** (largest remainder) | Weights sum to exactly 100 |
| LLM (M3) | **Gemini**, optional | Only paraphrases a term explanation |
| LLM (M4) | Debrief generation with template fallback | Narrative of a session |
| Passwords | **bcrypt**, cost 12; length policy + blocklist | NIST SP 800-63B style |
| Sessions | **HS256 JWT**, 15-minute access token kept in memory; **rotating hashed refresh tokens** with family revocation | Stolen refresh token is detectable |
| Email OTP | **HMAC-SHA256** one-time codes by email | Sign-up verification, password reset |
| Rate limits | Fixed-window limits stored in the database | Works on SQLite, no Redis |
| Frontend | React 18, TypeScript 5, Vite 5, Tailwind 3, ECharts | Tutor, portfolio, account, admin |
| Tests | pytest (652 of 655 loadable pass), Vitest | See section 9 |

---

## 2. Module 3 — Learning (glossary and tutor)

### 2.1 What M3 does

| Feature | How it works | Rule to remember |
|---|---|---|
| **Glossary** | **78 terms**, each with a definition, formula, and links to related terms (`glossary_service.py`, table `glossary_term`) | Terms are written by us and approved in the admin console |
| **Context resolver** | Finds the real company figures behind a worked example (`context_resolver.py`) | Examples use our own data |
| **Worked examples** | `example_engine.py`, **Decimal** arithmetic | The numbers are computed, not generated |
| **Paraphrase (optional)** | `paraphrase_service.py`: Gemini rewrites the explanation; `TermParaphraseValidator` checks numbers and banned phrases; on failure a template is used (`build_template_fallback`) | Model can reword, never add a number |
| **Tutor chatbot** | `chatbot_service.py`: pre-process → classify intent → route → compose → validate | **Ten intents**; advice and prediction requests are **redirected without calling a model** |
| **PII masking** | `chat_preprocessor.py` masks personal data before anything is stored or sent | No raw PII to a model |
| **Chat validator** | `chat_validator.py`: numbers in the reply must match allowed values | Fails closed to a template |
| **Unknown terms** | Terms users ask about that we lack go to a queue; admin can draft and approve them (`glossary_editing.py`) | The glossary grows under human control |

Tutor flow in one line: *user message → mask PII → intent → (advice/prediction → fixed redirect, no model) → glossary / example lookup → optional paraphrase → validator → answer or template.*

### 2.2 M3 file-by-file

| File | What it does |
|---|---|
| `services/m3_learning/glossary_service.py` | Loads and serves glossary terms |
| `services/m3_learning/context_resolver.py` | Resolves which company/figure a question refers to; builds example context |
| `services/m3_learning/example_engine.py` | Deterministic worked examples |
| `services/m3_learning/paraphrase_service.py` | Optional Gemini paraphrase + validator + template fallback |
| `services/m3_learning/chat_preprocessor.py` | Cleaning, PII masking, intent signals |
| `services/m3_learning/chatbot_service.py` | Orchestrates the whole tutor |
| `services/m3_learning/chat_validator.py` | Deterministic post-check of the reply |
| `services/m3_learning/glossary_editing.py` | Admin edits and drafts from unknown terms |
| `models/glossary.py`, `models/chat.py` | Tables `glossary_term`, `chat_session`, `chat_message`, `unknown_term` |
| `api/v1/glossary.py`, `api/v1/terms.py` | Routes |
| `scripts/draft_glossary.py`, `evaluate_m3_chatbot.py`, `aggregate_expert_review.py`, `aggregate_usefulness_survey.py`, `audit_privacy_payloads.py` | Glossary drafting, evaluation and privacy audit |
| `eval/m3_*` | Expert review, usefulness survey, faithfulness benchmark, privacy audit outputs |

### 2.3 M3 API routes (`/v1`)

| Route | Purpose |
|---|---|
| `GET /glossary`, `/glossary/{term_id}` | Public glossary |
| `GET /terms`, `/terms/{term_id}` | Terms with user context |
| `POST /terms/explain` | Explain a term |
| `POST /terms/example`, `GET /terms/{id}/example-options` | Worked examples |
| `POST /terms/chat`; `GET /terms/chat/sessions`, `/sessions/{id}`; `PATCH`, `DELETE` | Tutor sessions (owner-scoped) |
| `POST /terms/chat/messages/{id}/feedback` | Thumbs up/down |
| `DELETE /terms/chat/sessions` | Delete all my sessions |

### 2.4 M3 frontend

`pages/Terms.tsx`, `components/terms/TermPopover.tsx` (hover definitions anywhere in the app), `components/terms/ExampleCardView.tsx`, and the tutor panel. Admin: `GlossaryAdmin.tsx`, `UnknownTermsAdmin.tsx`, `TermsFeedbackAdmin.tsx`, `TermsUsageAdmin.tsx`.

### 2.5 What has and has not been measured (be exact)

* **Tests pass** for glossary, examples, paraphrase fallback, chatbot and resilience drills (`tests/unit/test_m3_*`).
* The "definition test" verifies that an answer is **generated**. The **faithfulness of LLM-paraphrased answers has not been measured**.
* Failover drills used **mocked** model clients; **live-model latency was not measured**.
* Expert-review and usefulness-survey files exist in `eval/`; present only what those files actually contain, and describe sample size honestly.

---

## 3. Module 4 — Virtual portfolio simulation

### 3.1 What M4 does

| Feature | How it works | Rule to remember |
|---|---|---|
| **Portfolio** | A learner creates a virtual portfolio with starting cash | No real money, no broker |
| **Double-entry ledger** | Each order writes balanced entries to `ledger_entry` | **Append-only**: ORM hooks and DB triggers block update/delete |
| **Order engine** | `order_service.py`, row-locked; preview then execute; cash cannot go negative | BUY: cash' = cash − q·p − fee ≥ 0 |
| **Fee** | `fee = round(0.001 · q · p + 20, 0.01)` | One flat rule, shown in the preview |
| **Prices** | `quote_service.py` returns a **dated** quote; one adjusted total-return series is used for execution, valuation and analytics | Avoids dividend double-counting |
| **Analytics** | equity curve, return, volatility (needs ≥ 3 returns), max drawdown, HHI concentration (`analytics_service.py`) | Computed from the ledger |
| **Allocation** | Hare–Niemeyer rounding | Percentages add to exactly 100 |
| **Replay clock** | `simulation_clock.get_view_date` and `scenario_service.py` let a learner replay a past date | Orders and views use the replay date |
| **Behaviour** | `behaviour_service.py`: trading patterns | Descriptive, not advice |
| **Attribution** | `attribution_service.py`: return attribution and baselines | |
| **Decision journal** | `order_decision_snapshot` stores why a learner traded | |
| **Debrief** | `debrief_service.py`: session narrative, **six deterministic checks**, template fallback | Required sections present, length limits, banned phrases, glossary term IDs on a whitelist, citation + numeric reconciliation, polarity of comparison words (`DebriefValidator` in `debrief_service.py`) |
| **Extras** | goals (`goals_service.py`), hindsight stress view (`stress_service.py`), printable report (`report_service.py`) | |

Debrief flow: *facts from the ledger → fact pack → model (if allowed) → six post-checks → show; on any failure, deterministic template.* Per-user rate limits apply (`_check_user_rate_limit`).

### 3.2 M4 file-by-file

| File | What it does |
|---|---|
| `services/m4_portfolio/order_service.py` | `OrderExecutionEngine`: create/get/list/delete portfolio, preview, execute, decisions |
| `services/m4_portfolio/quote_service.py` | Dated quote adapter |
| `services/m4_portfolio/analytics_service.py` | Valuation and analytics |
| `services/m4_portfolio/attribution_service.py` | Attribution and baselines |
| `services/m4_portfolio/behaviour_service.py` | Behaviour analytics |
| `services/m4_portfolio/debrief_service.py` | Debrief generation, validator, template |
| `services/m4_portfolio/goals_service.py` | Practice goals library |
| `services/m4_portfolio/stress_service.py` | Hindsight stress view |
| `services/m4_portfolio/report_service.py` | Printable teacher / self-review export |
| `services/m4_portfolio/scenario_service.py`, `simulation_clock.py` | Replay controller and date resolution |
| `models/portfolio.py` | Tables `portfolio`, `order`, `ledger_entry`, `holding`, `session_debrief`, `order_decision_snapshot` |
| `api/v1/portfolios.py` | All portfolio routes |
| `db/owner_scope.py`, `services/auth/ownership.py` | Owner scoping |
| `scripts/seed_m4_demo.py` | Demo data |

### 3.3 M4 API routes (`/v1/portfolios`)

`POST` create, `GET` list, `GET /quote/lookup`, `GET /{id}`, `DELETE /{id}`, `GET /{id}/orders`, `POST /{id}/orders/preview`, `POST /{id}/orders`, `GET /{id}/analytics`, `/equity-curve`, `/behaviour`, `/attribution`, `/decisions`, `/export`, `POST /{id}/debrief`, `GET /{id}/debriefs`, `DELETE /{id}/debriefs/{debrief_id}`, `GET /{id}/goals`, `/stress-test`, `/report`.

### 3.4 M4 frontend

`pages/Portfolio.tsx`, `PortfolioPage.tsx`; `components/portfolio/`: `PortfolioHeader`, `PortfolioTabs`, `HoldingsTable`, `OrdersTable`, `OrderTicketModal`, `CreatePortfolioModal`, `AnalyticsTab`, `BehaviourTab`, `AttributionTab`, `DecisionsTab`, `DebriefPanel`, `ExtrasTab`, `PracticeGoalsWidget`, `HindsightStressWidget`, `WhatWasSentDrawer` (shows exactly what was sent to a model), `GlossaryExplainModal`.

### 3.5 Known limits

* **Replay clock gaps**: analytics, behaviour and order dates do not all go through `get_view_date` yet. Say: "replay is supported for quotes and views; some analytics still use the real date."
* Debriefs were exercised only through **mocked** model clients; live latency and faithfulness are unmeasured. Template debriefs: 20 of 20 pass the validator; an injected invented figure is rejected.
* No real broker, no real money, by design.

---

## 4. Platform: accounts and security (Artham)

| Area | Implementation (`services/auth/`) |
|---|---|
| Sign-up / login | `service.py`: register, login, refresh rotation, logout, profile, password change, account deletion |
| Passwords | `passwords.py`: bcrypt cost 12, length policy, blocklist |
| Tokens | `tokens.py`: 15-minute HS256 JWT; refresh tokens stored **hashed**, rotated on use; reuse revokes the whole family |
| Email codes | `otp.py` (HMAC-SHA256 codes, table `otp_challenges`), `services/email/service.py` (three backends), `templates.py` (templates in `backend/app/emails/`); setup in `docs/EMAIL_SETUP.md` |
| Rate limits | `rate_limit.py`, table `rate_limits` |
| Owner scoping | `db/owner_scope.py`: every query for per-user data is filtered by owner; a foreign ID returns **404**, not 403. **23 of 23 cross-user attempts were blocked.** |
| Routes | `GET/PATCH /auth/me`, `POST /auth/change-password`, `DELETE /auth/me`; sign-in/up, verify and reset pages in `frontend/src/pages/auth/` |
| Config | `core/config.py`; `ensure_auth_config()` runs at import; CORS is never `*` |
| Response shape | `core/envelope.py`, `core/errors.py`: one envelope with request ID for every success and error |
| CI / quality | pytest, Vitest, raw-colour and token-contrast lint tests (`test_raw_color_lint.py`, `test_token_contrast.py`) |

---

## 5. Logging process

Implemented in `backend/app/core/logging.py` and `backend/app/core/middleware.py`. (This section documents what exists; it is not a new feature.)

1. **Start-up**: `lifespan()` in `main.py` calls `setup_logging(settings.LOG_LEVEL)` (default `INFO`).
2. **Format**: `StructuredJSONFormatter` emits one JSON object per line: `timestamp`, `level`, `logger`, `message`, `request_id`, `exception`, extra fields.
3. **Request ID**: `RequestIdMiddleware` reads or creates `X-Request-ID`, keeps it in the `request_id_ctx` ContextVar, puts it on every log line and in the response header and envelope.
4. **Errors**: `register_exception_handlers` converts exceptions to the standard error envelope; clients see a safe message, logs keep the detail.
5. **Never log secrets**: passwords, tokens, refresh values, OTP codes and API keys must not appear in logs, tests, commits or screenshots. Only variable **names** are mentioned.
6. **Database audit trails** (what you show in a demo):
   * `auth_events` — authentication events (open `models/auth.py` to confirm the exact event types before you list them);
   * `rate_limits` — who was throttled;
   * `ledger_entry` — append-only record of every money movement;
   * `order_decision_snapshot` — the learner's stated reason and the context at the time;
   * `session_debrief` — what the debrief said and whether it was template or model;
   * `chat_message` with feedback — what the tutor answered and how it was rated.
7. **What was sent to a model**: the portfolio page has a **"What was sent"** drawer (`WhatWasSentDrawer.tsx`). `scripts/audit_privacy_payloads.py` audits the payloads and writes `eval/m3_privacy_audit_report.json`.
8. **Debugging a failure**: take the `request_id` from the error → find it in the JSON log → open the service file → check the related audit row.

*Gaps to admit:* logs go to console/file only; no central log store or alerting.

---

## 6. Admin section (M3 + M4 + platform parts)

All admin routes sit behind `require_admin`. The debug router exists only when `ENVIRONMENT == "development"`.

| Admin page (`frontend/src/pages/admin/`) | What it is for | Backend route |
|---|---|---|
| **Users** | List, search, inspect, change role/status, unlock, sign out everywhere, verify email, resend code, delete | `/admin/users` (`GET`, `GET /{id}`, `PATCH /{id}`, `POST /{id}/unlock`, `/sign-out`, `/verify-email`, `/send-code`, `DELETE /{id}`) |
| **Glossary** | Edit, approve or reject glossary terms | `/admin/glossary/terms`, `/{id}`, `/{id}/approve`, `/{id}/reject` |
| **Unknown terms** | Questions the tutor could not answer; draft a term | `/admin/glossary/unknown-terms`, `/{id}/draft` |
| **Terms feedback** | Thumbs up/down from learners | `GET /admin/terms/feedback` |
| **Terms usage** | How often the tutor and terms are used | `GET /admin/terms/usage` |
| *Overview, Ingest, Requests, Coverage, Review, Data Sources, Health* | Belong to the M1 + M2 pair | see the other guide |

**Admin user-safety rules** (`services/auth/admin_users.py`): an admin cannot change their own role, disable themselves or delete themselves; the last active admin can never be demoted, disabled or deleted; a disabled user loses the console at once (a customer's existing access token lasts at most 15 minutes).

**Demo order**: Users (open one user, show the safeguards) → Unknown terms → draft a term → approve it in Glossary → Terms feedback.

> LLM calls: the tutor paraphrase and debrief routes can call a model. Do not trigger them in a demo unless the keys are intentionally on. With keys blank the system runs on templates.

---

## 7. Presentation — what to say

### 7.1 Rules for both of you
* Say "virtual" every time you mention the portfolio. Never say "recommend", "should buy" or "predict".
* The tutor **redirects** advice and prediction questions; show that on purpose in the demo.
* Do not claim model faithfulness or latency numbers. Say "validated by rules; not yet measured against a live model".
* Hand-offs: end with a link sentence to the next speaker.

### 7.2 Shreya — script (about 4 minutes, M3 and interface)

**Technologies and overview (slides 11, 13).**
"The front end is React 18 with TypeScript, Vite, Tailwind, ECharts and Cytoscape. There are four live areas: markets, company intelligence, compare and ask, and a virtual portfolio. Prices are end of day, and every number shows how fresh it is."

**Module 3 (add to slide 9 or the demo).**
"Module 3 teaches finance terms. We wrote a 78-term glossary. When a learner asks about, say, price-to-earnings, the tutor first masks personal details, works out the intent — there are ten intents — and looks up the term. Worked examples are computed in exact decimal arithmetic from our own company data, not generated by a model.
A model may optionally reword the explanation, but a validator checks that no new number and no banned phrase appears. If it fails, a template answer is shown. If someone asks 'should I buy this?' or 'will it go up?', the tutor does not call a model at all; it redirects to how to evaluate the idea."

**Honest status.**
"The tutor tests pass. What we have not yet measured is how faithful model-reworded answers are, or live-model speed — our failure drills used mock clients. We say that openly."

**Team and publication (slides 19, 22).**
"We work as two pairs, each with a lead area. Our work is documented in an implementation paper in IEEE format."

**Individual contribution (slides 20–21).**
"I built the glossary, the worked-example engine, the tutor and its evaluation, and the interface for the tutor and portfolio pages."

**Likely questions**
* *Why not let the model answer freely?* — It could invent numbers or give advice; the validator and fixed redirects prevent that.
* *Where do glossary terms come from?* — We write and approve them in the admin console; unknown questions queue up for drafting.
* *Is user data sent to a model?* — Personal data is masked first, and a "what was sent" drawer shows the payload.

### 7.3 Artham — script (about 5–6 minutes, M4, platform, testing)

**Module 4 (slide 9/12 add-on and demo).**
"Module 4 is a virtual portfolio. Every trade is written to a double-entry ledger that can only be appended to — updates and deletes are blocked both in code and by database triggers. Orders are row-locked so two orders cannot spend the same cash. Fees follow one rule: 0.1 percent of value plus 20 rupees, rounded to paise. Cash can never go negative.
Analytics — equity curve, return, volatility, maximum drawdown and concentration — are computed from the ledger. A learner can replay a past date, and after a session a debrief explains what happened; it is checked by six rules and falls back to a template if any fails."

**Testing and verification (slides 14–15).**
"Of 655 loadable backend tests, 652 pass. We also test owner isolation: 23 of 23 cross-user access attempts were blocked. Template debriefs: 20 of 20 pass the validator, and an injected invented figure is rejected. We have not measured live-model latency or faithfulness, and the extraction evaluation is prepared but pending."

**Deployment, security, code (slides 16–18).**
"Today it runs locally; hosting is planned. Passwords use bcrypt with cost 12. Access tokens last 15 minutes and are held in memory; refresh tokens rotate and are stored hashed, and reuse revokes the family. One-time codes use HMAC-SHA256. Rate limits live in the database. Other users' data returns 404. Logs are structured JSON with a request ID, and secrets are never logged."

**Future aspects (slide 23).**
"Run the prepared extraction evaluation, measure live-model behaviour, complete the replay clock across analytics, and host the system."

**Individual contribution (slides 20–21).**
"I built the ledger, order engine, analytics, replay clock and debrief, plus accounts, security, the API shell, testing and shared documents."

**Likely questions**
* *Why append-only?* — Money history must be auditable; corrections are new entries, not edits.
* *Is this trading advice?* — No: virtual money, descriptive analytics, advice wording is blocked by validators.
* *What is incomplete?* — Replay clock coverage in analytics, live-model measurements, hosting.
* *How do you stop one user seeing another's data?* — Owner scoping in every query; foreign IDs return 404; 23 of 23 attempts blocked.

### 7.4 Live demo (shared, 3 minutes)
1. Sign in → Terms page → hover a term popover → ask the tutor a question → ask "should I buy X?" and show the redirect.
2. Portfolio → create → order preview (fee visible) → execute → Analytics tab.
3. Replay date change (if prepared) → Debrief → "What was sent" drawer.
4. Admin → Users → show the last-admin safeguard.

---

## 8. Numbers cheat sheet (M3 + M4 + platform)

| Item | Value |
|---|---|
| Glossary terms | 78 |
| Chat intents | 10 (advice and prediction redirected without a model) |
| Fee rule | round(0.001·q·p + 20, 0.01) |
| Volatility needs | ≥ 3 returns |
| Debrief checks | 6; 20 of 20 template debriefs pass |
| bcrypt cost | 12 |
| Access token | 15 min, HS256, in memory |
| Refresh tokens | rotating, hashed, family revocation |
| OTP | HMAC-SHA256, emailed |
| Cross-user tests | 23 of 23 blocked |
| Backend tests | 652 of 655 loadable pass |
| REST operations under `/v1` | 112 |

---

## 9. Slide distribution — whole deck (`docs/paper/RegIntel_Finance_Endterm_PPT.pptx`, 25 slides)

Same table as in the M1 + M2 guide so both files agree.

| # | Slide | Speaker |
|---|---|---|
| 1 | Title | Parth |
| 2 | Agenda | Parth |
| 3 | Problem statement | Parth |
| 4 | Literature survey | Yash |
| 5 | Research gaps and objectives | Yash |
| 6 | Requirements | Yash |
| 7 | High-level architecture | Yash |
| 8 | Extraction pipeline (M1) | Parth |
| 9 | Guarded AI generation | Yash (M3 tutor and M4 debrief examples: Shreya, Artham one sentence each) |
| 10 | Algorithms and techniques | Parth + Yash (M4 ledger/Hare–Niemeyer line: Artham) |
| 11 | Technologies used | **Shreya** (frontend); **Artham** (backend, auth, database row) |
| 12 | Company intelligence | Yash |
| 13 | Home and market overview | **Shreya** |
| 14 | Testing: measured results | **Artham** (Parth: extraction pending) |
| 15 | Verification summary | **Artham** |
| 16 | Deployment | **Artham** |
| 17 | Security and maintenance | **Artham** |
| 18 | Source code, style, ethics | **Artham** |
| 19 | Team coordination | **Shreya** |
| 20 | Individual aim | Parth, Yash, **Shreya**, **Artham** — one minute each |
| 21 | Individual contribution | Parth, Yash, **Shreya**, **Artham** |
| 22 | Publication details | **Shreya** |
| 23 | Future aspects | **Artham** (Parth: evaluation run) |
| 24 | References | Not presented |
| 25 | Thank you / demo | **Shreya** hosts; demo in 7.4, **Artham** drives |

**Count for this pair:** Shreya speaks on 11 (part), 13, 19, 20, 21, 22, 25 and the M3 content. Artham speaks on 10 (line), 11 (part), 14, 15, 16, 17, 18, 20, 21, 23 and the M4 content.

> Balance note: Artham carries slides 14–18 (the heaviest, testing and security). If Shreya wants more, move slide 18 (code style and ethics) to her and put the M3 evaluation figures from `eval/m3_*` on slide 14 under her name.
>
> Slides 20 and 21 in the deck are still written per module (M1 Parth, M2 Yash, M3 Shreya, M4 Artham). If you present the pair split, update those two slides so each member's text matches sections 0 and 7.

---

## 10. Where to look: tests, evaluation, docs

* Tests: `backend/tests/unit/test_m3_*` (glossary, context resolver, paraphrase, example engine, chatbot, chat UI endpoints, resilience drills), `test_m4_*` (ledger, order engine, analytics, behaviour, debrief, attribution, decision journal, extras, acceptance), `backend/tests/api/` (`test_auth`, `test_auth_otp`, `test_admin_users`, `test_owner_isolation`, `test_route_protection`, `test_glossary_editing`), `test_config`, `test_envelope`, `test_errors`.
* Evaluation: `eval/m3_*` files, `scripts/evaluate_m3_chatbot.py`, `backend/app/scripts/eval_chat.py`.
* Docs: `docs/M3_CONTRACT.md`, `M3_REPORT.md`, `M4_CONTRACT.md`, `M4_REPORT.md`, `M4_ALIGNMENT.md`, `EMAIL_SETUP.md`, `CODE_MAP.md`, `docs/audit/AUDIT.md`.
* Run it: `README.md`, `docs/RUN_NOTES.md`.
