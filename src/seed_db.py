"""Create the demo SQLite database from the bundled McDonald's survey CSV.

Usage:
    python -m src.seed_db
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.database import (
    DB_DIR,
    get_connection,
    get_row_count,
    get_table_names,
    validate_table_name,
)

DATA_DIR = Path(__file__).parent.parent / "data"
CSV_FILE = DATA_DIR / "mcdonalds.csv"
DB_FILE = DB_DIR / "demo.db"


def clean_mcdonalds_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize the McDonald's survey DataFrame for accurate SQL querying.

    - Converts mixed `Like` strings (e.g., 'I love it!+5', 'I hate it!-5', '+2')
      into clean integers (-5 to +5).
    - Ensures `Age` is stored as an integer.
    """
    cleaned = df.copy()
    cleaned.columns = [c.strip().replace(" ", "_") for c in cleaned.columns]

    if "Like" in cleaned.columns:
        extracted = cleaned["Like"].astype(str).str.extract(r"([+-]?\d+)", expand=False)
        cleaned["Like"] = pd.to_numeric(extracted, errors="coerce").astype("Int64")

    if "Age" in cleaned.columns:
        cleaned["Age"] = pd.to_numeric(cleaned["Age"], errors="coerce").astype("Int64")

    return cleaned


def seed(
    csv_path: Path | str | None = None,
    db_path: Path | str | None = None,
    table_name: str = "survey",
) -> int:
    """Load and clean the McDonald's survey CSV into a SQLite database.

    Returns:
        Number of rows loaded into the database.
    """
    source_csv = Path(csv_path) if csv_path is not None else CSV_FILE
    target_db = Path(db_path) if db_path is not None else DB_FILE

    if not source_csv.exists():
        raise FileNotFoundError(f"Demo CSV not found at {source_csv}")

    safe_table = validate_table_name(table_name)
    df = clean_mcdonalds_df(pd.read_csv(source_csv))

    target_db.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(str(target_db)) as conn:
        df.to_sql(safe_table, conn, if_exists="replace", index=False)

    print(f"Loaded {len(df)} rows into '{target_db}'")
    for t in get_table_names(str(target_db)):
        count = get_row_count(str(target_db), t)
        print(f"  Table '{t}': {count} rows")

    return len(df)


if __name__ == "__main__":
    seed()
