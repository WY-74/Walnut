import uuid
import sqlite3
from pathlib import Path
from threading import Lock
from datetime import datetime, timezone
from utils.logging_setup import configure_logging

logger = configure_logging("SQLiteStore")


class SQLiteStore:
    def __init__(self, db_path: str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._init_schema()
        logger.info(f"[Walnut] SQLiteStore initialized with DB path: {self.db_path}")

    def _now_iso(self) -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path.as_posix())
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    query TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    finished_at TEXT,
                    successful INTEGER CHECK (successful IN (0, 1)),
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                );

                CREATE TABLE IF NOT EXISTS progress (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    node TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    finished_at TEXT,
                    final_context TEXT,
                    successful INTEGER CHECK (successful IN (0, 1)),
                    FOREIGN KEY(task_id) REFERENCES tasks(task_id)
                );

                CREATE TABLE IF NOT EXISTS pe_ttm (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stock_code TEXT NOT NULL,
                pe_ttm_x100 INTEGER NOT NULL,
                date TEXT NOT NULL,
                CHECK (length("date") = 10 AND date("date") IS NOT NULL),
                UNIQUE (date)
                );
                """)

    def start_session(self) -> str:
        session_id = uuid.uuid4().hex
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions(session_id) VALUES (?)",
                [session_id],
            )
        return session_id

    def start_task(self, session_id, query: str) -> str:
        task_id = uuid.uuid4().hex
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO tasks(task_id, session_id, query, created_at) VALUES (?, ?, ?, ?)",
                [task_id, session_id, query, now],
            )

        return task_id

    def start_node(self, task_id: str, node: str) -> int:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO progress(task_id, node, created_at)
                VALUES (?, ?, ?)
                """,
                [task_id, node, now],
            )
            return int(cur.lastrowid)

    def finish_task(self, task_id: str, status_code: int | None = None) -> None:
        now = self._now_iso()

        if status_code is None:
            with self._lock, self._connect() as conn:
                cur = conn.execute(
                    """
                        SELECT
                            CASE
                                WHEN COUNT(*) = 0 THEN 0
                                WHEN SUM(CASE WHEN successful = 1 THEN 1 ELSE 0 END) = COUNT(*) THEN 1
                                ELSE 0
                            END AS all_successful
                        FROM progress
                        WHERE task_id = ?
                        """,
                    [task_id],
                ).fetchone()
            status_code = 1 if cur["all_successful"] == 1 else 0

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE tasks SET finished_at = ?, successful = ? WHERE task_id = ?
                """,
                [now, status_code, task_id],
            )

    def finish_node(self, task_id: str, node: str, final_context: str | dict, status_code: int) -> None:
        now = self._now_iso()
        final_context = final_context if isinstance(final_context, str) else str(final_context)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE progress
                SET finished_at = ?, final_context = ?, successful = ?
                WHERE id = (SELECT id FROM progress WHERE task_id = ? AND node =? ORDER BY id DESC LIMIT 1)
                """,
                [now, final_context, status_code, task_id, node],
            )

    def search_pe_ttm(self, stock_code: str, date: str) -> list[dict]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                SELECT
                    stock_code,
                    ROUND(CAST(pe_ttm_x100 AS REAL) / 100.0, 2) AS pe_ttm_percent,
                    date
                FROM pe_ttm
                WHERE stock_code = ? AND date = ?
                """,
                [stock_code, date],
            )
            return [dict(row) for row in cur.fetchall()]

    def search_pe_ttms(self, stock_code: str, date: str, limit: int) -> list[dict]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                SELECT
                    stock_code,
                    ROUND(CAST(pe_ttm_x100 AS REAL) / 100.0, 2) AS pe_ttm_percent,
                    date
                FROM pe_ttm
                WHERE stock_code = ? AND date <= ?
                ORDER BY date DESC
                LIMIT ?
                """,
                [stock_code, date, limit],
            )
            return [dict(row) for row in cur.fetchall()]

    def add_pe_ttm(self, stock_code: str, pe_ttm: float, date: str) -> None:
        pe_ttm_x100 = int(round(pe_ttm * 10000, 0))  # 保证数据不会丢失精度, 因此先进位后四舍五入
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pe_ttm(stock_code, pe_ttm_x100, date)
                VALUES (?, ?, ?)
                """,
                [stock_code, pe_ttm_x100, date],
            )
