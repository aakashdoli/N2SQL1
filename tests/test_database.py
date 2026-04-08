"""Tests for the database module."""

import os
import tempfile
import sqlite3
import pytest
import pandas as pd

from src.database import (
    run_query,
    get_table_names,
    get_table_schema,
    get_row_count,
    get_sample_rows,
    build_schema_summary,
    load_csv_to_db,
)


@pytest.fixture
def sample_db(tmp_path):
    """Create a temporary SQLite database with test data."""
    db_path = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, age INTEGER)"
    )
    cursor.executemany(
        "INSERT INTO users (name, age) VALUES (?, ?)",
        [("Alice", 30), ("Bob", 25), ("Charlie", 35)],
    )
    conn.commit()
    conn.close()
    return db_path


@pytest.fixture
def sample_csv(tmp_path):
    """Create a temporary CSV file."""
    csv_path = str(tmp_path / "test.csv")
    df = pd.DataFrame(
        {"product": ["Apple", "Banana", "Cherry"], "price": [1.5, 0.5, 3.0]}
    )
    df.to_csv(csv_path, index=False)
    return csv_path


class TestRunQuery:
    def test_select_all(self, sample_db):
        df = run_query("SELECT * FROM users;", sample_db)
        assert len(df) == 3
        assert list(df.columns) == ["id", "name", "age"]

    def test_select_with_where(self, sample_db):
        df = run_query("SELECT name FROM users WHERE age > 28;", sample_db)
        assert len(df) == 2
        assert set(df["name"]) == {"Alice", "Charlie"}

    def test_aggregate_query(self, sample_db):
        df = run_query("SELECT AVG(age) as avg_age FROM users;", sample_db)
        assert abs(df["avg_age"].iloc[0] - 30.0) < 0.01

    def test_invalid_query_raises(self, sample_db):
        with pytest.raises(Exception):
            run_query("SELECT * FROM nonexistent_table;", sample_db)


class TestGetTableNames:
    def test_returns_tables(self, sample_db):
        tables = get_table_names(sample_db)
        assert "users" in tables

    def test_empty_db(self, tmp_path):
        db_path = str(tmp_path / "empty.db")
        sqlite3.connect(db_path).close()
        assert get_table_names(db_path) == []


class TestGetTableSchema:
    def test_returns_columns(self, sample_db):
        cols = get_table_schema(sample_db, "users")
        names = [c["name"] for c in cols]
        assert names == ["id", "name", "age"]

    def test_column_types(self, sample_db):
        cols = get_table_schema(sample_db, "users")
        types = {c["name"]: c["type"] for c in cols}
        assert types["id"] == "INTEGER"
        assert types["name"] == "TEXT"


class TestGetRowCount:
    def test_count(self, sample_db):
        assert get_row_count(sample_db, "users") == 3


class TestGetSampleRows:
    def test_sample_limit(self, sample_db):
        df = get_sample_rows(sample_db, "users", n=2)
        assert len(df) == 2

    def test_sample_all(self, sample_db):
        df = get_sample_rows(sample_db, "users", n=100)
        assert len(df) == 3


class TestBuildSchemaSummary:
    def test_contains_table_info(self, sample_db):
        summary = build_schema_summary(sample_db)
        assert "users" in summary
        assert "3 rows" in summary
        assert "name" in summary


class TestLoadCsvToDb:
    def test_load_csv(self, sample_csv, tmp_path):
        db_path = str(tmp_path / "from_csv.db")
        rows = load_csv_to_db(sample_csv, db_path, "products")
        assert rows == 3
        assert "products" in get_table_names(db_path)
        df = run_query("SELECT * FROM products;", db_path)
        assert len(df) == 3

    def test_column_cleaning(self, tmp_path):
        csv_path = str(tmp_path / "messy.csv")
        pd.DataFrame({"First Name": ["A"], "Last Name": ["B"]}).to_csv(
            csv_path, index=False
        )
        db_path = str(tmp_path / "messy.db")
        load_csv_to_db(csv_path, db_path, "people")
        cols = get_table_schema(db_path, "people")
        names = [c["name"] for c in cols]
        assert "First_Name" in names
        assert "Last_Name" in names
