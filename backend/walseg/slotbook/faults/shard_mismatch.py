"""切口 10 · 页型 0xaa · 分片键与目录不一致（walseg-10 / WS-SHD-10）。

本切口已接线：
- 页头分片键字节域定义见 walseg.wal.constants.SHARD_KEY_OFFSET（偏移 18）；
- 裁决与记账见 walseg.ingest.shard_guard.ShardGuard；
- 路线锁定为甲路径 A_STATELESS_REJECT（整页无状态拒丢，仅增拒译统计台账），
  不启用乙路径隔离廊改派，引擎选路后一走到底。
"""

CUT_ID = 10
PAGE_TYPE = 0xaa
SLUG = 'shard_mismatch'
TITLE = '分片键与目录不一致'
SYMPTOM = '分片号与目录行错位仍入卷'
H3_AXIS = "拒页 vs 隔离页卷"
ROUTE = "A_STATELESS_REJECT"
SAMPLE_ID = "WS-SHD-10"
CASE_NO = "walseg-10"


def wired() -> bool:
    return True
