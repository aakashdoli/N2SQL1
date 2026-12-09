"""Tests for the database module, including read-only enforcement and sanitization."""

import sqlite3

import pandas as pd
import pytest

from src.database import (
    ReadOnlyQueryError,
    build_schema_summary,
    get_row_count,
    get_sample_rows,
    get_table_names,
    get_table_schema,
    load_csv_to_db,
    run_query,
    sanitize_db_filename,
    validate_read_only_sql,
    validate_sqlite_db,
    validate_table_name,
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

    def test_select_with_cte(self, sample_db):
        sql = "WITH older AS (SELECT * FROM users WHERE age >= 30) SELECT COUNT(*) AS cnt FROM older;"
        df = run_query(sql, sample_db)
        assert df["cnt"].iloc[0] == 2

    def test_aggregate_query(self, sample_db):
        df = run_query("SELECT AVG(age) AS avg_age FROM users;", sample_db)
        assert abs(df["avg_age"].iloc[0] - 30.0) < 0.01

    def test_allows_semicolon_and_keywords_inside_string_literal(self, sample_db):
        df = run_query(
            "SELECT * FROM users WHERE name != 'DROP TABLE; DELETE';", sample_db
        )
        assert len(df) == 3

    def test_allows_leading_comment(self, sample_db):
        df = run_query("-- count users\nSELECT COUNT(*) AS cnt FROM users;", sample_db)
        assert df["cnt"].iloc[0] == 3

    def test_invalid_query_raises(self, sample_db):
        with pytest.raises(Exception):
            run_query("SELECT * FROM nonexistent_table;", sample_db)


class TestReadOnlyEnforcement:
    @pytest.mark.parametrize(
        "bad_sql",
        [
            "",
            "   ",
            "DROP TABLE users;",
            "DELETE FROM users;",
            "UPDATE users SET age = 99;",
            "INSERT INTO users (name, age) VALUES ('Eve', 22);",
            "ALTER TABLE users ADD COLUMN email TEXT;",
            "CREATE TABLE hacked (x INT);",
            "PRAGMA table_info(users);",
            "ATTACH DATABASE ':memory:' AS extra;",
            "SELECT * FROM users; DROP TABLE users;",
            "WITH x AS (SELECT 1) DELETE FROM users;",
        ],
    )
    def test_blocks_unsafe_statements(self, sample_db, bad_sql):
        with pytest.raises(ReadOnlyQueryError):
            run_query(bad_sql, sample_db)

        # Ensure data remained untouched
        assert get_row_count(sample_db, "users") == 3

    def test_validate_read_only_sql_accepts_select(self):
        assert validate_read_only_sql("  SELECT 1; ") == "SELECT 1;"


class TestValidationHelpers:
    @pytest.mark.parametrize("name", ["users", "sales_2026", "_private", "Table1"])
    def test_valid_table_names(self, name):
        assert validate_table_name(name) == name

    @pytest.mark.parametrize(
        "bad_name",
        [
            "",
            "   ",
            "123abc",
            "users; DROP TABLE x",
            "../evil",
            "my table",
            "sqlite_master",
        ],
    )
    def test_invalid_table_names(self, bad_name):
        with pytest.raises(ValueError):
            validate_table_name(bad_name)

    def test_sanitize_db_filename_strips_traversal(self):
        assert sanitize_db_filename("../../secret/my data.db") == "my_data.db"
        assert sanitize_db_filename("sales.sqlite3") == "sales.sqlite3"

    @pytest.mark.parametrize("bad_file", ["", "..", "notes.txt", ".db"])
    def test_sanitize_db_filename_rejects_invalid(self, bad_file):
        with pytest.raises(ValueError):
            sanitize_db_filename(bad_file)

    def test_validate_sqlite_db(self, sample_db, tmp_path):
        assert validate_sqlite_db(sample_db) is True

        fake_db = tmp_path / "fake.db"
        fake_db.write_text("not a sqlite file")
        assert validate_sqlite_db(str(fake_db)) is False
        assert validate_sqlite_db(str(tmp_path / "missing.db")) is False


class TestSchemaAndInspection:
    def test_get_table_names(self, sample_db):
        tables = get_table_names(sample_db)
        assert tables == ["users"]

    def test_empty_db(self, tmp_path):
        db_path = str(tmp_path / "empty.db")
        sqlite3.connect(db_path).close()
        assert get_table_names(db_path) == []
        assert build_schema_summary(db_path) == "The database has no tables."

    def test_get_table_schema(self, sample_db):
        cols = get_table_schema(sample_db, "users")
        types = {c["name"]: c["type"] for c in cols}
        assert list(types.keys()) == ["id", "name", "age"]
        assert types["id"] == "INTEGER"
        assert types["name"] == "TEXT"

    def test_get_row_count(self, sample_db):
        assert get_row_count(sample_db, "users") == 3

    def test_get_sample_rows(self, sample_db):
        assert len(get_sample_rows(sample_db, "users", n=2)) == 2
        assert len(get_sample_rows(sample_db, "users", n=100)) == 3

    def test_build_schema_summary(self, sample_db):
        summary = build_schema_summary(sample_db)
        assert "users" in summary
        assert "3 rows" in summary
        assert "name (TEXT)" in summary


class TestLoadCsvToDb:
    def test_load_csv(self, sample_csv, tmp_path):
        db_path = str(tmp_path / "from_csv.db")
        rows = load_csv_to_db(sample_csv, db_path, "products")
        assert rows == 3
        assert "products" in get_table_names(db_path)
        df = run_query("SELECT * FROM products;", db_path)
        assert len(df) == 3

    def test_column_cleaning_and_deduplication(self, tmp_path):
        csv_path = str(tmp_path / "messy.csv")
        pd.DataFrame(
            {"First Name": ["A"], "Last-Name": ["B"], " First Name ": ["C"]}
        ).to_csv(csv_path, index=False)
        db_path = str(tmp_path / "messy.db")
        load_csv_to_db(csv_path, db_path, "people")
        names = [c["name"] for c in get_table_schema(db_path, "people")]
        assert names == ["First_Name", "Last_Name", "First_Name_1"]

    def test_load_csv_rejects_invalid_table_name(self, sample_csv, tmp_path):
        db_path = str(tmp_path / "bad.db")
        with pytest.raises(ValueError):
            load_csv_to_db(sample_csv, db_path, "../evil")
