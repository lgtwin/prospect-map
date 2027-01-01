"""Create (or update) the SQLite database from schema.sql, migrations/ and views.sql.

Usage:  python db/init_db.py [path/to/prospects.db]
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DB = HERE.parent / "data" / "prospects.db"


def init_db(db_path: Path | str = DEFAULT_DB) -> sqlite3.Connection:
    """Apply the schema and views, then return an open connection."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((HERE / "schema.sql").read_text(encoding="utf-8"))
    for path in sorted((HERE / "migrations").glob("*.sql")):
        conn.executescript(path.read_text(encoding="utf-8"))
    conn.executescript((HERE / "views.sql").read_text(encoding="utf-8"))
    conn.commit()
    return conn


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    target.parent.mkdir(parents=True, exist_ok=True)
    init_db(target).close()
    print(f"database ready: {target}")
