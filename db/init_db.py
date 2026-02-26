"""
Initialize DuckDB database with schema.
Run once: python -m db.init_db
"""

import duckdb
from pathlib import Path
from config.settings import DB_PATH

def init_db():
    schema_path = Path(__file__).parent / "schema.sql"
    schema_sql = schema_path.read_text()

    con = duckdb.connect(str(DB_PATH))

    # Execute each statement separately
    for statement in schema_sql.split(";"):
        statement = statement.strip()
        if statement:
            con.execute(statement)

    # Verify tables
    tables = con.execute("SHOW TABLES").fetchall()
    print(f"✅ Database initialized at: {DB_PATH}")
    print(f"   Tables created: {[t[0] for t in tables]}")

    con.close()


if __name__ == "__main__":
    init_db()
