# storage/database.py
#
# What this file does
# --------------------
# Tracks how many requests each client has made inside a time window.
# Uses SQLite — no external database needed, built into Python.
#
# The core idea (Sliding Window algorithm):
# -----------------------------------------
# Instead of "allow 10 requests per minute starting at :00",
# we ask: "how many requests has this client made in the last 60 seconds?"
# This is fairer — no burst spike at the start of every minute.
#
# Example:
#   Client A sends request at 10:00:30
#   We look back 60 seconds → count requests from 10:00:30 to 09:59:30
#   If count < limit → allow. Log this request. Return 200.
#   If count >= limit → block. Return 429 Too Many Requests.

import sqlite3
import os
from datetime import datetime, timezone

DB_PATH = os.path.join(os.path.dirname(__file__), "rate_limiter.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """
    Two tables:
    1. request_log   — every request, used to count inside the sliding window
    2. blocked_log   — every blocked request, used for dashboard analytics
    """
    conn = get_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS request_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id  TEXT    NOT NULL,
            endpoint   TEXT    NOT NULL,
            timestamp  TEXT    NOT NULL
        )
    """)

    # Index on (client_id, timestamp) — this is the exact query we run
    # on every incoming request. Without this index it scans the whole table.
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_client_time
        ON request_log (client_id, timestamp)
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS blocked_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id  TEXT NOT NULL,
            endpoint   TEXT NOT NULL,
            timestamp  TEXT NOT NULL,
            reason     TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


def count_requests_in_window(client_id: str, window_seconds: int) -> int:
    """
    Count how many requests this client made in the last `window_seconds`.
    This is the heart of the sliding window algorithm.
    """
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT COUNT(*) as cnt
        FROM request_log
        WHERE client_id = ?
          AND timestamp >= datetime('now', ? || ' seconds')
    """, (client_id, f"-{window_seconds}"))

    count = cursor.fetchone()["cnt"]
    conn.close()
    return count


def log_request(client_id: str, endpoint: str):
    """Record an allowed request."""
    conn = get_connection()
    conn.execute(
        "INSERT INTO request_log (client_id, endpoint, timestamp) VALUES (?, ?, ?)",
        (client_id, endpoint, datetime.now(timezone.utc).isoformat())
    )
    conn.commit()
    conn.close()


def log_blocked(client_id: str, endpoint: str, reason: str):
    """Record a blocked request."""
    conn = get_connection()
    conn.execute(
        "INSERT INTO blocked_log (client_id, endpoint, timestamp, reason) VALUES (?, ?, ?, ?)",
        (client_id, endpoint, datetime.now(timezone.utc).isoformat(), reason)
    )
    conn.commit()
    conn.close()


def cleanup_old_requests(window_seconds: int = 300):
    """
    Delete requests older than the window.
    Called periodically so the table doesn't grow forever.
    In production this would be a scheduled job.
    """
    conn = get_connection()
    conn.execute("""
        DELETE FROM request_log
        WHERE timestamp < datetime('now', ? || ' seconds')
    """, (f"-{window_seconds}",))
    conn.commit()
    conn.close()


def get_stats() -> dict:
    """Aggregate stats for the dashboard."""
    conn = get_connection()

    total_allowed = conn.execute(
        "SELECT COUNT(*) as c FROM request_log"
    ).fetchone()["c"]

    total_blocked = conn.execute(
        "SELECT COUNT(*) as c FROM blocked_log"
    ).fetchone()["c"]

    # Top clients by request volume
    top_clients = conn.execute("""
        SELECT client_id, COUNT(*) as count
        FROM request_log
        GROUP BY client_id
        ORDER BY count DESC
        LIMIT 10
    """).fetchall()

    # Blocked requests per client
    blocked_clients = conn.execute("""
        SELECT client_id, COUNT(*) as count
        FROM blocked_log
        GROUP BY client_id
        ORDER BY count DESC
        LIMIT 10
    """).fetchall()

    # Request volume by minute (last 30 minutes)
    volume_over_time = conn.execute("""
        SELECT strftime('%H:%M', timestamp) as minute, COUNT(*) as count
        FROM request_log
        WHERE timestamp >= datetime('now', '-30 minutes')
        GROUP BY minute
        ORDER BY minute ASC
    """).fetchall()

    conn.close()

    return {
        "total_allowed": total_allowed,
        "total_blocked": total_blocked,
        "top_clients": [dict(r) for r in top_clients],
        "blocked_clients": [dict(r) for r in blocked_clients],
        "volume_over_time": [dict(r) for r in volume_over_time],
    }


def clear_all():
    conn = get_connection()
    conn.execute("DELETE FROM request_log")
    conn.execute("DELETE FROM blocked_log")
    conn.commit()
    conn.close()
