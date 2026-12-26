# Pension & Insurance Text-to-SQL Evaluation

## Overview

- **Date:** 2026-12-26
- **Model:** `gemini-2.5-flash` (Google GenAI)
- **Database:** `data/pension.db` — deterministic synthetic 5-table SQLite database (200 customers, 260 pension plans, 2,683 contributions, 233 insurance policies, 121 claims; all amounts in SEK, fixed seed `20260110`)
- **Benchmark:** `eval/benchmark_pension.json` — 15 SQL questions written and hand-verified before running Gemini (5 easy, 5 medium, 5 hard)
- **Raw results file:** `eval/pension_baseline.json`

## Baseline Results

| Metric | With Schema RAG (`top_k=3`) | Without Schema RAG (all 5 tables) |
| --- | ---: | ---: |
| **SQL Execution Accuracy** | **15 / 15 (100.0%)** | **13 / 15 (86.7%)** |
| Easy (P01–P05) | 5 / 5 (100.0%) | 5 / 5 (100.0%) |
| Medium (P06–P10) | 5 / 5 (100.0%) | 5 / 5 (100.0%) |
| Hard (P11–P15) | 5 / 5 (100.0%) | 3 / 5 (60.0%) |
| Schema Table Recall@3 | 100.0% (15 / 15 exact) | N/A |
| Avg Prompt Size | 472 tokens | 724 tokens |
| Avg Prompt Token Savings | **34.9%** | 0.0% |

## Failure Analysis (Without Schema RAG)

With Schema RAG achieved **15/15 (100.0%)** on the first run. Two failures occurred in the **Without Schema RAG** run:

1. **P13 (Hard) — Transient API Error (`503 UNAVAILABLE`)**
   - *Question:* "How many customers have at least one active insurance policy and zero claims across all of their policies?"
   - *What happened:* Gemini returned HTTP `503 UNAVAILABLE` ("This model is currently experiencing high demand"). The evaluation pacer retries `429` rate-limit errors, not `503` service spikes, so this call failed without producing SQL.
   - *Note:* With Schema RAG answered P13 correctly (`69` customers).

2. **P15 (Hard) — Multi-Plan Aggregation Scope Difference**
   - *Question:* "Among customers whose employment_status is Employed and who have an Active Occupational pension plan, what is the average total 2025 contribution in SEK per customer (counting customers with no 2025 contributions as 0)?"
   - *What happened:* Because ~30% of customers hold two pension plans (e.g., an Occupational plan plus a Private or Index plan), the Without-RAG query filtered customers who have an Active Occupational plan and then summed 2025 contributions across **all** of each customer's plans, rather than only their Active Occupational plan.
   - *Takeaway:* Both interpretations are defensible given the phrase "total 2025 contribution ... per customer". The benchmark question was kept unchanged after running Gemini so the baseline score stays honest.

## Before vs. After Changes

- **No prompt or schema change was made.** Because the primary pipeline (With Schema RAG) scored **15/15 (100.0%)** on the first run, no artificial "improvement" was invented and `eval/pension_after.json` was not generated.

## Limits of This 15-Question Test

1. **Small sample size (15 questions):** Each question shifts accuracy by 6.7 percentage points, so confidence intervals are wide.
2. **Small schema (5 tables):** With `top_k=3` out of 5 tables, Schema RAG saves 34.9% of schema tokens and easily retrieves every needed table. Real enterprise databases have dozens or hundreds of tables where retrieval errors are much more common.
3. **Clean synthetic data:** All foreign keys are valid, column names are descriptive and consistent (`_sek`, `_date`), and there are no legacy abbreviations, dirty strings, or unexpected NULLs.
4. **Single run, single model:** Results reflect one live pass on `gemini-2.5-flash` at `temperature=0.1`; LLM outputs and API availability (such as the `503` on P13) vary across runs.
5. **Result equivalence tolerance:** `dataframes_equivalent()` ignores column alias names and row order, and rounds floats to 2 decimal places — it checks semantic value match, not exact SQL formatting or `ORDER BY` tie-breaking.
