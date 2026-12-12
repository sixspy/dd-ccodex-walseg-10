# WAL 段实验室 · walseg

## 所属领域

- **领域**：系统与存储
- **子方向**：畸形字节流对抗编解码
- **场景**：数据库 WAL 段文件（512 字节定长页、TLV 变长记录、页脚 CRC32）

## 案件 walseg-10 · WS-SHD-10（跨分片键错投脏页）

批量迁移期间，一页 512 字节定长页的**页头分片键字节域**携带 B 分片键码
（`0x02` → `VOL-SHARD-02` / `shard_id=2`），却被误投进 A 卷解码入口
（`VOL-SHARD-01` / 目录 `shard_id=1`）。该页魔数、TLV、页脚 CRC 均合法，
旧引擎因此把它当合格页挤进 A 卷正式段列表，卷目录树还挂着绿色匹配标。

### 主链路（本仓库已实现并实测）

**「分片键错位禁落入本卷正式」**，并在两条段卷账实方案中**只择甲路径、路线锁定一走到底**：

- **甲路径 `A_STATELESS_REJECT`（本实验台选用）**：页头分片键字节与本卷目录错位的
  畸形页**整页无状态拒丢**——本卷正式段卷零增、不写段元数据、不增 `used_pages`、
  不留草稿、不保存原始页字节；仅增**错位拒译统计**与 `shard_gate_events` 审计台账
  （归属事实 + SHA-256 指纹 + 判定耗时），并写 `shard_mismatch_reject` 日志。
- 乙路径 `B_QUARANTINE_REROUTE`（错卷隔离廊独立版本 → 值班核明 → 派生分片新版本
  重校改投 → 原页永久封存）**本仓库不启用、不实现混用通道**；`/api/shard-gate/policy`
  与故障登记表均显式声明该选择。

> 选型理由：任务卡要求两方案择一且不得变卦；甲路径的拒入是纯函数式判定 + 单台账记账，
> 天然满足「稳定可复现」与单次拒入机房预算（P95 ≤ 100ms，实测见下），
> 且从数据模型上杜绝错页字节在本卷任何分册落盘。

### 页头分片键字节域约定（walseg-10 接线）

| 偏移 | 长度 | 字段 |
| --- | --- | --- |
| 0..3 | 4 | magic `WSEG` |
| 4 | 1 | page_type（WS-SHD-10 样本为 `0xAA`，切口 10） |
| 5 | 1 | flags |
| 6..9 | 4 | epoch（u32 LE） |
| 10..17 | 8 | lsn（u64 LE） |
| **18** | **1** | **shard_key 分片键字节码**（规范值=目录 `shard_id`：`1`=A、`2`=B；兼容字母码 `0x41/0x42`；`0x00`=未打分片域，不判错位） |
| 19..507 | — | TLV 记录区（`HEADER_SIZE=19`） |
| 508..511 | 4 | CRC32（覆盖 0..507） |

标准样本唯一构造源：`backend/walseg/wal/shard_sample.py`；夹具
`fixtures/pages/page_ws_shd_10.bin` 由 `scripts/rebuild_fixtures.py` 生成；
API `GET /api/lab/samples/WS-SHD-10/bytes` 下发同一字节。

### 三块面板同源一致（结单口径）

实验台「段卷」页的 `WalsegShardGuard` 组件渲染三块面板，数据全部来自
`GET /api/lab/ws-shd-10/panels` 的同一后端快照（以 `shard_gate_events` 台账为
唯一数据源，叠加段卷仓储与目录基线）：

1. **分片归属面**：页头键 `0x02 → 分片 2（VOL-SHARD-02/B）` vs 目标目录 `shard=1（A）` → 错位；
2. **卷目录状态面**：`marker=MISMATCH_BLOCKED`、`green_match=false`，绝不挂「匹配齐套」绿标
   （段卷看板卡 `shard_guard` 徽标同源）；
3. **本卷段卷**：基线 1 个正式段 / `used_pages=2` → 复现后仍为 1 / 2，
   `delta_segments=0`、`delta_used_pages=0`、命中 WS-SHD-10 的正式段行=0。

快照含 11 项一致性检查（样本可解码、归属错位、台账留痕、路线锁定、
台账↔作业页行对齐、无正式落段、段数/used 零增、甲路径无原页留存、
目录无假绿、三面同源）。任一 fail 即 `ticket_closable=false`、`false_green=true`。

### 五类失败现象的回归覆盖

- 失败现象甲（错位页写进本卷正式段卷）：`tests/test_ws_shd_10.py` 断言段列表/used 对基线零增；
- 失败现象乙（目录树标匹配齐套）：断言 `green_match=false`、`MISMATCH_BLOCKED`；
- 争用失败（两路并发同一错位页都落正式）：服务层真实双线程 + 8 路突发测试，
  以及实验脚本对真实 uvicorn 的双路/八路 HTTP 并发；`SqliteStore.ingest_lock`
  串行化整笔裁决记账，SQLite `busy_timeout` + WAL 兜底；
- 假绿三分属（归属面/目录状态/本卷段卷）：由同源快照检查与 jsdom  DOM 冒烟共同守住。

## 交付五页（浏览器 SPA，Vue 3 全局构建，无需打包）

| 页 | 入口 | 内容 |
| --- | --- | --- |
| **值班登录** | `/`（未登录态） | `walseg01/walseg01`（段装载员甲）、`walseg02/walseg02`（回放值班乙）快捷填充、HttpOnly Cookie 会话、退出 |
| **段卷** | `#/segments` | 三面同源验收面板 + 卷目录配额/分片守卫看板 + 段文件列表 + 本卷隔离廊 |
| **投喂** | `#/ingest` | 手工投喂；**「一键复现 WS-SHD-10 到 A 卷」**与**「双路并发争用复现」**；作业逐页裁决（含分片域事实） |
| **解码** | `#/decode` | 选目标卷后扫页，显示页头分片键字节域与归属比对（SHARD_MISMATCH）；15 切口故障表（切口 10 已接线） |
| **日志** | `#/journal` | 回放日志册（含 `shard_mismatch_reject` 行）+ 错位拒译台账（事件/键码/归属卷/指纹/耗时） |

## 一键起栈（Docker）

```bash
docker compose up -d --build
```

浏览器访问 <http://127.0.0.1:15420/>（宿主 15420 → 容器 15411）。
账号 `walseg01` / `walseg01`。

环境变量：`WALSEG_DB` 默认 `data/walseg.sqlite`（容器内 `/data/walseg.sqlite`，
由命名卷 `walseg_data` 持久化）；`WALSEG_FIXTURES` 默认 `fixtures`。
镜像直接使用仓库内提交的 `static/assets/vendor/vue.global.prod.js`，构建不依赖外网。

## 本地开发自检（bash）

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/rebuild_fixtures.py   # 按现行 19 字节头重建全部页夹具
.venv/bin/python -m pytest -q                    # 18 项测试（含 walseg-10 全套验收）
.venv/bin/python scripts/count_loc.py           # 业务源码行数门槛（>=3000）

# 起实验台（自动使用 .venv，默认端口 15420、库 data/walseg.sqlite）
./scripts/serve.sh
# 等价于：PYTHONPATH=backend python -m uvicorn walseg.app:app --host 0.0.0.0 --port 15420
```

系统 Python 3.11 已按 `requirements.txt` 安装依赖时，也可直接 `python3 -m pytest -q`
（`pytest.ini` 已设 `pythonpath=backend`）。

## WS-SHD-10 实验台实跑（运行证据，非静态读码）

```bash
# 终端 A：起服务（建议用独立证据库；首次或需要与报告计数对齐时先清空）
rm -f /tmp/walseg-ws-shd10/run.sqlite*
PYTHONPATH=backend WALSEG_DB=/tmp/walseg-ws-shd10/run.sqlite \
  WALSEG_FIXTURES=fixtures \
  python3 -m uvicorn walseg.app:app --host 127.0.0.1 --port 15420

# 终端 B：端到端实验（25 项检查；含 30 次稳态、双路 + 八路争用、五页资源标记）
python3 scripts/run_ws_shd_10.py --base-url http://127.0.0.1:15420 --steady 30 --burst 8

# 真实 DOM 挂载冒烟（需 jsdom：在独立目录 npm i jsdom 后用 NODE_PATH 指入）
NODE_PATH=/tmp/jsdom-smoke/node_modules node scripts/frontend_dom_smoke.js \
  --base-url http://127.0.0.1:15420
```

本次交付时的实跑结论（可由上述命令复现；证据在 `evidence/ws-shd-10/`）：

- `scripts/run_ws_shd_10.py`：**25/25 检查 PASS，退出码 0**；
  产物 `evidence/ws-shd-10/report.json`、`REPORT.md`、`run.log`、样本副本 `WS-SHD-10.bin`；
- 稳态 31 次拒入 HTTP 全链路 P95 ≈ **22–32ms**、Max ≈ 23–34ms（同机连续复跑随负载波动），
  远低于机房预算 **100ms**；台账纯分片判定切片 P95 ≈ 0.03ms；
  pytest 100 次引擎全链路 P95 < 100ms（用 `PRAGMA synchronous=NORMAL` + 短事务）；
- 双路并发与 8 路突发同一错位页：**全部拒落、`segment_written=false`、台账各记对应笔数、
  正式段始终 1 段 / used=2**（两次干净复跑均如此）；
- `scripts/frontend_dom_smoke.js`（jsdom 真实挂载 + 登录 + 逐页断言）：**19/19 PASS**，
  日志 `evidence/ws-shd-10/frontend-dom-smoke.log`；开发期另用 21 项扩展 DOM 断言
  （含台账 40 行、11 检查无 fail 等）跑通，记录于同目录 `jsdom-mount-smoke.log`；
- `pytest -q`：**18 passed**（含样本格式、三面板同源、零增账实、解码归属、
  正反双向接纳、20 次稳态、100 次耗时预算、双线程/8 线程争用、路线纯净、鉴权）；
  系统 Python 与 `.venv` 两种环境均验证过。

> 仅靠静态阅读源码不能作为本实验台的交付依据：以上结论均来自对真实 uvicorn 进程的
> HTTP 投喂/并发、SQLite 账实核对与 jsdom 对交付五页的真实挂载渲染。

## 关键模块

```
backend/walseg/
  wal/constants.py        # 页布局（HEADER_SIZE=19, SHARD_KEY_OFFSET=18）+ 路线/预算常量
  wal/shard_key.py        # 分片键字节码码本与归属判定（解码面/投喂闸共用）
  wal/shard_sample.py     # WS-SHD-10 标准样本唯一构造源与元数据
  wal/page_codec.py       # 19 字节页头编解码（含 shard_key）
  wal/tlv.py              # TLV 扫描（零填充尾停止，避免空记录污染）
  ingest/shard_guard.py   # 甲路径闸门 + 台账 + 三面板同源快照/假绿检查/基线
  ingest/pipeline.py      # 投喂流水线：分片闸分支、账实零增、锁内串行记账
  store/schema.py         # shard_gate_events 台账表（不存原始页字节）
  store/repos.py          # ShardGateRepo / 仓储
  store/volume_stats.py   # 卷看板 shard_guard 守卫标记
  api/routes.py           # /api/shard-gate/*、/api/lab/samples/*、/api/lab/ws-shd-10/panels 等
  slotbook/faults/shard_mismatch.py  # 切口 10 wired=True, route=A
static/assets/views/
  shard_guard_panel.js    # 三块面板同源验收 + 结单判定
  ingest_lane.js          # WS-SHD-10 一键复现/争用复现/逐页裁决
  decode_bench.js         # 分片键归属解码 + 故障表
  journal_rail.js         # 日志册 + 错位拒译台账
  volume_board.js         # 卷目录看板守卫徽标
scripts/
  rebuild_fixtures.py     # 重建全部页夹具（含自检）
  run_ws_shd_10.py        # 实验台端到端运行器 → evidence/ws-shd-10/
  frontend_dom_smoke.js   # 五页 jsdom 真实挂载冒烟
  serve.sh                # 本地起栈
tests/test_ws_shd_10.py   # walseg-10 全套回归（12 用例）
evidence/ws-shd-10/       # 本次实跑报告与日志（交付证据）
```
