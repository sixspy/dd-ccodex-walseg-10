"""仓储读写。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from walseg.store.sqlite_store import SqliteStore


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class OperatorRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def by_login(self, login: str):
        return self.store.fetchone("SELECT * FROM operators WHERE login = ?", (login,))

    def insert(self, login: str, display_name: str, password_hash: str, role: str = "loader") -> int:
        self.store.execute(
            "INSERT INTO operators(login, display_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (login, display_name, password_hash, role, utc_now()),
        )
        row = self.store.fetchone("SELECT id FROM operators WHERE login = ?", (login,))
        return int(row["id"]) if row else 0


class SessionRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def save(self, token: str, operator_id: int, expires_at: str) -> None:
        self.store.execute(
            "INSERT OR REPLACE INTO sessions(token, operator_id, expires_at) VALUES (?,?,?)",
            (token, operator_id, expires_at),
        )

    def get(self, token: str):
        return self.store.fetchone("SELECT * FROM sessions WHERE token = ?", (token,))

    def delete(self, token: str) -> None:
        self.store.execute("DELETE FROM sessions WHERE token = ?", (token,))


class VolumeRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def list_volumes(self) -> list[dict[str, Any]]:
        rows = self.store.fetchall("SELECT * FROM segment_volumes ORDER BY vol_key")
        return [dict(row) for row in rows]

    def by_key(self, vol_key: str):
        return self.store.fetchone("SELECT * FROM segment_volumes WHERE vol_key = ?", (vol_key,))

    def bump_used_pages(self, volume_id: int, delta: int) -> None:
        self.store.execute(
            "UPDATE segment_volumes SET used_pages = used_pages + ? WHERE id = ?",
            (delta, volume_id),
        )


class SegmentRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def list_for_volume(self, volume_id: int) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM segment_files WHERE volume_id = ? ORDER BY seg_no",
            (volume_id,),
        )
        return [dict(row) for row in rows]

    def upsert_segment(
        self,
        volume_id: int,
        seg_no: int,
        epoch: int,
        path_label: str,
        byte_size: int,
        page_count: int,
        formal_status: str,
    ) -> None:
        self.store.execute(
            """
            INSERT INTO segment_files(volume_id, seg_no, epoch, path_label, byte_size, page_count, formal_status)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(volume_id, seg_no) DO UPDATE SET
                epoch=excluded.epoch,
                path_label=excluded.path_label,
                byte_size=excluded.byte_size,
                page_count=excluded.page_count,
                formal_status=excluded.formal_status
            """,
            (volume_id, seg_no, epoch, path_label, byte_size, page_count, formal_status),
        )


class IngestRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def create_job(self, job_key: str, operator_id: int, volume_id: int, source_name: str) -> int:
        self.store.execute(
            """
            INSERT INTO ingest_jobs(job_key, operator_id, volume_id, source_name, state, created_at)
            VALUES (?,?,?,?,'running',?)
            """,
            (job_key, operator_id, volume_id, source_name, utc_now()),
        )
        row = self.store.fetchone("SELECT id FROM ingest_jobs WHERE job_key = ?", (job_key,))
        return int(row["id"]) if row else 0

    def finish_job(self, job_id: int, state: str, good: int, bad: int) -> None:
        self.store.execute(
            """
            UPDATE ingest_jobs
            SET state = ?, good_pages = ?, bad_pages = ?, finished_at = ?
            WHERE id = ?
            """,
            (state, good, bad, utc_now(), job_id),
        )

    def add_page_row(
        self,
        job_id: int,
        page_index: int,
        lsn: int | None,
        verdict: str,
        error_code: str | None,
        preview: list[dict],
    ) -> None:
        self.store.execute(
            """
            INSERT INTO ingest_page_rows(job_id, page_index, lsn, verdict, error_code, preview_json)
            VALUES (?,?,?,?,?,?)
            """,
            (job_id, page_index, lsn, verdict, error_code, json.dumps(preview, ensure_ascii=False)),
        )

    def job_detail(self, job_key: str) -> dict[str, Any] | None:
        job = self.store.fetchone("SELECT * FROM ingest_jobs WHERE job_key = ?", (job_key,))
        if job is None:
            return None
        pages = self.store.fetchall(
            "SELECT * FROM ingest_page_rows WHERE job_id = ? ORDER BY page_index",
            (job["id"],),
        )
        payload = dict(job)
        payload["pages"] = [dict(row) for row in pages]
        return payload


class JournalRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def append(self, volume_id: int, seg_no: int, lsn: int, action: str, detail: str = "") -> None:
        self.store.execute(
            """
            INSERT INTO journal_entries(volume_id, seg_no, lsn, action, detail, created_at)
            VALUES (?,?,?,?,?,?)
            """,
            (volume_id, seg_no, lsn, action, detail, utc_now()),
        )

    def list_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM journal_entries ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in rows]


class QuarantineRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def add(self, volume_id: int, page_index: int, error_code: str, raw_hex: str) -> None:
        self.store.execute(
            """
            INSERT INTO quarantine_rows(volume_id, page_index, error_code, raw_hex, created_at)
            VALUES (?,?,?,?,?)
            """,
            (volume_id, page_index, error_code, raw_hex, utc_now()),
        )

    def list_for_volume(self, volume_id: int) -> list[dict[str, Any]]:
        rows = self.store.fetchall(
            "SELECT * FROM quarantine_rows WHERE volume_id = ? ORDER BY id DESC",
            (volume_id,),
        )
        return [dict(row) for row in rows]


class ShardGateRepo:
    """walseg-10 分片错位拒译台账（甲路径唯一错位数据源，不存原始页字节）。"""

    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def add_event(self, event: dict[str, Any]) -> int:
        self.store.execute(
            """
            INSERT INTO shard_gate_events(
                event_key, case_no, sample_id, route, verdict, job_key, job_id,
                operator_id, volume_id, vol_key, page_index, header_shard_byte,
                header_shard_label, resolved_shard_id, directory_shard_id,
                claimed_vol_key, page_fingerprint, gate_latency_ms, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                event["event_key"],
                event.get("case_no", ""),
                event.get("sample_id", ""),
                event["route"],
                event["verdict"],
                event.get("job_key", ""),
                event.get("job_id"),
                event.get("operator_id"),
                event["volume_id"],
                event["vol_key"],
                event.get("page_index", 0),
                event["header_shard_byte"],
                event.get("header_shard_label", ""),
                event.get("resolved_shard_id"),
                event["directory_shard_id"],
                event.get("claimed_vol_key", ""),
                event["page_fingerprint"],
                float(event.get("gate_latency_ms", 0.0)),
                utc_now(),
            ),
        )
        row = self.store.fetchone(
            "SELECT id FROM shard_gate_events WHERE event_key = ?", (event["event_key"],)
        )
        return int(row["id"]) if row else 0

    def list_events(self, limit: int = 100, case_no: str | None = None) -> list[dict[str, Any]]:
        if case_no:
            rows = self.store.fetchall(
                "SELECT * FROM shard_gate_events WHERE case_no = ? ORDER BY id DESC LIMIT ?",
                (case_no, limit),
            )
        else:
            rows = self.store.fetchall(
                "SELECT * FROM shard_gate_events ORDER BY id DESC LIMIT ?",
                (limit,),
            )
        return [dict(row) for row in rows]

    def count(self, case_no: str | None = None, volume_id: int | None = None) -> int:
        sql = "SELECT COUNT(*) AS c FROM shard_gate_events WHERE 1=1"
        params: list[Any] = []
        if case_no is not None:
            sql += " AND case_no = ?"
            params.append(case_no)
        if volume_id is not None:
            sql += " AND volume_id = ?"
            params.append(volume_id)
        row = self.store.fetchone(sql, tuple(params))
        return int(row["c"]) if row else 0

    def last_event(self, case_no: str | None = None) -> dict[str, Any] | None:
        if case_no:
            row = self.store.fetchone(
                "SELECT * FROM shard_gate_events WHERE case_no = ? ORDER BY id DESC LIMIT 1",
                (case_no,),
            )
        else:
            row = self.store.fetchone(
                "SELECT * FROM shard_gate_events ORDER BY id DESC LIMIT 1"
            )
        return dict(row) if row else None

    def last_for_volume(self, volume_id: int) -> dict[str, Any] | None:
        row = self.store.fetchone(
            "SELECT * FROM shard_gate_events WHERE volume_id = ? ORDER BY id DESC LIMIT 1",
            (volume_id,),
        )
        return dict(row) if row else None

    def latency_stats(self, case_no: str | None = None) -> dict[str, float | int]:
        rows = self.list_events(limit=100000, case_no=case_no)
        values = sorted(float(r["gate_latency_ms"] or 0.0) for r in rows)
        if not values:
            return {"count": 0, "min_ms": 0.0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0, "avg_ms": 0.0}

        def pct(p: float) -> float:
            idx = min(len(values) - 1, int(round((p / 100.0) * (len(values) - 1))))
            return values[idx]

        return {
            "count": len(values),
            "min_ms": round(values[0], 4),
            "p50_ms": round(pct(50), 4),
            "p95_ms": round(pct(95), 4),
            "max_ms": round(values[-1], 4),
            "avg_ms": round(sum(values) / len(values), 4),
        }

    def page_reject_rows_for_jobs(self, job_ids: list[int]) -> int:
        if not job_ids:
            return 0
        placeholders = ",".join("?" for _ in job_ids)
        row = self.store.fetchone(
            f"SELECT COUNT(*) AS c FROM ingest_page_rows "
            f"WHERE error_code = 'SHARD_MISMATCH' AND job_id IN ({placeholders})",
            tuple(job_ids),
        )
        return int(row["c"]) if row else 0
