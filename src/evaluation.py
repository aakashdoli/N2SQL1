"""30-question Evaluation Suite for Schema RAG, Document RAG, and Query Router.

Measures:
1. Router accuracy across all 30 questions (SQL vs Document).
2. Schema RAG retrieval recall@k and prompt token reduction (%) on 15 SQL questions.
3. Live SQL execution accuracy WITH Schema RAG vs WITHOUT Schema RAG (optional live mode).
4. Document RAG page retrieval accuracy (Page Hit@1, Page Hit@k, MRR) on 15 PDF questions,
   plus grounded answer keyword accuracy in live mode.

Usage:
    python -m src.evaluation            # Instant offline retrieval + router benchmark
    python -m src.evaluation --live     # Full 30-question live Gemini benchmark
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, TypeVar

import pandas as pd
from dotenv import load_dotenv

from src.bedrock import (
    DEFAULT_BEDROCK_MODEL,
    DEFAULT_BEDROCK_REGION,
    BedrockClient,
    create_bedrock_client,
)
from src.database import (
    build_schema_summary,
    get_sample_rows,
    get_table_names,
    run_query,
)
from src.llm import DEFAULT_MODEL, create_client, natural_language_to_sql
from src.rag.doc_rag import DocumentRAG
from src.rag.embeddings import get_embedding_function
from src.rag.schema_rag import SchemaRAG, estimate_tokens
from src.router import route_question
from src.seed_docs import HANDBOOK_PDF_FILE, seed_handbook_pdf
from src.seed_enterprise import ENTERPRISE_DB_FILE, TABLE_DESCRIPTIONS, seed_enterprise
from src.seed_pension import PENSION_DB_FILE, PENSION_TABLE_DESCRIPTIONS, seed_pension

EVAL_DIR = Path(__file__).parent.parent / "eval"
BENCHMARK_FILE = EVAL_DIR / "benchmark_30.json"
PENSION_BENCHMARK_FILE = EVAL_DIR / "benchmark_pension.json"
LATEST_RESULTS_FILE = EVAL_DIR / "latest_results.json"

_T = TypeVar("_T")
_RETRY_DELAY_RE = re.compile(r"retry\s+in\s+(\d+(?:\.\d+)?)s|retryDelay['\"]?\s*[:=]\s*['\"]?(\d+)s", re.IGNORECASE)


class _AdaptivePacer:
    """Adaptive rate-limit handler that parses API retry delays and paces calls smoothly."""

    def __init__(self, initial_delay: float = 0.0) -> None:
        self.pacing_delay = initial_delay
        self._last_call = 0.0

    def run(self, fn: Callable[[], _T], *, max_retries: int = 5) -> _T:
        for attempt in range(max_retries + 1):
            if self.pacing_delay > 0 and self._last_call > 0:
                elapsed = time.monotonic() - self._last_call
                if elapsed < self.pacing_delay:
                    time.sleep(self.pacing_delay - elapsed)
            self._last_call = time.monotonic()
            try:
                return fn()
            except Exception as err:
                msg = str(err)
                msg_lower = msg.lower()
                is_rate_limit = any(
                    tok in msg_lower
                    for tok in ("429", "resource_exhausted", "rate limit", "throttl", "too many requests")
                )
                is_transient_503 = any(
                    tok in msg_lower
                    for tok in ("503", "unavailable", "high demand", "overloaded", "service unavailable")
                )
                if (not is_rate_limit and not is_transient_503) or attempt == max_retries:
                    raise

                # Parse exact server-requested retry delay if present (e.g., "Please retry in 32.06s")
                match = _RETRY_DELAY_RE.search(msg)
                if match:
                    wait_sec = float(match.group(1) or match.group(2)) + 2.0
                elif is_transient_503:
                    wait_sec = min(30.0, 3.0 * (2**attempt))
                else:
                    wait_sec = min(65.0, 6.0 * (2**attempt))

                # Once throttled on a free-tier key, pace future calls to ~14 RPM
                if is_rate_limit:
                    self.pacing_delay = max(self.pacing_delay, 4.3)
                time.sleep(min(wait_sec, 70.0))
        raise RuntimeError("Unreachable retry state")


def load_benchmark_questions(path: Path | str | None = None) -> list[dict]:
    """Load the 30-question benchmark suite from JSON."""
    target = Path(path) if path is not None else BENCHMARK_FILE
    return json.loads(target.read_text(encoding="utf-8"))


def _normalize_cell(val) -> str:
    """Normalize cell values so equivalent numbers/strings compare identically."""
    if pd.isna(val):
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int, float)):
        fval = float(val)
        if math.isfinite(fval):
            return f"{round(fval, 2):.2f}"
    text = str(val).strip().lower()
    try:
        fval = float(text)
        if math.isfinite(fval):
            return f"{round(fval, 2):.2f}"
    except ValueError:
        pass
    return text


def dataframes_equivalent(df_pred: pd.DataFrame, df_ref: pd.DataFrame) -> bool:
    """Check whether two query result DataFrames are semantically equivalent.

    Ignores column alias names and row order, tolerating float rounding to 2 decimals.
    Also accepts when a single-value reference is contained inside a wider 1-row result.
    """
    if df_pred.shape[0] != df_ref.shape[0]:
        return False
    if df_pred.empty and df_ref.empty:
        return True

    pred_rows = sorted(
        tuple(_normalize_cell(v) for v in row)
        for row in df_pred.itertuples(index=False, name=None)
    )
    ref_rows = sorted(
        tuple(_normalize_cell(v) for v in row)
        for row in df_ref.itertuples(index=False, name=None)
    )

    if pred_rows == ref_rows:
        return True

    # Allow extra descriptive columns if every reference value in each row matches
    if df_pred.shape[1] > df_ref.shape[1]:
        pred_sets = sorted(tuple(sorted(set(r))) for r in pred_rows)
        ref_sets = [set(r) for r in ref_rows]
        if len(pred_rows) == len(ref_sets):
            unmatched = list(ref_sets)
            for prow in pred_rows:
                pset = set(prow)
                for idx, rset in enumerate(unmatched):
                    if rset.issubset(pset):
                        unmatched.pop(idx)
                        break
            if not unmatched:
                return True
        del pred_sets

    return False


def _ensure_benchmark_assets(dataset: str = "restaurant") -> tuple[str, str | None, dict[str, str]]:
    """Ensure the requested dataset DB (and handbook PDF for restaurant) exist."""
    if dataset == "pension":
        if not PENSION_DB_FILE.exists():
            seed_pension(PENSION_DB_FILE)
        return str(PENSION_DB_FILE), None, PENSION_TABLE_DESCRIPTIONS

    if not ENTERPRISE_DB_FILE.exists():
        seed_enterprise(ENTERPRISE_DB_FILE)
    if not HANDBOOK_PDF_FILE.exists():
        seed_handbook_pdf(HANDBOOK_PDF_FILE)
    return str(ENTERPRISE_DB_FILE), str(HANDBOOK_PDF_FILE), TABLE_DESCRIPTIONS


def _full_db_context(db_path: str) -> tuple[str, str]:
    """Build full un-filtered schema and sample rows for all tables (No-RAG baseline)."""
    schema = build_schema_summary(db_path)
    tables = get_table_names(db_path)
    sample_parts = []
    for t in tables:
        sample = get_sample_rows(db_path, t, n=3)
        sample_parts.append(f"Table '{t}':\n{sample.to_string(index=False)}")
    return schema, "\n\n".join(sample_parts)


def run_evaluation(
    *,
    mode: str = "retrieval_only",
    dataset: str = "restaurant",
    sql_only: bool = False,
    provider: str = "gemini",
    api_key: str | None = None,
    aws_region: str | None = None,
    aws_access_key_id: str | None = None,
    aws_secret_access_key: str | None = None,
    aws_session_token: str | None = None,
    client: object | None = None,
    model: str | None = None,
    embedding_mode: str = "local",
    schema_top_k: int = 3,
    doc_top_k: int = 3,
    benchmark_path: Path | str | None = None,
    save_path: Path | str | None = LATEST_RESULTS_FILE,
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> dict:
    """Run the 30-question evaluation benchmark.

    Args:
        mode: 'retrieval_only' (instant, offline, free) or 'full' (live LLM SQL + RAG).
        provider: 'gemini' (Google GenAI) or 'bedrock' (AWS Bedrock Claude via boto3).
        api_key: Google Gemini API key (used when provider='gemini').
        aws_region: AWS region for Bedrock (used when provider='bedrock').
        aws_access_key_id: Optional explicit AWS access key ID.
        aws_secret_access_key: Optional explicit AWS secret access key.
        aws_session_token: Optional explicit AWS session token.
        client: Optional pre-configured Gemini or BedrockClient instance.
        model: Model ID (defaults to Gemini 2.5 Flash or Claude 3.5 Haiku on Bedrock).
        embedding_mode: 'local', 'gemini', or 'bedrock' embedding provider for ChromaDB.
        schema_top_k: Number of tables retrieved by Schema RAG.
        doc_top_k: Number of chunks retrieved by Document RAG.
        benchmark_path: Optional path to custom benchmark JSON.
        save_path: Optional path to persist JSON report (pass None to skip saving).
        progress_callback: Optional callable(completed, total, question_id).

    Returns:
        Structured evaluation report dictionary with aggregate metrics and per-question rows.
    """
    is_live = mode == "full"
    resolved_provider = provider.lower().strip()
    resolved_model = model or (
        DEFAULT_BEDROCK_MODEL if resolved_provider == "bedrock" else DEFAULT_MODEL
    )

    llm_client = client
    bedrock_client: BedrockClient | None = (
        client if isinstance(client, BedrockClient) else None
    )

    if llm_client is None and (is_live or embedding_mode in ("gemini", "bedrock")):
        if resolved_provider == "bedrock" or embedding_mode == "bedrock":
            bedrock_client = create_bedrock_client(
                region_name=aws_region or DEFAULT_BEDROCK_REGION,
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
                aws_session_token=aws_session_token,
            )
            if resolved_provider == "bedrock":
                llm_client = bedrock_client
        if resolved_provider == "gemini" and (is_live or embedding_mode == "gemini"):
            llm_client = create_client(api_key or "")

    db_path, pdf_path, table_descriptions = _ensure_benchmark_assets(dataset)
    default_bench = PENSION_BENCHMARK_FILE if dataset == "pension" else BENCHMARK_FILE
    questions = load_benchmark_questions(benchmark_path or default_bench)
    if sql_only:
        questions = [q for q in questions if q.get("category") == "sql"]

    ef = get_embedding_function(
        embedding_mode,
        client=llm_client if not isinstance(llm_client, BedrockClient) else None,
        bedrock_client=bedrock_client,
    )

    # Index Schema RAG (and Document RAG when PDF questions are included)
    schema_rag = SchemaRAG(embedding_function=ef)
    schema_rag.index_database(db_path, table_descriptions=table_descriptions)

    has_doc_questions = any(q.get("category") == "document" for q in questions)
    doc_rag: DocumentRAG | None = None
    doc_names: list[str] = []
    if has_doc_questions and pdf_path is not None:
        doc_rag = DocumentRAG(embedding_function=ef)
        doc_rag.index_pdf(pdf_path, source_name=Path(pdf_path).name)
        doc_names = [d["source"] for d in doc_rag.list_documents()]

    all_tables = get_table_names(db_path)
    full_schema, full_samples = _full_db_context(db_path)
    full_prompt_tokens = estimate_tokens(full_schema + "\n" + full_samples)

    results: list[dict] = []
    total = len(questions)
    pacer = _AdaptivePacer()

    for idx, item in enumerate(questions, start=1):
        qid = item["id"]
        q_text = item["question"]
        category = item["category"]
        expected_route = item["expected_route"]

        # 1. Router evaluation
        def _do_route():
            return route_question(
                q_text,
                has_database=True,
                has_documents=bool(doc_names),
                table_names=all_tables,
                document_names=doc_names,
                client=llm_client,
                model=resolved_model,
                use_llm=is_live,
            )

        decision = pacer.run(_do_route) if is_live else _do_route()
        route_correct = decision.route == expected_route

        row: dict = {
            "id": qid,
            "category": category,
            "difficulty": item.get("difficulty", "medium"),
            "question": q_text,
            "expected_route": expected_route,
            "predicted_route": decision.route,
            "route_correct": route_correct,
            "route_method": decision.method,
        }

        if category == "sql":
            expected_tables = list(item["expected_tables"])
            ref_sql = item["reference_sql"]
            ref_df = run_query(ref_sql, db_path)

            matches = schema_rag.retrieve_tables(q_text, top_k=schema_top_k)
            retrieved_tables = [m.table_name for m in matches]
            hits = sum(1 for t in expected_tables if t in retrieved_tables)
            recall = hits / len(expected_tables) if expected_tables else 1.0
            exact_tables = hits == len(expected_tables)

            rag_schema, rag_samples = schema_rag.build_filtered_context(
                db_path, retrieved_tables
            )
            rag_tokens = estimate_tokens(rag_schema + "\n" + rag_samples)
            token_savings_pct = round(
                (1.0 - rag_tokens / max(full_prompt_tokens, 1)) * 100.0, 1
            )

            row.update(
                {
                    "expected_tables": expected_tables,
                    "retrieved_tables": retrieved_tables,
                    "table_recall": round(recall, 4),
                    "all_expected_tables_found": exact_tables,
                    "rag_prompt_tokens": rag_tokens,
                    "full_prompt_tokens": full_prompt_tokens,
                    "token_savings_pct": token_savings_pct,
                    "reference_sql": ref_sql,
                    "sql_with_rag": None,
                    "sql_with_rag_correct": None,
                    "sql_with_rag_error": None,
                    "sql_without_rag": None,
                    "sql_without_rag_correct": None,
                    "sql_without_rag_error": None,
                }
            )

            if is_live and llm_client is not None:
                # Run LLM WITH Schema RAG
                try:
                    sql_rag = pacer.run(
                        lambda: natural_language_to_sql(
                            q_text, rag_schema, rag_samples, client=llm_client, model=resolved_model
                        )
                    )
                    row["sql_with_rag"] = sql_rag
                    df_rag = run_query(sql_rag, db_path)
                    row["sql_with_rag_correct"] = dataframes_equivalent(df_rag, ref_df)
                except Exception as err:
                    row["sql_with_rag_error"] = str(err)
                    if row["sql_with_rag"] is None:
                        row["sql_with_rag"] = f"ERROR: {err}"
                    row["sql_with_rag_correct"] = False

                # Run LLM WITHOUT Schema RAG (all tables)
                try:
                    sql_no_rag = pacer.run(
                        lambda: natural_language_to_sql(
                            q_text, full_schema, full_samples, client=llm_client, model=resolved_model
                        )
                    )
                    row["sql_without_rag"] = sql_no_rag
                    df_no_rag = run_query(sql_no_rag, db_path)
                    row["sql_without_rag_correct"] = dataframes_equivalent(df_no_rag, ref_df)
                except Exception as err:
                    row["sql_without_rag_error"] = str(err)
                    if row["sql_without_rag"] is None:
                        row["sql_without_rag"] = f"ERROR: {err}"
                    row["sql_without_rag_correct"] = False

        else:  # category == "document"
            assert doc_rag is not None
            expected_file = item["expected_file"]
            expected_page = int(item["expected_page"])
            expected_keywords = [kw.lower() for kw in item.get("expected_keywords", [])]

            chunks = doc_rag.retrieve(q_text, top_k=doc_top_k)
            retrieved_sources = [f"{c.source}:p{c.page}" for c in chunks]

            first_hit_rank: int | None = None
            for rank, chunk in enumerate(chunks, start=1):
                if chunk.source == expected_file and chunk.page == expected_page:
                    first_hit_rank = rank
                    break

            hit_at_1 = first_hit_rank == 1
            hit_at_k = first_hit_rank is not None
            reciprocal_rank = (1.0 / first_hit_rank) if first_hit_rank else 0.0

            combined_text = " ".join(c.text.lower() for c in chunks)
            kw_hits = sum(1 for kw in expected_keywords if kw in combined_text)
            chunk_keyword_recall = (
                kw_hits / len(expected_keywords) if expected_keywords else 1.0
            )

            row.update(
                {
                    "expected_file": expected_file,
                    "expected_page": expected_page,
                    "retrieved_sources": retrieved_sources,
                    "page_hit_at_1": hit_at_1,
                    "page_hit_at_k": hit_at_k,
                    "reciprocal_rank": round(reciprocal_rank, 4),
                    "chunk_keyword_recall": round(chunk_keyword_recall, 4),
                    "generated_answer": None,
                    "answer_keyword_hit": None,
                }
            )

            if is_live and llm_client is not None:
                try:
                    answer = pacer.run(
                        lambda: doc_rag.answer_question(
                            q_text, chunks, client=llm_client, model=resolved_model
                        )
                    )
                    ans_lower = answer.lower()
                    ans_kw_hit = all(kw in ans_lower for kw in expected_keywords)
                    row["generated_answer"] = answer
                    row["answer_keyword_hit"] = ans_kw_hit
                except Exception as err:
                    row["generated_answer"] = f"ERROR: {err}"
                    row["answer_keyword_hit"] = False

        results.append(row)
        if progress_callback:
            progress_callback(idx, total, qid)

    # Aggregate summary metrics
    sql_rows = [r for r in results if r["category"] == "sql"]
    doc_rows = [r for r in results if r["category"] == "document"]

    router_acc = sum(1 for r in results if r["route_correct"]) / max(len(results), 1)
    schema_recall = sum(r["table_recall"] for r in sql_rows) / max(len(sql_rows), 1)
    schema_exact = sum(1 for r in sql_rows if r["all_expected_tables_found"]) / max(
        len(sql_rows), 1
    )
    avg_token_savings = sum(r["token_savings_pct"] for r in sql_rows) / max(
        len(sql_rows), 1
    )

    doc_hit_at_1 = (
        sum(1 for r in doc_rows if r["page_hit_at_1"]) / len(doc_rows)
        if doc_rows
        else None
    )
    doc_hit_at_k = (
        sum(1 for r in doc_rows if r["page_hit_at_k"]) / len(doc_rows)
        if doc_rows
        else None
    )
    doc_mrr = (
        sum(r["reciprocal_rank"] for r in doc_rows) / len(doc_rows)
        if doc_rows
        else None
    )

    sql_acc_with_rag: float | None = None
    sql_acc_without_rag: float | None = None
    doc_answer_acc: float | None = None

    if is_live:
        sql_acc_with_rag = round(
            sum(1 for r in sql_rows if r["sql_with_rag_correct"]) / max(len(sql_rows), 1) * 100.0,
            1,
        )
        sql_acc_without_rag = round(
            sum(1 for r in sql_rows if r["sql_without_rag_correct"]) / max(len(sql_rows), 1) * 100.0,
            1,
        )
        if doc_rows:
            doc_answer_acc = round(
                sum(1 for r in doc_rows if r["answer_keyword_hit"]) / len(doc_rows) * 100.0,
                1,
            )

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset": dataset,
        "mode": mode,
        "provider": resolved_provider if is_live else None,
        "model": resolved_model if is_live else None,
        "embedding_mode": embedding_mode,
        "schema_top_k": schema_top_k,
        "doc_top_k": doc_top_k,
        "total_questions": len(results),
        "sql_questions": len(sql_rows),
        "doc_questions": len(doc_rows),
        "summary": {
            "router_accuracy_pct": round(router_acc * 100.0, 1),
            "schema_table_recall_pct": round(schema_recall * 100.0, 1),
            "schema_exact_match_pct": round(schema_exact * 100.0, 1),
            "avg_prompt_token_savings_pct": round(avg_token_savings, 1),
            "sql_accuracy_with_rag_pct": sql_acc_with_rag,
            "sql_accuracy_without_rag_pct": sql_acc_without_rag,
            "doc_page_hit_at_1_pct": round(doc_hit_at_1 * 100.0, 1) if doc_hit_at_1 is not None else None,
            "doc_page_hit_at_k_pct": round(doc_hit_at_k * 100.0, 1) if doc_hit_at_k is not None else None,
            "doc_mrr": round(doc_mrr, 3) if doc_mrr is not None else None,
            "doc_answer_accuracy_pct": doc_answer_acc,
        },
        "results": results,
    }

    if save_path is not None:
        out = Path(save_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def load_latest_results(path: Path | str | None = None) -> dict | None:
    """Load the most recently saved evaluation report if it exists."""
    target = Path(path) if path is not None else LATEST_RESULTS_FILE
    if not target.exists():
        return None
    return json.loads(target.read_text(encoding="utf-8"))


def _print_summary(report: dict) -> None:
    s = report["summary"]
    print(
        f"\n=== N2SQL {report['total_questions']}-Question Benchmark "
        f"({report.get('dataset', 'restaurant')}, {report['mode']}) ==="
    )
    print(f"Router Accuracy ({report['total_questions']} Qs):         {s['router_accuracy_pct']}%")
    print(f"Schema RAG Table Recall@{report['schema_top_k']}:      {s['schema_table_recall_pct']}% (Exact: {s['schema_exact_match_pct']}%)")
    print(f"Avg Prompt Token Reduction:      {s['avg_prompt_token_savings_pct']}%")
    if s["sql_accuracy_with_rag_pct"] is not None:
        print(f"SQL Accuracy WITH Schema RAG:    {s['sql_accuracy_with_rag_pct']}%")
        print(f"SQL Accuracy WITHOUT Schema RAG: {s['sql_accuracy_without_rag_pct']}%")
    if s["doc_page_hit_at_1_pct"] is not None:
        print(f"Document RAG Page Hit@1:         {s['doc_page_hit_at_1_pct']}%")
        print(f"Document RAG Page Hit@{report['doc_top_k']}:         {s['doc_page_hit_at_k_pct']}% (MRR: {s['doc_mrr']})")
    if s["doc_answer_accuracy_pct"] is not None:
        print(f"Document Grounded Answer Acc:    {s['doc_answer_accuracy_pct']}%")


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser(description="Run the N2SQL RAG evaluation benchmark.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run full live LLM SQL (with vs without RAG) & Document QA evaluation.",
    )
    parser.add_argument(
        "--dataset",
        default="restaurant",
        choices=["restaurant", "pension"],
        help="Benchmark dataset to evaluate.",
    )
    parser.add_argument(
        "--sql-only",
        action="store_true",
        help="Evaluate only SQL questions from the selected benchmark.",
    )
    parser.add_argument("--benchmark", default=None, help="Optional path to custom benchmark JSON.")
    parser.add_argument(
        "--save-path",
        default=None,
        help="Optional output path for JSON results (defaults to eval/latest_results.json for restaurant, or required/pension_results.json for pension).",
    )
    parser.add_argument(
        "--provider",
        default="gemini",
        choices=["gemini", "bedrock"],
        help="LLM provider: 'gemini' or 'bedrock' (AWS Bedrock Claude via boto3).",
    )
    parser.add_argument("--model", default=None, help="Model name or Bedrock model ID.")
    parser.add_argument("--region", default=DEFAULT_BEDROCK_REGION, help="AWS region for Bedrock.")
    parser.add_argument("--embedding", default="local", choices=["local", "gemini", "bedrock"])
    parser.add_argument("--schema-k", type=int, default=3)
    parser.add_argument("--doc-k", type=int, default=3)
    args = parser.parse_args()

    api_key = os.getenv("GOOGLE_API_KEY", "")
    mode = "full" if args.live else "retrieval_only"
    default_save = (
        EVAL_DIR / "pension_baseline.json"
        if args.dataset == "pension"
        else LATEST_RESULTS_FILE
    )
    save_target = Path(args.save_path) if args.save_path else default_save
    report = run_evaluation(
        mode=mode,
        dataset=args.dataset,
        sql_only=args.sql_only,
        provider=args.provider,
        api_key=api_key,
        aws_region=args.region,
        model=args.model,
        embedding_mode=args.embedding,
        schema_top_k=args.schema_k,
        doc_top_k=args.doc_k,
        benchmark_path=args.benchmark,
        save_path=save_target,
    )
    _print_summary(report)
