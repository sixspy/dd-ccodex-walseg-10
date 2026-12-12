"""连接管理与迁移。"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from walseg.store.schema import SCHEMA_SQL


class SqliteStore:
    """SQLite 连接门面。

    每个仓储调用短开短闭连接（check_same_thread=False）；busy_timeout 让并发
    写在 WAL 下排队而不是立刻 database is locked。``ingest_lock`` 把同一进程内
    的整条投喂裁决串行化，保证争用双投时两笔裁决与记账的顺序确定。
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.ingest_lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, check_same_thread=False, timeout=8.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=8000")
        # WAL 下 NORMAL 同步在实验室单库场景兼顾崩溃安全与拒入稳态耗时。
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.commit()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def execute(self, sql: str, params: tuple = ()) -> None:
        with self.connection() as conn:
            conn.execute(sql, params)

    def executemany(self, sql: str, seq: list[tuple]) -> None:
        with self.connection() as conn:
            conn.executemany(sql, seq)

    def fetchone(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        with self.connection() as conn:
            cur = conn.execute(sql, params)
            return cur.fetchone()

    def fetchall(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self.connection() as conn:
            cur = conn.execute(sql, params)
            return list(cur.fetchall())
