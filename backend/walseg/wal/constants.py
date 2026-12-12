"""页布局常量。

walseg-10 切口（WS-SHD-10）在定长页页头中正式登记「分片键字节域」：

    偏移 0..3   magic      b"WSEG"
    偏移 4      page_type  页型（切口 10 的样本为 0xAA）
    偏移 5      flags      位标记
    偏移 6..9   epoch      u32 小端
    偏移 10..17 lsn        u64 小端
    偏移 18     shard_key  分片键字节码（u8，取值为目录 shard_id，
                           兼容 A/B 字母码 0x41/0x42；0 表示未打分片域）
    偏移 19..507 TLV 记录区
    偏移 508..511 CRC32   覆盖 0..507

因此 HEADER_SIZE 由 18 扩展为 19；所有新生成页均带分片键字节域，
历史 18 字节头布局的旧夹具已由 scripts/rebuild_fixtures.py 按新布局重建。
"""

PAGE_SIZE = 512
MAGIC = b'WSEG'
HEADER_SIZE = 19
SHARD_KEY_OFFSET = 18
SHARD_KEY_NONE = 0
FOOTER_CRC_SIZE = 4
FOOTER_CRC_OFFSET = PAGE_SIZE - FOOTER_CRC_SIZE
MAX_TLV_PAYLOAD = FOOTER_CRC_OFFSET - HEADER_SIZE - 3

RECORD_TYPE_NAMES = {
    0x10: "insert_row",
    0x11: "update_row",
    0x12: "delete_row",
    0x20: "checkpoint",
    0x30: "segment_switch",
    0x40: "truncate_hint",
}

PAGE_TYPE_DATA = 0x01
PAGE_TYPE_META = 0x02
PAGE_TYPE_CHECKPOINT = 0x03
PAGE_TYPE_QUARANTINE = 0x7F
PAGE_TYPE_SHARD_MISMATCH = 0xAA

FLAG_COMPRESSED = 0x01
FLAG_PARTIAL_FLUSH = 0x02
FLAG_DUAL_FOOTER = 0x04

# ---------------------------------------------------------------------------
# walseg-10 / WS-SHD-10：跨分片键错投治理口径
#
# 两条段卷账实方案只能择一，引擎选定甲路径后一走到底，不得与乙路径混用：
#   甲 A_STATELESS_REJECT：页头分片键字节与本卷目录错位的畸形页整页无状态
#       拒丢，本卷正式段卷零增、不留草稿、不保存原始页字节，仅增错位拒译
#       统计与审计台账（指纹/归属事实/耗时）。
#   乙 QUARANTINE_REROUTE（本实验室不启用）：原页入错卷隔离廊独立版本，
#       值班核明后派生新分片版本重校并改投目标卷、原页永久封存。
# ---------------------------------------------------------------------------

WALSEG10_CASE_NO = "walseg-10"
WS_SHD_10_SAMPLE_ID = "WS-SHD-10"

SHARD_ROUTE_A = "A_STATELESS_REJECT"
SHARD_ROUTE_A_NAME = "甲路径 · 分片错位整页无状态拒丢"
SHARD_ROUTE_B = "B_QUARANTINE_REROUTE"

SHARD_MISMATCH_CODE = "SHARD_MISMATCH"

# 机房预算（实验台稳态口径，scripts/run_ws_shd_10.py 与 pytest 对照实测）：
# - SHARD_GATE_BUDGET_MS：单页纯判定（512B 解析 + 分片键归属比对）预算；
# - SINGLE_REJECT_BUDGET_MS：单次错位拒入全链路（判定 + 作业行/台账/日志
#   记账 + SQLite 落盘）P95 预算，不得超出。
SHARD_GATE_BUDGET_MS = 2.0
SINGLE_REJECT_BUDGET_MS = 100.0

# 分片键字节码兼容码本：规范取值为卷目录 shard_id（1=A/VOL-SHARD-01，
# 2=B/VOL-SHARD-02）；同时容忍教案中 A/B 字母字节码。
SHARD_KEY_CODEBOOK = {
    0x41: 1,  # 'A'
    0x61: 1,  # 'a'
    0x42: 2,  # 'B'
    0x62: 2,  # 'b'
}
