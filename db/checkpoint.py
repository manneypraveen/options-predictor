"""
Checkpoint helpers for incremental data loading.

Tracks the last successfully loaded date per data source,
so we only fetch new data on subsequent runs.
"""

from datetime import date
import duckdb
from config.settings import DB_PATH


def get_checkpoint(source: str) -> date | None:
    """Get the last loaded date for a data source. Returns None if no data yet."""
    con = duckdb.connect(str(DB_PATH))
    try:
        row = con.execute(
            "SELECT last_date FROM data_checkpoint WHERE source = ?", [source]
        ).fetchone()
        return row[0] if row else None
    except duckdb.CatalogException:
        return None
    finally:
        con.close()


def set_checkpoint(source: str, last_date: date, rows_loaded: int = 0):
    """Update the checkpoint for a data source."""
    con = duckdb.connect(str(DB_PATH))
    con.execute("""
        INSERT INTO data_checkpoint (source, last_date, rows_loaded, updated_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT (source) DO UPDATE SET
            last_date = EXCLUDED.last_date,
            rows_loaded = EXCLUDED.rows_loaded,
            updated_at = CURRENT_TIMESTAMP
    """, [source, last_date, rows_loaded])
    con.close()


def print_checkpoints():
    """Print all checkpoint statuses."""
    con = duckdb.connect(str(DB_PATH))
    try:
        rows = con.execute(
            "SELECT source, last_date, rows_loaded, updated_at "
            "FROM data_checkpoint ORDER BY source"
        ).fetchall()
    except duckdb.CatalogException:
        print("  No checkpoints yet (run init_db first)")
        return

    if not rows:
        print("  No data downloaded yet.")
        return

    for source, last_date, rows_loaded, updated_at in rows:
        print(f"  {source:20s} | up to {last_date} | {rows_loaded:>10,} rows | {updated_at}")
    con.close()
