# M1 Real Extraction Evaluation: Results

Status: **not yet run successfully.** See the deviation log.

## Deviation log

1. **2026-12-01 21:42 IST, attempt 1 voided.**
   - **What happened:** the configured `GEMINI_API_KEY` was rejected by Google with `400 API_KEY_INVALID`. 15 HTTP requests went out (5 chunks × 3 attempts by the service's retry loop). No tokens were consumed and the cost was US$0. The script's early-failure guard stopped the run.
   - **Side effects:** the app cached "no candidates" for 4 of those chunks in `llm_cache`. The app's own error handler then failed (`MissingGreenlet`), leaving the run in RUNNING state.
   - **Cleanup:** because these are setup failures, not extraction results, the 4 cache rows and the stuck run were deleted from the copy database `work/eval.db`. The raw log is kept in `out/void_attempt_1/`.
   - **Script change:** `run_extraction.py` was changed only to catch the app's error-path exception when stopping. Re-hashed in `LOCK.txt`.
   - **Scoring and gold:** both unchanged.
2. **2026-12-01, before any valid extraction data existed: name normalisation now also drops honorifics** (mr, mrs, ms, dr, shri, smt). This was found while testing the scorer ("Mr. Gyanesh Chaudhary" vs "Gyanesh Chaudhary"). PROTOCOL.md and score.py were updated and re-hashed.
3. **2026-12-01, attempt 2 voided.** The key was still rejected (`400 API_KEY_INVALID`). The run was stopped by hand after 7 requests; no tokens were used and the cost was US$0. The cache rows and run rows for the voided attempt were removed from `work/eval.db`. The log is in `out/void_attempt_2/`.
