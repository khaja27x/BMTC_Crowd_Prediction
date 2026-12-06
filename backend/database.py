"""Database connection and lifecycle utilities for BMTC GTFS database."""

import os
from pathlib import Path
import sqlite3
from contextlib import contextmanager
from typing import Generator

# Project root is the parent directory of this backend package
PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ENV_DB_PATH = os.getenv("BMTC_DB_PATH", "").strip()
DB_PATH = (
    Path(_ENV_DB_PATH).expanduser().resolve()
    if _ENV_DB_PATH
    else PROJECT_ROOT / "data" / "processed" / "bmtc_gtfs.db"
)


def get_db_path() -> Path:
    """Return the resolved path to the GTFS SQLite database."""
    return DB_PATH


def check_db_exists() -> bool:
    """Check if the database file exists."""
    return DB_PATH.is_file()


def get_db_file_size() -> int:
    """Return the database file size in bytes, or raise FileNotFoundError."""
    if not DB_PATH.is_file():
        raise FileNotFoundError("GTFS database file not found at expected path.")
    return DB_PATH.stat().st_size


@contextmanager
def get_db_connection() -> Generator[sqlite3.Connection, None, None]:
    """Provide a read-only SQLite connection within a context manager.

    Guarantees:
    - Path resolved relative to project root.
    - Opened with SQLite URI mode=ro (strictly read-only).
    - PRAGMA query_only = ON (runtime read-only enforcement).
    - sqlite3.Row row factory for column-name dictionary-like access.
    - Connection closed deterministically on exit.
    """
    if not DB_PATH.is_file():
        raise FileNotFoundError("GTFS database file not found at expected path.")

    # Convert filesystem path to standard file URI with mode=ro
    db_uri = f"{DB_PATH.as_uri()}?mode=ro"
    conn = sqlite3.connect(db_uri, uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        # Enforce query-only at SQLite engine level
        conn.execute("PRAGMA query_only = ON;")
        yield conn
    finally:
        conn.close()
