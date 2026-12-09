# Team Action Items (from the 2026-12-01 audit)

## Decisions needed before the documents are rewritten

| # | Decision | Options | Who |
|---|---|---|---|
| D1 | M1 extraction evaluation | (a) Approve live Gemini calls for a real V0/V1 run on a copy of the database, through a new script, with gold used only for scoring. (b) Drop the M1 numbers and describe evaluation as future work. | Team, with the guide |
| D2 | Hosting status | Hosted (give the URL and platform) or local only | Team |
| D3 | Survey and expert-review files in `eval/` | Real responses (give participants and consent) or generated data (do not cite) | M3 owner |
| D4 | Administrative details | Registered title, author order, venue and page limit, submission status, plagiarism report, PRN numbers, learning outcomes column | Team |

## Documentation work (phase 3, after the decisions)

- Revise the paper, the report and the deck to match `docs/audit/AUDIT.md`. Keep originals as `*_v1` copies.
- Add a dated correction note to each of these:
  - `docs/M1_REPORT.md`
  - `docs/M4_REPORT.md`
  - `docs/BENCHMARKS.md`
  - `docs/PROJECT_CONTEXT.md`
  - `eval/REPORT.md`
- Write `DOCUMENT_CHANGELOG.md` and `VIVA_PREPARATION.md`.

## Future code work (after submission; not done under the code freeze)

1. **Replay clock everywhere.**
   - Make analytics and behaviour default to the portfolio's view date.
   - Reject orders whose `as_of_date` is after the replay clock.
   - Add canary tests that try future and omitted dates.
2. **A real M1 benchmark script.** Real extractor output, scored against gold, with V0 and V1 from the same candidates, and saved raw outputs.
3. **An M3 benchmark that calls the LLM path,** with human-scored answers and no hardcoded metrics.
4. **A debrief evaluation on real model outputs,** with measured LLM latency.
5. **A retrieval benchmark on the real index,** or on a genuinely built 20,000-chunk index.
6. **Fix the OCR benchmark status:** 4.7 s/page against a 2 s target is a fail, not a pass.
7. **Run the Celery and Redis worker in the demo,** or document the script-based ingestion path.
8. **Parse and index the rest of the corpus** (only 1 of 54 versions has parsed pages today).
9. **Re-quote the 45 seeded graph facts** whose evidence is paraphrased. List in `docs/audit/test_runs/seeded_quote_check.json` (status `not_found`); re-run with `python docs/audit/check_quotes.py . out.json`.
10. **Versioned fundamentals and shareholding** for point-in-time replay.
11. **Make `test_import_annual_report_figures.py` import-safe** where Windows Application Control blocks the pymupdf DLL.
