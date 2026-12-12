"""段卷统计面板数据。"""

from __future__ import annotations

from typing import Any

from walseg.store.repos import QuarantineRepo, SegmentRepo, ShardGateRepo, VolumeRepo
from walseg.store.sqlite_store import SqliteStore
from walseg.wal.constants import SHARD_ROUTE_A, WALSEG10_CASE_NO


def volume_dashboard(store: SqliteStore, vol_key: str) -> dict[str, Any] | None:
    vol_repo = VolumeRepo(store)
    vol = vol_repo.by_key(vol_key)
    if vol is None:
        return None
    volume_id = int(vol["id"])
    segments = SegmentRepo(store).list_for_volume(volume_id)
    quarantine = QuarantineRepo(store).list_for_volume(volume_id)
    formal_pages = sum(int(s.get("page_count") or 0) for s in segments if s.get("formal_status") == "formal")
    mixed_pages = sum(int(s.get("page_count") or 0) for s in segments if s.get("formal_status") == "mixed")
    used = int(vol["used_pages"])
    quota = int(vol["quota_pages"])
    headroom = max(0, quota - used)

    gate_repo = ShardGateRepo(store)
    gate_total = gate_repo.count(volume_id=volume_id)
    gate_last = gate_repo.last_for_volume(volume_id)
    # 卷目录状态面的分片守卫标记：只要该卷收到过错位页且按甲路径拒落，
    # 目录卡就必须显式挂 blocked 标记，绝不允许绿色「匹配齐套」。
    shard_guard = {
        "case_no": WALSEG10_CASE_NO,
        "route": SHARD_ROUTE_A,
        "mismatch_reject_total": gate_total,
        "marker": "MISMATCH_BLOCKED" if gate_last is not None else "CLEAR",
        "green_match": gate_last is None,
        "last_event_at": gate_last["created_at"] if gate_last else None,
        "last_header_shard": gate_last["header_shard_byte"] if gate_last else None,
        "last_directory_shard": gate_last["directory_shard_id"] if gate_last else None,
    }

    return {
        "vol_key": vol_key,
        "shard_id": int(vol["shard_id"]),
        "quota_pages": quota,
        "used_pages": used,
        "headroom_pages": headroom,
        "segment_count": len(segments),
        "formal_page_estimate": formal_pages,
        "mixed_page_estimate": mixed_pages,
        "quarantine_rows": len(quarantine),
        "status": vol["status"],
        "note": vol["note"],
        "shard_guard": shard_guard,
    }


def all_volume_cards(store: SqliteStore) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for vol in VolumeRepo(store).list_volumes():
        board = volume_dashboard(store, vol["vol_key"])
        if board is not None:
            cards.append(board)
    return cards


def quota_state(used: int, quota: int) -> str:
    if quota <= 0:
        return "unknown"
    ratio = used / quota
    if ratio >= 1.0:
        return "full"
    if ratio >= 0.85:
        return "warn"
    return "ok"


def narrate_quota(used: int, quota: int) -> str:
    state = quota_state(used, quota)
    if state == "full":
        return "段卷已达配额上限，新投喂将被拒绝"
    if state == "warn":
        return "段卷接近配额，请优先清理混收段"
    return "段卷配额充足"