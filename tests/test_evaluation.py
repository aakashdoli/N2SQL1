"""Tests for the 30-question RAG evaluation benchmark suite."""

import pandas as pd
import pytest

from src.evaluation import (
    _AdaptivePacer,
    dataframes_equivalent,
    load_benchmark_questions,
    run_evaluation,
)


def test_benchmark_has_30_valid_questions():
    questions = load_benchmark_questions()
    assert len(questions) == 30
    sql_qs = [q for q in questions if q["category"] == "sql"]
    doc_qs = [q for q in questions if q["category"] == "document"]
    assert len(sql_qs) == 15
    assert len(doc_qs) == 15


def test_dataframes_equivalent_handles_aliases_order_and_rounding():
    df_a = pd.DataFrame({"region": ["West", "East"], "rev": [123.456, 99.0]})
    df_b = pd.DataFrame({"store_region": ["east", "WEST"], "total": [99, 123.46]})
    assert dataframes_equivalent(df_a, df_b) is True

    df_c = pd.DataFrame({"region": ["West"], "rev": [999.0]})
    assert dataframes_equivalent(df_a, df_c) is False


def test_offline_30_question_evaluation_runs_end_to_end(tmp_path):
    save_file = tmp_path / "results.json"
    report = run_evaluation(
        mode="retrieval_only",
        embedding_mode="local",
        schema_top_k=3,
        doc_top_k=3,
        save_path=save_file,
    )

    assert save_file.exists()
    assert report["total_questions"] == 30
    assert report["sql_questions"] == 15
    assert report["doc_questions"] == 15

    summary = report["summary"]
    assert summary["router_accuracy_pct"] >= 90.0
    assert summary["schema_table_recall_pct"] >= 90.0
    assert summary["avg_prompt_token_savings_pct"] >= 50.0
    assert summary["doc_page_hit_at_1_pct"] >= 90.0
    assert summary["doc_page_hit_at_k_pct"] >= 95.0
    assert summary["sql_accuracy_with_rag_pct"] is None


def test_adaptive_pacer_retries_503_and_stops_at_limit(monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr("src.evaluation.time.sleep", lambda s: sleeps.append(s))

    # Succeeds after two transient 503 errors
    pacer = _AdaptivePacer()
    attempts = {"count": 0}

    def flaky_call():
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("503 UNAVAILABLE: This model is currently experiencing high demand.")
        return "SELECT 1;"

    assert pacer.run(flaky_call, max_retries=3) == "SELECT 1;"
    assert attempts["count"] == 3
    assert len(sleeps) == 2

    # Stops once max_retries is reached
    sleeps.clear()
    always_503_calls = {"count": 0}

    def always_unavailable():
        always_503_calls["count"] += 1
        raise RuntimeError("503 UNAVAILABLE")

    with pytest.raises(RuntimeError, match="503 UNAVAILABLE"):
        pacer.run(always_unavailable, max_retries=2)

    assert always_503_calls["count"] == 3  # 1 initial + 2 retries
    assert len(sleeps) == 2

