# Module 3 — Learning: Glossary and Tutor (how it works)
Original owner: Shreya Pawar. Now co-owned by Shreya and Artham (Shreya leads the tutor and interface).
Related guides: `docs/TEAM_M3_M4_Shreya_Artham.md`, `docs/EXAMINER_QA_Whole_Project.md`, `docs/M3_CONTRACT.md`, `docs/M3_REPORT.md`.

## 1. Purpose
Help a beginner understand finance terms using real company figures, safely: explain concepts, never advise or predict.

## 2. Components
| Component | File | Behaviour |
|---|---|---|
| Glossary | `services/m3_learning/glossary_service.py`, table `glossary_term` | 78 terms with definition, formula, related terms |
| Context resolver | `context_resolver.py` | Finds the company and figures behind an example |
| Example engine | `example_engine.py` | Worked examples in `Decimal`; numbers computed, not generated |
| Paraphrase | `paraphrase_service.py` | Optional Gemini rewording; `TermParaphraseValidator` checks numbers and banned phrases; `build_template_fallback` on failure |
| Chat preprocessor | `chat_preprocessor.py` | Cleaning, **PII masking**, intent signals |
| Chatbot | `chatbot_service.py` | Orchestrates the tutor |
| Chat validator | `chat_validator.py` | Numbers in a reply must match allowed values |
| Glossary editing | `glossary_editing.py` | Admin drafts/edits from unknown terms |

## 3. Tutor flow
1. Mask personal data.
2. Classify intent (ten): TERM_EXPLAIN, TERM_WITH_STOCK, COMPARE_TERMS, HOW_TO_READ, GENERAL_CONCEPT, ADVICE_REQUEST, PREDICTION_REQUEST, OFF_TOPIC, SMALL_TALK, UNCLEAR (`schemas/chat.py`).
3. **ADVICE_REQUEST and PREDICTION_REQUEST get a fixed redirect with no model call.** SMALL_TALK and OFF_TOPIC are handled by fixed replies.
4. Otherwise look up the term and, if needed, build a worked example from the user's company context.
5. Optionally paraphrase with a model.
6. Validate; on any failure, return the template answer.
7. Store the message in an owner-scoped session; allow thumbs feedback.

## 4. Unknown-term loop
Questions the glossary cannot answer are saved in `unknown_term`. An admin drafts a term (`/admin/glossary/unknown-terms/{id}/draft`), edits it, and approves or rejects it (`/admin/glossary/terms/{id}/approve|reject`). The glossary only grows with human approval.

## 5. Tech stack
FastAPI, SQLAlchemy/SQLite, Python `Decimal`, Gemini (optional), banned-phrase configuration files under `config/`, React for the Terms page, popovers and chat panel.

## 6. Data model
`models/glossary.py` (`glossary_term`), `models/chat.py` (`chat_session`, `chat_message`, `unknown_term`).

## 7. API (`/v1`)
`GET /glossary`, `/glossary/{id}`; `GET /terms`, `/terms/{id}`; `POST /terms/explain`; `POST /terms/example`; `GET /terms/{id}/example-options`; `POST /terms/chat`; `GET /terms/chat/sessions`, `/sessions/{id}`; `PATCH`/`DELETE` session; `DELETE /terms/chat/sessions`; `POST /terms/chat/messages/{id}/feedback`.

## 8. Frontend
`pages/Terms.tsx`, `components/terms/TermPopover.tsx` (hover definitions across the app), `components/terms/ExampleCardView.tsx`; admin `GlossaryAdmin.tsx`, `UnknownTermsAdmin.tsx`, `TermsFeedbackAdmin.tsx`, `TermsUsageAdmin.tsx`.

## 9. Logging and privacy
JSON logs with `request_id`; chat sessions are owner-scoped (foreign IDs return 404); users can delete sessions. `scripts/audit_privacy_payloads.py` audits what would be sent to a model (output `eval/m3_privacy_audit_report.json`). Never log message secrets or keys.

## 10. Admin touchpoints
Glossary, Unknown terms, Terms feedback, Terms usage.

## 11. Scripts and evaluation
`scripts/draft_glossary.py`, `evaluate_m3_chatbot.py`, `aggregate_expert_review.py`, `aggregate_usefulness_survey.py`, `audit_privacy_payloads.py`; backend `scripts/eval_chat.py`. Outputs in `eval/m3_*`.

## 12. Tests
`tests/unit/`: `test_m3_1_glossary`, `test_m3_2_context_resolver`, `test_m3_3_paraphrase`, `test_m3_6_cleanup_and_defects`, `test_m3_7_example_engine`, `test_m3_8_chatbot`, `test_m3_9_chat_ui_endpoints`, `test_m3_10_resilience_drills`; `tests/api/test_glossary_editing`.

## 13. Limits
The definition test only checks that an answer is generated; faithfulness of model-paraphrased answers is **not measured**; live-model latency not measured (drills used mock clients). Quote expert-review and survey results only as the files in `eval/` report them.

## 14. Two-minute explanation
"The tutor explains finance terms from a 78-term glossary. It masks personal data, classifies the question into one of ten intents, and answers advice or prediction questions with a fixed redirect without calling a model. Worked examples are computed in exact decimal from real company figures. A model may reword an explanation, but a validator checks numbers and banned phrases, and a template is the fallback. Unknown questions are queued for an admin to turn into approved glossary terms."
