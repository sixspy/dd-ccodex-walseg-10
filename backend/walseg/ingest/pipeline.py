"""投喂作业：扫页、分片键闸、记账、隔离。

walseg-10 主链路「分片键错位禁落入本卷正式」在本流水线内落地，且只走甲路径：

- 结构合法且页头分片键与目标卷目录一致 → accept，计入好页并参与正式段记账；
- 结构合法但分片键错位（SHARD_MISMATCH）→ 整页无状态拒丢：
  不写 segment_files、不 bump used_pages、不写 quarantine_rows 原始字节，
  只写 ingest_page_rows(reject) + shard_gate_events 台账 + 一条日志；
- 结构本身畸形（魔数/CRC/TLV/未登记类型）→ 维持既有通道：
  reject + 原始页字节入本卷 quarantine_rows（与分片错位通道严格分开）。

整条 run 在 store.ingest_lock 内串行完成多步记账，争用双投也不会出现
「两笔都进正式」的交错窗口。
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass

from walseg.ingest.shard_guard import ShardGuard
from walseg.store.repos import IngestRepo, JournalRepo, QuarantineRepo, SegmentRepo, VolumeRepo
from walseg.store.sqlite_store import SqliteStore
from walseg.wal.constants import (
    SHARD_MISMATCH_CODE,
    SHARD_ROUTE_A,
    SINGLE_REJECT_BUDGET_MS,
    WALSEG10_CASE_NO,
    WS_SHD_10_SAMPLE_ID,
)
from walseg.wal.page_codec import summarize_records
from walseg.wal.segment_scan import scan_segment_bytes


@dataclass(slots=True)
class IngestOutcome:
    job_key: str
    good_pages: int
    bad_pages: int
    state: str
    shard_mismatch_pages: int = 0
    codec_reject_pages: int = 0
    route: str = SHARD_ROUTE_A
    budget_ms: float = SINGLE_REJECT_BUDGET_MS
    max_gate_latency_ms: float = 0.0
    segment_written: bool = False


class IngestPipeline:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store
        self.jobs = IngestRepo(store)
        self.volumes = VolumeRepo(store)
        self.segments = SegmentRepo(store)
        self.journal = JournalRepo(store)
        self.quarantine = QuarantineRepo(store)
        self.shard_guard = ShardGuard(store)

    def run(
        self,
        operator_id: int,
        vol_key: str,
        source_name: str,
        raw: bytes,
        strict_crc: bool = True,
        case_no: str = "",
        sample_id: str = "",
    ) -> IngestOutcome:
        # 同进程内所有投喂裁决串行化；HTTP 层单 worker 的 async 阻塞调用
        # 与多线程压测都走同一把锁，杜绝 check-then-act 交错。
        with self.store.ingest_lock:
            return self._run_locked(
                operator_id,
                vol_key,
                source_name,
                raw,
                strict_crc,
                case_no or WALSEG10_CASE_NO,
                sample_id or WS_SHD_10_SAMPLE_ID,
            )

    def _run_locked(
        self,
        operator_id: int,
        vol_key: str,
        source_name: str,
        raw: bytes,
        strict_crc: bool,
        case_no: str,
        sample_id: str,
    ) -> IngestOutcome:
        volume = self.volumes.by_key(vol_key)
        if volume is None:
            raise ValueError("段卷不存在")
        volume_id = int(volume["id"])
        directory_shard_id = int(volume["shard_id"])
        job_key = f"ing-{secrets.token_hex(6)}"
        job_id = self.jobs.create_job(job_key, operator_id, volume_id, source_name)
        rows = scan_segment_bytes(raw, strict_crc=strict_crc)

        good = 0
        codec_reject = 0
        shard_mismatch = 0
        max_epoch = 0
        max_lsn = 0
        seen_epoch = 0
        seen_lsn = 0
        max_gate_ms = 0.0
        first_mismatch_facts: dict[str, object] | None = None

        for row in rows:
            if row.ok and row.page is not None:
                header = row.page.header
                seen_epoch = max(seen_epoch, header.epoch)
                seen_lsn = max(seen_lsn, header.lsn)
                attribution, gate_ms = self.shard_guard.adjudicate(row.page, directory_shard_id)
                max_gate_ms = max(max_gate_ms, gate_ms)

                if attribution.code == SHARD_MISMATCH_CODE:
                    # —— 甲路径核心分支：错位整页无状态拒丢 ——
                    shard_mismatch += 1
                    self.jobs.add_page_row(
                        job_id,
                        row.index,
                        header.lsn,
                        "reject",
                        SHARD_MISMATCH_CODE,
                        [
                            {
                                "kind": "shard_key_domain",
                                "offset": 18,
                                "header_shard_byte": attribution.header_shard_byte,
                                "header_shard_label": attribution.header_shard_label,
                                "resolved_shard_id": attribution.resolved_shard_id,
                                "directory_shard_id": attribution.directory_shard_id,
                                "match": False,
                                "gate_latency_ms": round(gate_ms, 4),
                            }
                        ],
                    )
                    event = self.shard_guard.record_rejection(
                        job_key=job_key,
                        job_id=job_id,
                        operator_id=operator_id,
                        volume=volume,
                        page_index=row.index,
                        page=row.page,
                        attribution=attribution,
                        gate_latency_ms=gate_ms,
                        case_no=case_no,
                        sample_id=sample_id,
                    )
                    if first_mismatch_facts is None:
                        first_mismatch_facts = {
                            "event_id": event.get("id"),
                            "page_index": row.index,
                            "header_shard_byte": attribution.header_shard_byte,
                            "resolved_shard_id": attribution.resolved_shard_id,
                            "claimed_vol_key": event["claimed_vol_key"],
                            "directory_shard_id": directory_shard_id,
                            "fingerprint": event["page_fingerprint"][:16],
                            "gate_latency_ms": round(gate_ms, 4),
                        }
                    continue

                # 分片归属对位（或未打分片域）：正常接纳
                good += 1
                max_epoch = max(max_epoch, header.epoch)
                max_lsn = max(max_lsn, header.lsn)
                preview = summarize_records(row.page.records)
                self.jobs.add_page_row(job_id, row.index, header.lsn, "accept", None, preview)
            else:
                # —— 结构畸形既有通道：拒收 + 隔离廊留存原始字节 ——
                codec_reject += 1
                code = row.code or "UNKNOWN"
                self.jobs.add_page_row(job_id, row.index, None, "reject", code, [])
                chunk = raw[row.offset : row.offset + 512] if row.offset + 512 <= len(raw) else b""
                self.quarantine.add(volume_id, row.index, code, chunk.hex())

        bad = codec_reject + shard_mismatch
        if shard_mismatch > 0 and good == 0 and codec_reject == 0:
            state = "shard_mismatch_rejected"
        elif shard_mismatch > 0:
            state = "done_with_shard_rejects"
        elif bad == 0:
            state = "done"
        else:
            state = "done_with_rejects"
        self.jobs.finish_job(job_id, state, good, bad)

        # 段卷账实：只有真正被本卷接纳的好页才允许增 used / 写正式段元数据。
        # 纯错位作业 good==0：本段完全不触碰 segment_files 与 used_pages，
        # 因而本卷正式段卷零增、无草稿。
        segment_written = False
        if good > 0:
            self.volumes.bump_used_pages(volume_id, good)
            self.segments.upsert_segment(
                volume_id,
                seg_no=max_epoch or 1,
                epoch=max_epoch or 1,
                path_label=source_name,
                byte_size=len(raw),
                page_count=good,
                formal_status="formal" if bad == 0 else "mixed",
            )
            segment_written = True

        self.journal.append(
            volume_id,
            max_epoch or 1,
            max_lsn,
            "ingest",
            f"{source_name}:accept={good}/reject={bad}(shard={shard_mismatch},codec={codec_reject})",
        )
        if shard_mismatch > 0:
            facts = first_mismatch_facts or {}
            self.journal.append(
                volume_id,
                seen_epoch or 1,
                seen_lsn,
                f"{SHARD_MISMATCH_CODE.lower()}_reject",
                (
                    f"case={case_no or WALSEG10_CASE_NO} sample={sample_id or WS_SHD_10_SAMPLE_ID} "
                    f"route={SHARD_ROUTE_A} pages={shard_mismatch} "
                    f"header_shard=0x{int(facts.get('header_shard_byte', 0)):02X} "
                    f"resolved={facts.get('resolved_shard_id')} dir_shard={directory_shard_id} "
                    f"claimed={facts.get('claimed_vol_key', '')} fp={facts.get('fingerprint', '')} "
                    f"max_gate_ms={round(max_gate_ms, 4)}"
                ),
            )

        return IngestOutcome(
            job_key=job_key,
            good_pages=good,
            bad_pages=bad,
            state=state,
            shard_mismatch_pages=shard_mismatch,
            codec_reject_pages=codec_reject,
            route=SHARD_ROUTE_A,
            budget_ms=SINGLE_REJECT_BUDGET_MS,
            max_gate_latency_ms=round(max_gate_ms, 6),
            segment_written=segment_written,
        )
