"""Create the demo SQLite database from the bundled CSV.

Usage:
    python -m src.seed_db
"""

from pathlib import Path
from src.database import load_csv_to_db, get_table_names, get_row_count, DB_DIR


DATA_DIR = Path(__file__).parent.parent / "data"
CSV_FILE = DATA_DIR / "mcdonalds.csv"
DB_FILE = DB_DIR / "demo.db"


def seed():
    """Load the McDonald's survey CSV into a SQLite database."""
    if not CSV_FILE.exists():
        print(f"CSV not found at {CSV_FILE}")
        return

    rows = load_csv_to_db(str(CSV_FILE), str(DB_FILE), "survey")
    print(f"Loaded {rows} rows into '{DB_FILE}'")

    tables = get_table_names(str(DB_FILE))
    for t in tables:
        count = get_row_count(str(DB_FILE), t)
        print(f"  Table '{t}': {count} rows")


if __name__ == "__main__":
    seed()
