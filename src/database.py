"""Database connection, validation, and safe read-only query execution."""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

DB_DIR = Path(__file__).parent.parent / "data"
DB_DIR.mkdir(exist_ok=True)

_TABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")

_FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b("
    r"INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|"
    r"ATTACH|DETACH|PRAGMA|VACUUM|REINDEX|"
    r"BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE"
    r")\b",
    re.IGNORECASE,
)

_ALLOWED_AUTHORIZER_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
}
if hasattr(sqlite3, "SQLITE_RECURSIVE"):
    _ALLOWED_AUTHORIZER_ACTIONS.add(sqlite3.SQLITE_RECURSIVE)


class ReadOnlyQueryError(ValueError):
    """Raised when a SQL statement is not a valid single read-only query."""


def _quote_ident(identifier: str) -> str:
    """Safely double-quote a SQLite identifier."""
    return '"' + identifier.replace('"', '""') + '"'


def validate_table_name(table_name: str) -> str:
    """Validate a SQL table name against injection and path traversal.

    Args:
        table_name: Candidate SQL table name.

    Returns:
        The stripped valid table name.

    Raises:
        ValueError: If the name is empty, reserved, or contains invalid characters.
    """
    cleaned = table_name.strip()
    if not _TABLE_NAME_RE.match(cleaned):
        raise ValueError(
            "Table name must start with a letter or underscore and contain only "
            "letters, numbers, and underscores (max 64 characters)."
        )
    if cleaned.lower().startswith("sqlite_"):
        raise ValueError("Table name cannot start with the reserved 'sqlite_' prefix.")
    return cleaned


def sanitize_db_filename(filename: str) -> str:
    """Sanitize an uploaded SQLite database filename to prevent path traversal.

    Args:
        filename: Original uploaded filename.

    Returns:
        Safe basename guaranteed to have no directory components.

    Raises:
        ValueError: If the filename is empty or has an unsupported extension.
    """
    basename = Path(filename).name
    if not basename or basename in {".", ".."}:
        raise ValueError("Invalid database filename.")

    safe = _SAFE_FILENAME_RE.sub("_", basename)
    suffix = Path(safe).suffix.lower()
    if suffix not in {".db", ".sqlite", ".sqlite3"}:
        raise ValueError("Database file must have a .db, .sqlite, or .sqlite3 extension.")

    stem = Path(safe).stem.strip("._")
    if not stem:
        raise ValueError("Invalid database filename.")

    return f"{stem}{suffix}"


def _strip_comments_and_literals(sql: str) -> str:
    """Replace SQL comments and quoted literals with spaces for structural analysis."""
    result: list[str] = []
    i = 0
    n = len(sql)

    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        # Line comment: -- ... \n
        if ch == "-" and nxt == "-":
            i += 2
            while i < n and sql[i] != "\n":
                i += 1
            result.append(" ")
            continue

        # Block comment: /* ... */
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i = i + 2 if i + 1 < n else n
            result.append(" ")
            continue

        # Single- or double-quoted string/identifier
        if ch in ("'", '"'):
            quote = ch
            i += 1
            while i < n:
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            result.append(" ")
            continue

        result.append(ch)
        i += 1

    return "".join(result)


def validate_read_only_sql(sql: str) -> str:
    """Ensure a SQL string is a single read-only SELECT or WITH query.

    Args:
        sql: The SQL query string to validate.

    Returns:
        The trimmed SQL query string.

    Raises:
        ReadOnlyQueryError: If the query is empty, multi-statement, or mutating.
    """
    if not sql or not sql.strip():
        raise ReadOnlyQueryError("SQL query is empty.")

    cleaned = sql.strip()
    stripped = _strip_comments_and_literals(cleaned).strip()

    # Allow a single optional trailing semicolon
    if stripped.endswith(";"):
        stripped = stripped[:-1].strip()

    if not stripped:
        raise ReadOnlyQueryError("SQL query contains no executable statement.")

    if ";" in stripped:
        raise ReadOnlyQueryError("Multiple SQL statements are not allowed.")

    first_token = stripped.split(None, 1)[0].upper()
    if first_token not in {"SELECT", "WITH"}:
        raise ReadOnlyQueryError(
            f"Only read-only SELECT queries are allowed (got '{first_token}')."
        )

    forbidden = _FORBIDDEN_SQL_KEYWORDS.search(stripped)
    if forbidden:
        raise ReadOnlyQueryError(
            f"Statement contains forbidden keyword '{forbidden.group(1).upper()}'."
        )

    return cleaned


def _read_only_authorizer(
    action_code: int,
    arg1: str | None,
    arg2: str | None,
    db_name: str | None,
    trigger_name: str | None,
) -> int:
    """SQLite authorizer callback permitting read-only operations only."""
    if action_code in _ALLOWED_AUTHORIZER_ACTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@contextmanager
def get_connection(db_path: str, *, read_only: bool = False):
    """Context manager for safe SQLite database connections.

    Args:
        db_path: Path to the SQLite database file.
        read_only: If True, opens the database in SQLite read-only URI mode
            and attaches a read-only authorizer.
    """
    if read_only:
        resolved = Path(db_path).resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Database file not found: {db_path}")
        uri = f"{resolved.as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.set_authorizer(_read_only_authorizer)
    else:
        conn = sqlite3.connect(db_path)

    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def validate_sqlite_db(db_path: str) -> bool:
    """Check whether a file is a valid readable SQLite database."""
    path = Path(db_path)
    if not path.is_file():
        return False

    # Empty files are technically opened by sqlite3 as empty DBs,
    # but a valid non-empty SQLite file starts with the 16-byte header.
    size = path.stat().st_size
    if size > 0:
        with open(path, "rb") as f:
            header = f.read(16)
        if header != b"SQLite format 3\x00":
            return False

    try:
        with get_connection(str(path), read_only=True) as conn:
            conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' LIMIT 1"
            ).fetchall()
        return True
    except sqlite3.DatabaseError:
        return False


def run_query(sql: str, db_path: str) -> pd.DataFrame:
    """Execute a read-only SQL query and return results as a DataFrame.

    Args:
        sql: The SQL query string to execute (must be a single SELECT/WITH query).
        db_path: Path to the SQLite database file.

    Returns:
        DataFrame with query results.

    Raises:
        ReadOnlyQueryError: If the query is not read-only.
        sqlite3.Error: If the query is invalid or execution fails.
    """
    validated_sql = validate_read_only_sql(sql)
    with get_connection(db_path, read_only=True) as conn:
        return pd.read_sql_query(validated_sql, conn)


def get_table_names(db_path: str) -> list[str]:
    """Get all user table names in the database."""
    with get_connection(db_path, read_only=True) as conn:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        )
        return [row["name"] for row in cursor.fetchall()]


def get_table_schema(db_path: str, table_name: str) -> list[dict]:
    """Get column info for a specific table."""
    quoted = _quote_ident(table_name)
    # PRAGMA table_info requires read access without the strict SELECT-only authorizer
    resolved = Path(db_path).resolve()
    uri = f"{resolved.as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.execute(f"PRAGMA table_info({quoted})")
        return [
            {"name": row["name"], "type": row["type"], "notnull": bool(row["notnull"])}
            for row in cursor.fetchall()
        ]
    finally:
        conn.close()


def get_row_count(db_path: str, table_name: str) -> int:
    """Get the number of rows in a table."""
    quoted = _quote_ident(table_name)
    with get_connection(db_path, read_only=True) as conn:
        cursor = conn.execute(f"SELECT COUNT(*) AS cnt FROM {quoted}")
        return int(cursor.fetchone()["cnt"])


def get_sample_rows(db_path: str, table_name: str, n: int = 5) -> pd.DataFrame:
    """Get a sample of rows from a table."""
    limit = max(0, int(n))
    quoted = _quote_ident(table_name)
    with get_connection(db_path, read_only=True) as conn:
        return pd.read_sql_query(f"SELECT * FROM {quoted} LIMIT ?", conn, params=(limit,))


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
    safe_table = validate_table_name(table_name)
    df = pd.read_csv(csv_path)
    if df.columns.empty:
        raise ValueError("CSV file has no columns.")

    # Clean column names: strip whitespace, replace spaces/hyphens with underscores
    cleaned_cols: list[str] = []
    seen: dict[str, int] = {}
    for col in df.columns:
        base = re.sub(r"[\s\-]+", "_", str(col).strip()) or "column"
        if base in seen:
            seen[base] += 1
            cleaned_cols.append(f"{base}_{seen[base]}")
        else:
            seen[base] = 0
            cleaned_cols.append(base)
    df.columns = cleaned_cols

    with get_connection(db_path) as conn:
        df.to_sql(safe_table, conn, if_exists="replace", index=False)

    return len(df)
