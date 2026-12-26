"""Create a deterministic, made-up Pension & Insurance SQLite database.

All names, amounts (in SEK), and dates are completely synthetic and use a fixed
random seed and fixed reference dates so every run produces identical data.
Contains 5 linked tables:
  customers, pension_plans, contributions, insurance_policies, claims.

Usage:
    python -m src.seed_pension
"""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from src.database import DB_DIR, get_row_count, get_table_names

PENSION_DB_FILE = DB_DIR / "pension.db"

FIXED_SEED = 20260110
DATA_END_DATE = date(2026, 11, 30)
DECISION_CUTOFF_DATE = date(2026, 12, 1)

PENSION_TABLE_DESCRIPTIONS: dict[str, str] = {
    "customers": (
        "Synthetic pension and insurance customer records (Customer 001 to Customer 200) "
        "with customer_id, customer_name, birth_year, Swedish region (Stockholm, Gothenburg, "
        "Malmo, Uppsala, Linkoping, Umea), employment_status (Employed, Self-Employed, Retired), "
        "and joined_date (YYYY-MM-DD)."
    ),
    "pension_plans": (
        "Customer pension plans linked by customer_id to customers, storing plan_id, plan_type "
        "(Occupational, Private, Index), risk_profile (Conservative, Balanced, Growth), "
        "start_date, status (Active, Paused, PaidOut), annual_fee_pct, and current_balance_sek in SEK."
    ),
    "contributions": (
        "Individual pension contribution deposits linked by plan_id to pension_plans, with "
        "contribution_id, contribution_date (YYYY-MM-DD), source (Employer or Personal), "
        "and amount_sek in SEK."
    ),
    "insurance_policies": (
        "Customer insurance policies linked by customer_id to customers, with policy_id, "
        "policy_type (Life, IncomeProtection, Health, Accident), start_date, end_date (NULL when Active), "
        "status (Active, Expired, Cancelled), monthly_premium_sek, and coverage_amount_sek in SEK."
    ),
    "claims": (
        "Insurance claim submissions linked by policy_id to insurance_policies, with claim_id, "
        "claim_date, claim_type (Medical, Disability, Accident, IncomeLoss), claimed_amount_sek, "
        "approved_amount_sek (0 for Rejected or Pending), status (Approved, Rejected, Pending), "
        "and decision_date (NULL when Pending)."
    ),
}

_REGIONS = ["Stockholm", "Gothenburg", "Malmo", "Uppsala", "Linkoping", "Umea"]
_REGION_WEIGHTS = [32, 22, 18, 12, 9, 7]

_EMPLOYMENT_STATUSES = ["Employed", "Self-Employed", "Retired"]
_PLAN_TYPES = ["Occupational", "Private", "Index"]
_RISK_PROFILES = ["Conservative", "Balanced", "Growth"]
_POLICY_TYPES = ["Life", "IncomeProtection", "Health", "Accident"]
_CLAIM_TYPE_BY_POLICY = {
    "Life": ["Medical", "Disability"],
    "IncomeProtection": ["IncomeLoss", "Disability"],
    "Health": ["Medical", "Disability"],
    "Accident": ["Accident", "Medical"],
}


def _random_date(rng: random.Random, start: date, end: date) -> date:
    if end <= start:
        return start
    delta = (end - start).days
    return start + timedelta(days=rng.randint(0, delta))


def seed_pension(db_path: Path | str | None = None) -> dict[str, int]:
    """Generate the deterministic 5-table pension & insurance SQLite database.

    Returns:
        Dictionary mapping table name to row count.
    """
    target_db = Path(db_path) if db_path is not None else PENSION_DB_FILE
    target_db.parent.mkdir(parents=True, exist_ok=True)
    if target_db.exists():
        target_db.unlink()

    rng = random.Random(FIXED_SEED)
    conn = sqlite3.connect(str(target_db))
    conn.execute("PRAGMA foreign_keys = ON;")
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL,
            birth_year INTEGER NOT NULL,
            region TEXT NOT NULL,
            employment_status TEXT NOT NULL,
            joined_date TEXT NOT NULL
        );

        CREATE TABLE pension_plans (
            plan_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL,
            risk_profile TEXT NOT NULL,
            start_date TEXT NOT NULL,
            status TEXT NOT NULL,
            annual_fee_pct REAL NOT NULL,
            current_balance_sek REAL NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE contributions (
            contribution_id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL,
            contribution_date TEXT NOT NULL,
            source TEXT NOT NULL,
            amount_sek REAL NOT NULL,
            FOREIGN KEY (plan_id) REFERENCES pension_plans(plan_id)
        );

        CREATE TABLE insurance_policies (
            policy_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            policy_type TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT,
            status TEXT NOT NULL,
            monthly_premium_sek REAL NOT NULL,
            coverage_amount_sek REAL NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE TABLE claims (
            claim_id INTEGER PRIMARY KEY,
            policy_id INTEGER NOT NULL,
            claim_date TEXT NOT NULL,
            claim_type TEXT NOT NULL,
            claimed_amount_sek REAL NOT NULL,
            approved_amount_sek REAL NOT NULL,
            status TEXT NOT NULL,
            decision_date TEXT,
            FOREIGN KEY (policy_id) REFERENCES insurance_policies(policy_id)
        );
        """
    )

    # 1. Seed 200 synthetic customers ("Customer 001" .. "Customer 200")
    customer_meta: dict[int, tuple[int, str, date]] = {}
    customers_rows = []
    for cid in range(1, 201):
        name = f"Customer {cid:03d}"
        birth_year = rng.randint(1956, 1998)
        region = rng.choices(_REGIONS, weights=_REGION_WEIGHTS, k=1)[0]
        if birth_year <= 1961:
            emp = "Retired"
        else:
            emp = rng.choices(["Employed", "Self-Employed"], weights=[78, 22], k=1)[0]
        joined = _random_date(rng, date(2018, 1, 1), date(2024, 6, 30))
        customer_meta[cid] = (birth_year, emp, joined)
        customers_rows.append((cid, name, birth_year, region, emp, joined.isoformat()))

    cur.executemany(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?);",
        customers_rows,
    )

    # 2. Seed pension_plans and contributions
    plan_id = 1
    contrib_id = 1
    plans_rows = []
    contrib_rows = []

    fee_by_type = {
        "Occupational": [0.35, 0.45, 0.55],
        "Private": [0.55, 0.65, 0.85],
        "Index": [0.20, 0.25, 0.30],
    }

    for cid in range(1, 201):
        birth_year, emp, joined = customer_meta[cid]
        # Every customer has 1 plan; 30% also have a second plan
        num_plans = 2 if rng.random() < 0.30 else 1
        chosen_types = rng.sample(_PLAN_TYPES, k=num_plans)

        for plan_type in chosen_types:
            start = _random_date(rng, joined, date(2024, 12, 1))
            if emp == "Retired" and rng.random() < 0.65:
                status = "PaidOut"
            elif rng.random() < 0.14:
                status = "Paused"
            else:
                status = "Active"

            if birth_year <= 1966:
                risk = rng.choices(_RISK_PROFILES, weights=[55, 35, 10], k=1)[0]
            elif birth_year >= 1986:
                risk = rng.choices(_RISK_PROFILES, weights=[10, 35, 55], k=1)[0]
            else:
                risk = rng.choices(_RISK_PROFILES, weights=[20, 50, 30], k=1)[0]

            fee_pct = rng.choice(fee_by_type[plan_type])

            # Generate quarterly/semi-annual contributions from plan start through Nov 2026
            total_contrib = 0.0
            first_year = max(start.year, 2022)
            for yr in range(first_year, 2027):
                if status == "PaidOut" and yr >= 2025:
                    continue
                if status == "Paused" and yr == 2026:
                    continue

                # 2 to 4 deposits per year for Active plans, 1 to 2 for Paused/PaidOut
                n_deposits = rng.randint(2, 4) if status == "Active" else rng.randint(1, 2)
                for _ in range(n_deposits):
                    yr_start = max(start, date(yr, 1, 1))
                    yr_end = min(DATA_END_DATE, date(yr, 12, 28))
                    if yr_start > yr_end:
                        continue
                    c_date = _random_date(rng, yr_start, yr_end)
                    if plan_type == "Occupational":
                        source = "Employer" if rng.random() < 0.85 else "Personal"
                    else:
                        source = "Personal" if rng.random() < 0.80 else "Employer"

                    base_amount = {
                        "Occupational": rng.uniform(2500.0, 9500.0),
                        "Private": rng.uniform(1200.0, 6000.0),
                        "Index": rng.uniform(1000.0, 5500.0),
                    }[plan_type]
                    amount = round(base_amount, 2)
                    total_contrib += amount
                    contrib_rows.append(
                        (contrib_id, plan_id, c_date.isoformat(), source, amount)
                    )
                    contrib_id += 1

            # Realistic balance in SEK (contributions + prior savings & investment growth)
            prior_seed = rng.uniform(15000.0, 120000.0)
            growth_factor = {"Conservative": 1.06, "Balanced": 1.14, "Growth": 1.24}[risk]
            balance_sek = round((total_contrib + prior_seed) * growth_factor, 2)

            plans_rows.append(
                (
                    plan_id,
                    cid,
                    plan_type,
                    risk,
                    start.isoformat(),
                    status,
                    fee_pct,
                    balance_sek,
                )
            )
            plan_id += 1

    cur.executemany(
        "INSERT INTO pension_plans VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
        plans_rows,
    )
    cur.executemany(
        "INSERT INTO contributions VALUES (?, ?, ?, ?, ?);",
        contrib_rows,
    )

    # 3. Seed insurance_policies and claims
    policy_id = 1
    claim_id = 1
    policies_rows = []
    claims_rows = []

    coverage_tiers = {
        "Life": [500000.0, 1000000.0, 1500000.0, 2000000.0],
        "IncomeProtection": [150000.0, 250000.0, 350000.0, 500000.0],
        "Health": [100000.0, 200000.0, 300000.0],
        "Accident": [200000.0, 400000.0, 750000.0],
    }

    for cid in range(1, 201):
        _, _, joined = customer_meta[cid]
        # 85% of customers have 1 or 2 insurance policies; 15% have none
        roll = rng.random()
        num_policies = 0 if roll < 0.15 else (1 if roll < 0.65 else 2)
        chosen_policies = rng.sample(_POLICY_TYPES, k=num_policies)

        for ptype in chosen_policies:
            start = _random_date(rng, joined, date(2025, 6, 1))
            status = rng.choices(
                ["Active", "Expired", "Cancelled"],
                weights=[72, 16, 12],
                k=1,
            )[0]

            if status == "Active":
                end_dt: date | None = None
            else:
                min_end = min(start + timedelta(days=90), DATA_END_DATE)
                end_dt = _random_date(rng, min_end, DATA_END_DATE)
                if end_dt <= start:
                    end_dt = start + timedelta(days=30)
                    if end_dt > DATA_END_DATE:
                        status = "Active"
                        end_dt = None

            coverage = rng.choice(coverage_tiers[ptype])
            premium = round(
                {
                    "Life": rng.uniform(220.0, 680.0),
                    "IncomeProtection": rng.uniform(350.0, 1150.0),
                    "Health": rng.uniform(420.0, 1350.0),
                    "Accident": rng.uniform(150.0, 480.0),
                }[ptype],
                2,
            )

            policies_rows.append(
                (
                    policy_id,
                    cid,
                    ptype,
                    start.isoformat(),
                    end_dt.isoformat() if end_dt else None,
                    status,
                    premium,
                    coverage,
                )
            )

            # Generate 0..2 claims strictly within the policy coverage window
            claim_window_end = end_dt if end_dt is not None else DATA_END_DATE
            if claim_window_end >= start and rng.random() < 0.48:
                n_claims = 2 if rng.random() < 0.25 else 1
                for _ in range(n_claims):
                    c_date = _random_date(rng, start, claim_window_end)
                    c_type = rng.choice(_CLAIM_TYPE_BY_POLICY[ptype])
                    max_claim = min(coverage * 0.40, 180000.0)
                    claimed = round(rng.uniform(2500.0, max(5000.0, max_claim)), 2)

                    c_status = rng.choices(
                        ["Approved", "Rejected", "Pending"],
                        weights=[66, 20, 14],
                        k=1,
                    )[0]

                    if c_status == "Approved":
                        ratio = rng.uniform(0.65, 1.0)
                        approved = round(min(claimed, claimed * ratio), 2)
                        max_dec = min(c_date + timedelta(days=45), DECISION_CUTOFF_DATE)
                        dec_dt = _random_date(rng, c_date, max_dec).isoformat()
                    elif c_status == "Rejected":
                        approved = 0.0
                        max_dec = min(c_date + timedelta(days=30), DECISION_CUTOFF_DATE)
                        dec_dt = _random_date(rng, c_date, max_dec).isoformat()
                    else:
                        approved = 0.0
                        dec_dt = None

                    claims_rows.append(
                        (
                            claim_id,
                            policy_id,
                            c_date.isoformat(),
                            c_type,
                            claimed,
                            approved,
                            c_status,
                            dec_dt,
                        )
                    )
                    claim_id += 1

            policy_id += 1

    cur.executemany(
        "INSERT INTO insurance_policies VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
        policies_rows,
    )
    cur.executemany(
        "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
        claims_rows,
    )

    conn.commit()
    conn.close()

    return {
        table: get_row_count(str(target_db), table)
        for table in get_table_names(str(target_db))
    }


if __name__ == "__main__":
    counts = seed_pension()
    print(f"Seeded {PENSION_DB_FILE} with {len(counts)} tables:")
    for name, rows in counts.items():
        print(f"  - {name:<22} {rows:>5} rows")
