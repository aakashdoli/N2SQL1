"""Tests for demo database seeding and McDonald's CSV data cleaning."""

import pandas as pd
import pytest

from src.database import get_row_count, get_table_schema, run_query
from src.seed_db import CSV_FILE, clean_mcdonalds_df, seed


def test_clean_mcdonalds_df_normalizes_like_and_age():
    raw = pd.DataFrame(
        {
            "Like": ["I hate it!-5", "-3", "0", "+4", "I love it!+5"],
            "Age": ["25", "40", "61", "19", "52"],
            "yummy": ["No", "No", "Yes", "Yes", "Yes"],
        }
    )
    cleaned = clean_mcdonalds_df(raw)
    assert list(cleaned["Like"]) == [-5, -3, 0, 4, 5]
    assert list(cleaned["Age"]) == [25, 40, 61, 19, 52]


def test_seed_creates_clean_demo_db(tmp_path):
    target_db = tmp_path / "demo.db"
    rows = seed(csv_path=CSV_FILE, db_path=target_db, table_name="survey")

    assert rows == 1453
    assert get_row_count(str(target_db), "survey") == 1453

    schema = {c["name"]: c["type"] for c in get_table_schema(str(target_db), "survey")}
    assert schema["Like"] == "INTEGER"
    assert schema["Age"] == "INTEGER"

    df = run_query(
        "SELECT MIN(Like) AS min_like, MAX(Like) AS max_like FROM survey;",
        str(target_db),
    )
    assert df["min_like"].iloc[0] == -5
    assert df["max_like"].iloc[0] == 5


def test_seed_missing_csv_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        seed(csv_path=tmp_path / "missing.csv", db_path=tmp_path / "out.db")
