"""Database connection and query execution."""

import sqlite3
import pandas as pd
from pathlib import Path
from contextlib import contextmanager


DB_DIR = Path(__file__).parent.parent / "data"
DB_DIR.mkdir(exist_ok=True)


@contextmanager
def get_connection(db_path: str):
    """Context manager for safe database connections."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def run_query(sql: str, db_path: str) -> pd.DataFrame:
    """Execute a SQL query and return results as a DataFrame.

    Args:
        sql: The SQL query string to execute.
        db_path: Path to the SQLite database file.

    Returns:
        DataFrame with query results.

    Raises:
        sqlite3.Error: If the query is invalid or execution fails.
    """
    with get_connection(db_path) as conn:
        return pd.read_sql_query(sql, conn)


def get_table_names(db_path: str) -> list[str]:
    """Get all table names in the database."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        return [row["name"] for row in cursor.fetchall()]


def get_table_schema(db_path: str, table_name: str) -> list[dict]:
    """Get column info for a specific table."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(f"PRAGMA table_info('{table_name}')")
        return [
            {"name": row["name"], "type": row["type"], "notnull": bool(row["notnull"])}
            for row in cursor.fetchall()
        ]


def get_row_count(db_path: str, table_name: str) -> int:
    """Get the number of rows in a table."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(f"SELECT COUNT(*) as cnt FROM '{table_name}'")
        return cursor.fetchone()["cnt"]


def get_sample_rows(db_path: str, table_name: str, n: int = 5) -> pd.DataFrame:
    """Get a sample of rows from a table."""
    with get_connection(db_path) as conn:
        return pd.read_sql_query(f"SELECT * FROM '{table_name}' LIMIT {n}", conn)


def build_schema_summary(db_path: str) -> str:
    """Build a text summary of the full database schema.

    Used to give the LLM context about available tables and columns.
    """
    tables = get_table_names(db_path)
    if not tables:
        return "The database has no tables."

    parts = []
    for table in tables:
        cols = get_table_schema(db_path, table)
        count = get_row_count(db_path, table)
        col_list = ", ".join(f"{c['name']} ({c['type']})" for c in cols)
        parts.append(f"Table '{table}' ({count} rows): {col_list}")

    return "\n".join(parts)


def load_csv_to_db(csv_path: str, db_path: str, table_name: str) -> int:
    """Load a CSV file into a SQLite table.

    Args:
        csv_path: Path to the CSV file.
        db_path: Path to the SQLite database (created if missing).
        table_name: Name for the new table.

    Returns:
        Number of rows loaded.
    """
    df = pd.read_csv(csv_path)
    # Clean column names: strip whitespace, replace spaces with underscores
    df.columns = [c.strip().replace(" ", "_") for c in df.columns]

    with get_connection(db_path) as conn:
        df.to_sql(table_name, conn, if_exists="replace", index=False)

    return len(df)
