# Pension & Insurance Text-to-SQL Evaluation

## Overview

- **Model:** `gemini-2.5-flash` (Google GenAI)
- **Database:** `data/pension.db` — synthetic 5-table SQLite database (200 customers, 260 pension plans, 2,683 contributions, 233 insurance policies, 121 claims; all amounts in SEK, fixed seed `20260110`)
- **Benchmark:** `eval/benchmark_pension.json` — 15 SQL questions written and hand-verified before running Gemini (5 easy, 5 medium, 5 hard)
- **Raw result files:**
  - Run 1 (baseline): `eval/pension_baseline.json` (`2026-12-26T04:24:27Z`)
  - Run 2 (after adding retry for transient HTTP `503` errors): `eval/pension_run2.json` (`2026-12-26T04:51:48Z`)

## Results (Service Errors Counted Separately from Wrong SQL)

| Run | Mode | Answered | Matched Reference | Wrong / Different SQL | Service Errors | Avg Schema Prompt Tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| **Run 1** (`pension_baseline.json`) | With Schema RAG (`top_k=3`) | 15 / 15 | 15 / 15 (100.0%) | 0 | 0 | 472 (**34.9% fewer**) |
| **Run 1** (`pension_baseline.json`) | Without Schema RAG (all 5 tables) | 14 / 15 | 13 / 14 answered (86.7% of 15) | 1 (`P15`) | 1 (`P13`, HTTP `503`) | 724 |
| **Run 2** (`pension_run2.json`) | With Schema RAG (`top_k=3`) | 15 / 15 | 14 / 15 (93.3%) | 1 (`P15`) | 0 | 472 (**34.9% fewer**) |
| **Run 2** (`pension_run2.json`) | Without Schema RAG (all 5 tables) | 15 / 15 | 15 / 15 (100.0%) | 0 | 0 | 724 |

- **Schema RAG Table Recall@3:** 100.0% (15 / 15 exact) on both runs.
- **What we can safely claim:** Schema RAG reduced schema prompt size by **34.9%** on this 5-table database (and **68.4%** on the 10-table restaurant database in `eval/latest_results.json`). **We do not claim that Schema RAG improves SQL accuracy** — Run 1 favored With RAG (`15/15` vs `13/14` answered) and Run 2 favored Without RAG (`14/15` vs `15/15`), with the difference coming from a single ambiguous question (`P15`).

## Detailed Failure Analysis

1. **`P13` in Run 1 Without Schema RAG — Service Error (not wrong SQL)**
   - Gemini returned HTTP `503 UNAVAILABLE` (*"This model is currently experiencing high demand"*).
   - No SQL was generated. After adding bounded retry for transient `503` errors in `_AdaptivePacer`, Run 2 had **0 service errors** and `P13` passed in both modes.

2. **`P15` in Run 1 (Without RAG) and Run 2 (With RAG) — Two Possible Meanings**
   - *Question:* "Among customers whose employment_status is Employed and who have an Active Occupational pension plan, what is the average total 2025 contribution in SEK per customer (counting customers with no 2025 contributions as 0)?"
   - Because ~30% of synthetic customers have two pension plans (for example, an Occupational plan plus a Private or Index plan), this question has two reasonable readings:
     - **Reading A (reference SQL):** average 2025 contributions into each qualifying customer's **Active Occupational plan** only.
     - **Reading B (alternative SQL):** average 2025 contributions across **all pension plans** owned by those qualifying customers.
   - Gemini switched between Reading A and Reading B across the two runs. We left `benchmark_pension.json` unchanged after running Gemini so both runs remain comparable and honest.

## What Changed Between Run 1 and Run 2

- Added bounded retry for transient Gemini `503 UNAVAILABLE` errors in `src/evaluation.py` (with unit tests in `tests/test_evaluation.py`).
- No SQL prompt wording, schema descriptions, or benchmark questions were changed.

## Limits of This 15-Question Test

1. **Small sample size (15 questions):** A single question changes the score by 6.7 percentage points, so small differences between runs are noise, not proof.
2. **Small schema (5 tables):** Retrieving 3 of 5 tables gives 100% recall easily; real databases with dozens or hundreds of tables are much harder.
3. **Clean synthetic data:** Foreign keys are guaranteed valid, column names are consistent (`_sek`, `_date`), and there are no legacy abbreviations or dirty strings.
4. **Run-to-run LLM variance:** Even at `temperature=0.1`, `gemini-2.5-flash` flipped its interpretation of `P15` between Run 1 and Run 2.
5. **Result matching tolerance:** `dataframes_equivalent()` ignores column alias names and row order and rounds numbers to 2 decimal places.
