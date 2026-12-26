"""Tests for the deterministic synthetic Pension & Insurance database."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from src.database import run_query
from src.evaluation import PENSION_BENCHMARK_FILE, run_evaluation
from src.seed_pension import PENSION_TABLE_DESCRIPTIONS, seed_pension

EXPECTED_TABLES = [
    "claims",
    "contributions",
    "customers",
    "insurance_policies",
    "pension_plans",
]


def _dump_all_rows(db_path: str) -> dict[str, list[tuple]]:
    conn = sqlite3.connect(db_path)
    try:
        out = {}
        for table in EXPECTED_TABLES:
            out[table] = conn.execute(f"SELECT * FROM {table} ORDER BY 1;").fetchall()
        return out
    finally:
        conn.close()


def test_seed_pension_is_deterministic(tmp_path):
    db1 = tmp_path / "pension_a.db"
    db2 = tmp_path / "pension_b.db"

    counts1 = seed_pension(db1)
    counts2 = seed_pension(db2)

    assert counts1 == counts2
    assert sorted(counts1.keys()) == EXPECTED_TABLES
    assert set(PENSION_TABLE_DESCRIPTIONS.keys()) == set(EXPECTED_TABLES)
    assert _dump_all_rows(str(db1)) == _dump_all_rows(str(db2))


def test_seed_pension_has_200_synthetic_customers_and_no_pii_or_seb(tmp_path):
    db = tmp_path / "pension.db"
    counts = seed_pension(db)
    assert counts["customers"] == 200
    assert counts["pension_plans"] >= 200
    assert counts["contributions"] >= 1000
    assert counts["insurance_policies"] >= 150
    assert counts["claims"] >= 50

    conn = sqlite3.connect(str(db))
    try:
        names = [r[0] for r in conn.execute("SELECT customer_name FROM customers ORDER BY customer_id;").fetchall()]
        assert names == [f"Customer {i:03d}" for i in range(1, 201)]

        # Ensure no Swedish personnummer pattern (YYYYMMDD-XXXX) or SEB branding exists anywhere
        personnummer_re = re.compile(r"\b\d{6,8}-\d{4}\b")
        for table in EXPECTED_TABLES:
            for row in conn.execute(f"SELECT * FROM {table};").fetchall():
                joined = " ".join(str(v) for v in row if v is not None)
                assert not personnummer_re.search(joined), f"Found personal number pattern in {table}: {joined}"
                assert "seb" not in joined.lower(), f"Found forbidden brand text in {table}: {joined}"
    finally:
        conn.close()


def test_seed_pension_foreign_keys_and_domain_invariants(tmp_path):
    db = tmp_path / "pension.db"
    seed_pension(db)

    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        # 1. All foreign key links valid
        fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
        assert fk_violations == []

        # 2. Pension plans start on/after customer joined_date and have positive balance/fee
        bad_plans = conn.execute(
            """
            SELECT COUNT(*) FROM pension_plans p
            JOIN customers c ON p.customer_id = c.customer_id
            WHERE p.start_date < c.joined_date
               OR p.annual_fee_pct <= 0
               OR p.current_balance_sek <= 0;
            """
        ).fetchone()[0]
        assert bad_plans == 0

        # 3. Contributions are on/after plan start_date and strictly positive
        bad_contribs = conn.execute(
            """
            SELECT COUNT(*) FROM contributions ct
            JOIN pension_plans p ON ct.plan_id = p.plan_id
            WHERE ct.contribution_date < p.start_date
               OR ct.amount_sek <= 0;
            """
        ).fetchone()[0]
        assert bad_contribs == 0

        # 4. Insurance policies start on/after joined_date, end_date > start_date when present
        bad_policies = conn.execute(
            """
            SELECT COUNT(*) FROM insurance_policies ip
            JOIN customers c ON ip.customer_id = c.customer_id
            WHERE ip.start_date < c.joined_date
               OR ip.monthly_premium_sek <= 0
               OR ip.coverage_amount_sek <= 0
               OR (ip.status = 'Active' AND ip.end_date IS NOT NULL)
               OR (ip.status != 'Active' AND (ip.end_date IS NULL OR ip.end_date <= ip.start_date));
            """
        ).fetchone()[0]
        assert bad_policies == 0

        # 5. Claims are NEVER before policy start, NEVER after policy end, never exceed coverage,
        #    approved_amount <= claimed_amount, and decision_date >= claim_date
        bad_claims = conn.execute(
            """
            SELECT COUNT(*) FROM claims cl
            JOIN insurance_policies ip ON cl.policy_id = ip.policy_id
            WHERE cl.claim_date < ip.start_date
               OR (ip.end_date IS NOT NULL AND cl.claim_date > ip.end_date)
               OR cl.claimed_amount_sek <= 0
               OR cl.claimed_amount_sek > ip.coverage_amount_sek
               OR cl.approved_amount_sek < 0
               OR cl.approved_amount_sek > cl.claimed_amount_sek
               OR (cl.status = 'Approved' AND (cl.approved_amount_sek <= 0 OR cl.decision_date IS NULL))
               OR (cl.status = 'Rejected' AND (cl.approved_amount_sek != 0 OR cl.decision_date IS NULL))
               OR (cl.status = 'Pending' AND (cl.approved_amount_sek != 0 OR cl.decision_date IS NOT NULL))
               OR (cl.decision_date IS NOT NULL AND cl.decision_date < cl.claim_date);
            """
        ).fetchone()[0]
        assert bad_claims == 0
    finally:
        conn.close()


def test_pension_benchmark_has_15_valid_questions_and_runs_offline(tmp_path):
    questions = json.loads(Path(PENSION_BENCHMARK_FILE).read_text(encoding="utf-8"))
    assert len(questions) == 15
    difficulties = [q["difficulty"] for q in questions]
    assert difficulties.count("easy") == 5
    assert difficulties.count("medium") == 5
    assert difficulties.count("hard") == 5

    db = tmp_path / "pension.db"
    seed_pension(db)
    for q in questions:
        df = run_query(q["reference_sql"], str(db))
        assert not df.empty, f"Reference SQL for {q['id']} returned 0 rows"

    report = run_evaluation(
        mode="retrieval_only",
        dataset="pension",
        save_path=None,
    )
    assert report["total_questions"] == 15
    assert report["summary"]["schema_table_recall_pct"] == 100.0

