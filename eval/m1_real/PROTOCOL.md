# M1 Real Extraction Evaluation: Protocol

- **Status:** locked 2026-12-01, before any LLM call. Commit `f55cabd` (the eval files themselves are uncommitted).
- **Lock hashes** are in `LOCK.txt`. Nothing below changes after locking; any deviation is reported in `RESULTS.md`.

## 1. What is being evaluated

**The application's LLM extraction path**, as the API runs it:
1. `ExtractionService.run_extraction`, which calls Gemini and then `PostLLMGuard`
2. `EntityResolutionService.resolve_candidate_facts`
3. `ValidationService.validate_version_candidates` (6 checks)

**Scope of the extractor:** it proposes corporate relations only. Its JSON schema allows OWNS, PROMOTER_OF, SUBSIDIARY_OF, SUPPLIES_TO, AUDITS, LENDS_TO, CEO_OF, CFO_OF and COMPANY_SECRETARY_OF. It cannot emit revenue, profit or other financial figures; the financial facts in the app came from the page-verified importer. So this evaluation scores relations only.

**No rules-only arm:** `IndianCorporateRuleMatcher` returns mentions, not facts, and no rule-based fact extractor exists in the app. Instead, the rule matcher's **mention recall** on gold pages is reported as a supplementary deterministic measure: whether each gold subject is among the matcher's mentions on its gold page.

## 2. Inputs

| Item | Value |
|---|---|
| Filings | Public SEBI RHPs: Waaree Energies (14 Oct 2024), Premier Energies (20 Aug 2024), Vikram Solar (12 Aug 2025), from `data/storage/raw/`. |
| Database | `eval/m1_real/work/eval.db`, a copy of `data/regintel.db`. The real database is never written. It keeps the app's existing entities and facts, as a live run would. |
| Chunks | 5,493, made by `prepare.py` (app parse stage) and `chunk.py` (app chunker, called as the Celery `build_index` task calls it). |
| Chunk scope | The app's `ChunkPrioritizer` default patterns plus 5 financial-section patterns: `summary\s+(?:of\s+)?financial`, `restated`, `financial\s+information`, `key\s+performance\s+indicators`, `management'?s\s+discussion`. This gives 760 chunks. Passed as `custom_patterns`; `max_chunks` is set to each filing's priority-tier count. |
| Model | `gemini-2.5-flash`, through `GeminiExtractionService(model_id=...)`. Prompt `extract_v1`, temperature 0, response schema as in the app. |
| Run settings | `batch_size=1`, `concurrency_limit=1`, at least 6.5 s between HTTP requests. |
| Cap | Stop before the 901st HTTP request, or once estimated spend passes US$3 (at US$0.30 per M input and US$2.50 per M output tokens). |

## 3. Gold set

- **File:** `gold_relations.jsonl`, 48 rows.
  - Waaree: 4 promoters, 15 subsidiaries, 2 statutory auditors.
  - Premier: 2 promoters, 8 subsidiaries, 2 statutory auditors.
  - Vikram: 3 promoters, 9 subsidiaries, 3 statutory auditors.
- **Source:** every promoter, subsidiary, and current or former statutory auditor named in each RHP's "Promoters", "Our Subsidiaries" and "Changes in auditors" sections.
- **Construction:** names and pages were chosen by Claude from the RHP text; quotes are cut programmatically from the page text. No LLM extraction output was used.
- **Verification:** before scoring, a team member opens each cited page and fills `verified_by`. Corrections are logged in `RESULTS.md`, each with its reason.
- **Use:** the gold set is never shown to the extraction model and never used to pick chunks.

## 4. Scoring rules (fixed)

**Arms.** All three are computed from the same raw candidates.
- **L0:** every raw candidate the model returned (read from `llm_cache`).
- **L1:** candidates that passed `PostLLMGuard` (`candidate_fact` rows).
- **L2:** facts with status ACCEPTED after resolution and validation.

**Name normalisation:**
- lower-case;
- `&` becomes ` and `;
- drop the tokens private, pvt, limited, ltd, llp, inc, pte, gmbh, llc, fze, co, company, corporation, corp, the, and, m/s, chartered, accountants, and the honorifics mr, mrs, ms, dr, shri, smt (added before any real data existed; deviation 2);
- then remove every non-alphanumeric character.
- Two names match if their normalised forms are equal.

**Issuer aliases:** an object of "our company", "the company", "company" or "issuer" counts as the issuer.

**Matching rules:**
- **PROMOTER_OF:** the subject matches a gold promoter, and the object is the issuer.
- **AUDITS:** the subject matches a gold auditor, and the object is the issuer.
- **SUBSIDIARY_OF:** the subject matches a gold subsidiary, and the object is the issuer or any gold subsidiary of that issuer (this covers step-down subsidiaries).

**Counting:**
- Duplicate predictions of the same gold row count once. Further duplicates are neither true positives nor false positives, and are reported separately.
- Each gold row is matched at most once.

**Metrics, for scored types only (PROMOTER_OF, SUBSIDIARY_OF, AUDITS):**
- precision, recall, F1;
- false-accept rate FP/(TP+FP);
- Wilson 95% intervals;
- per company and overall.

**Adjudication:**
- Unmatched predictions of scored types are listed, with their quotes, for one team member to label "correct but not in gold" or "incorrect", judged only against the quoted text.
- We report strict precision (gold only) and adjudicated precision.
- Predictions of the other relation types (OWNS, LENDS_TO, SUPPLIES_TO, CEO_OF, CFO_OF, COMPANY_SECRETARY_OF) have no recall. Their precision comes from adjudicating all of them, or a seeded random sample of 100 if there are more.

**Failures and quota:**
- An HTTP 429 quota or rate-limit response on a chunk's final attempt stops the run without caching that chunk. The run then resumes; completed chunks come from the app's `llm_cache`, so they are not re-sent.
- Any other API error, timeout or unparseable output is a failure. It is cached as "no candidates" by the app, counted, and reported.
- No chunk is re-run to improve results.
- **One run.** The scored run is the final extraction run that covers all 760 chunks.

## 5. Records

`eval/m1_real/out/` holds:
- `http.jsonl`: every request, with the chunk ID, status, latency, token usage and raw response text. The API key is redacted.
- `l0_candidates.jsonl`, `l1_candidates.jsonl`, `l2_facts.jsonl`
- `scores.json`
- `RESULTS.md`, with the date, commit, commands and every deviation.
