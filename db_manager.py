"""SQLite database helpers and safe schema migrations for FacilityQueue."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "facilityqueue.db"

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS facilities (
    facility_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    max_duration_mins INTEGER NOT NULL CHECK(max_duration_mins > 0),
    max_capacity INTEGER NOT NULL DEFAULT 1 CHECK(max_capacity > 0),
    is_active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS bookings (
    booking_id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    room_number TEXT NOT NULL,
    group_size INTEGER NOT NULL DEFAULT 1 CHECK(group_size > 0),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'SCHEDULED',
    created_at TEXT NOT NULL,
    FOREIGN KEY(facility_id) REFERENCES facilities(facility_id)
);
CREATE TABLE IF NOT EXISTS queue_entries (
    queue_id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    room_number TEXT NOT NULL,
    group_size INTEGER NOT NULL DEFAULT 1 CHECK(group_size > 0),
    duration_mins INTEGER NOT NULL CHECK(duration_mins > 0),
    scheduled_start TEXT,
    scheduled_end TEXT,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'WAITING',
    FOREIGN KEY(facility_id) REFERENCES facilities(facility_id)
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    room_number TEXT NOT NULL,
    group_size INTEGER NOT NULL DEFAULT 1 CHECK(group_size > 0),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    source TEXT NOT NULL,
    booking_id INTEGER,
    status TEXT NOT NULL DEFAULT 'ACTIVE',
    FOREIGN KEY(facility_id) REFERENCES facilities(facility_id),
    FOREIGN KEY(booking_id) REFERENCES bookings(booking_id)
);
CREATE INDEX IF NOT EXISTS idx_bookings_facility_time ON bookings(facility_id, start_time, end_time);
CREATE INDEX IF NOT EXISTS idx_queue_fifo ON queue_entries(facility_id, status, created_at, queue_id);
CREATE INDEX IF NOT EXISTS idx_sessions_active ON sessions(facility_id, status, end_time);
"""


def _existing_columns(conn, table_name):
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _migrate_db(conn):
    """Safely add new columns to an existing SQLite database without deleting data."""
    migrations = [
        ("facilities", "max_capacity", "ALTER TABLE facilities ADD COLUMN max_capacity INTEGER NOT NULL DEFAULT 1 CHECK(max_capacity > 0)"),
        ("bookings", "group_size", "ALTER TABLE bookings ADD COLUMN group_size INTEGER NOT NULL DEFAULT 1 CHECK(group_size > 0)"),
        ("queue_entries", "group_size", "ALTER TABLE queue_entries ADD COLUMN group_size INTEGER NOT NULL DEFAULT 1 CHECK(group_size > 0)"),
        ("queue_entries", "scheduled_start", "ALTER TABLE queue_entries ADD COLUMN scheduled_start TEXT"),
        ("queue_entries", "scheduled_end", "ALTER TABLE queue_entries ADD COLUMN scheduled_end TEXT"),
        ("sessions", "group_size", "ALTER TABLE sessions ADD COLUMN group_size INTEGER NOT NULL DEFAULT 1 CHECK(group_size > 0)"),
    ]
    for table, column, ddl in migrations:
        if column not in _existing_columns(conn, table):
            conn.execute(ddl)


@contextmanager
def get_connection(db_path=None):
    """Open a SQLite connection and always close it after use."""
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path=None):
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA)
        _migrate_db(conn)
