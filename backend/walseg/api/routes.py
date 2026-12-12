"""应用路由注册。"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import Cookie, Depends, FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from walseg.api.deps import get_auth, get_store, require_operator
from walseg.ingest.pipeline import IngestPipeline
from walseg.ingest.shard_guard import ShardGuard, load_run_report, policy_payload
from walseg.ingest.validators import validate_byte_length, validate_quota, validate_source_name
from walseg.journal.replay import ReplayPlanner, format_journal_row
from walseg.settings import SESSION_COOKIE, repo_root
from walseg.slotbook.registry import discover_faults
from walseg.store.repos import IngestRepo, QuarantineRepo, SegmentRepo, VolumeRepo
from walseg.store.volume_stats import all_volume_cards, volume_dashboard
from walseg.api.help_text import help_bundle
from walseg.wal.record_lexicon import export_flat, lexicon_stats
from walseg.wal.segment_scan import scan_segment_bytes, scan_to_api
from walseg.wal.shard_key import attribute_page_shard
from walseg.wal.shard_sample import (
    WS_SHD_10_SAMPLE_ID,
    build_ws_shd_10_segment,
    sample_metadata,
)


def create_app() -> FastAPI:
    app = FastAPI(title="WAL 段实验室", version="0.2.0-walseg-10")
    static_root = repo_root() / "static"

    @app.get("/api/health")
    def health():
        return {"ok": True, "service": "walseg", "case": "walseg-10", "route": "A_STATELESS_REJECT"}

    @app.get("/api/help")
    def help_index():
        return {"ok": True, "items": help_bundle()}

    @app.post("/api/auth/login")
    async def login(payload: dict):
        login_name = str(payload.get("login", "")).strip()
        password = str(payload.get("password", ""))
        result = get_auth().login(login_name, password)
        if result is None:
            return {"ok": False, "message": "账号或口令错误"}
        token, profile = result
        resp = JSONResponse({"ok": True, "profile": profile})
        resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")
        return resp

    @app.post("/api/auth/logout")
    def logout(token: str | None = Cookie(default=None, alias=SESSION_COOKIE)):
        get_auth().logout(token)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(SESSION_COOKIE)
        return resp

    @app.get("/api/auth/me")
    def me(profile: dict = Depends(require_operator)):
        return {"ok": True, "profile": profile}

    @app.get("/api/volumes")
    def list_volumes(profile: dict = Depends(require_operator)):
        store = get_store()
        rows = VolumeRepo(store).list_volumes()
        return {"ok": True, "items": rows}

    @app.get("/api/volumes/{vol_key}/segments")
    def list_segments(vol_key: str, profile: dict = Depends(require_operator)):
        store = get_store()
        vol = VolumeRepo(store).by_key(vol_key)
        if vol is None:
            return {"ok": False, "message": "段卷不存在"}
        segs = SegmentRepo(store).list_for_volume(int(vol["id"]))
        return {"ok": True, "items": segs}

    @app.get("/api/journal/recent")
    def journal_recent(profile: dict = Depends(require_operator)):
        store = get_store()
        rows = ReplayPlanner(store).recent_feed(60)
        return {"ok": True, "items": [format_journal_row(row) for row in rows]}

    @app.get("/api/quarantine/{vol_key}")
    def quarantine_list(vol_key: str, profile: dict = Depends(require_operator)):
        store = get_store()
        vol = VolumeRepo(store).by_key(vol_key)
        if vol is None:
            return {"ok": False, "message": "段卷不存在"}
        rows = QuarantineRepo(store).list_for_volume(int(vol["id"]))
        return {"ok": True, "items": rows}

    @app.post("/api/ingest/upload")
    async def ingest_upload(
        vol_key: str = Form(...),
        source_name: str = Form(...),
        strict_crc: bool = Form(True),
        case_no: str = Form(""),
        sample_id: str = Form(""),
        file: UploadFile = File(...),
        profile: dict = Depends(require_operator),
    ):
        store = get_store()
        vol = VolumeRepo(store).by_key(vol_key)
        if vol is None:
            return {"ok": False, "message": "段卷不存在"}
        raw = await file.read()
        ok_len, msg = validate_byte_length(raw)
        if not ok_len:
            return {"ok": False, "message": msg}
        pages = len(raw) // 512
        ok_quota, quota_msg = validate_quota(int(vol["used_pages"]), int(vol["quota_pages"]), pages)
        if not ok_quota:
            return {"ok": False, "message": quota_msg}
        ok_name, name_or_msg = validate_source_name(source_name)
        if not ok_name:
            return {"ok": False, "message": name_or_msg}
        outcome = IngestPipeline(store).run(
            int(profile["id"]),
            vol_key,
            name_or_msg,
            raw,
            strict_crc=strict_crc,
            case_no=case_no.strip(),
            sample_id=sample_id.strip(),
        )
        return {"ok": True, "outcome": asdict(outcome)}

    @app.get("/api/ingest/jobs/{job_key}")
    def ingest_job(job_key: str, profile: dict = Depends(require_operator)):
        detail = IngestRepo(get_store()).job_detail(job_key)
        if detail is None:
            return {"ok": False, "message": "作业不存在"}
        return {"ok": True, "job": detail}

    @app.post("/api/decode/preview")
    async def decode_preview(
        file: UploadFile = File(...),
        vol_key: str | None = Form(None),
        profile: dict = Depends(require_operator),
    ):
        raw = await file.read()
        rows = scan_segment_bytes(raw, strict_crc=True)
        pages = scan_to_api(rows)
        directory_shard: int | None = None
        if vol_key:
            vol = VolumeRepo(get_store()).by_key(vol_key)
            if vol is not None:
                directory_shard = int(vol["shard_id"])
                for page in pages:
                    if page.get("ok") and "shard_key" in page:
                        page["shard_attribution"] = attribute_page_shard(
                            int(page["shard_key"]), directory_shard
                        ).to_api()
        return {"ok": True, "pages": pages, "target_vol_key": vol_key, "directory_shard_id": directory_shard}

    @app.get("/api/slotbook/faults")
    def slotbook_faults(profile: dict = Depends(require_operator)):
        return {"ok": True, "items": discover_faults()}

    @app.get("/api/volumes/board")
    def volumes_board(profile: dict = Depends(require_operator)):
        return {"ok": True, "items": all_volume_cards(get_store())}

    @app.get("/api/volumes/{vol_key}/board")
    def volume_board(vol_key: str, profile: dict = Depends(require_operator)):
        board = volume_dashboard(get_store(), vol_key)
        if board is None:
            return {"ok": False, "message": "段卷不存在"}
        return {"ok": True, "board": board}

    # ---- walseg-10：分片键错位治理实验台 API（三块面板同源） ----

    @app.get("/api/shard-gate/policy")
    def shard_gate_policy(profile: dict = Depends(require_operator)):
        return {"ok": True, "policy": policy_payload()}

    @app.get("/api/shard-gate/summary")
    def shard_gate_summary(profile: dict = Depends(require_operator)):
        return {"ok": True, "summary": ShardGuard(get_store()).summary()}

    @app.get("/api/shard-gate/events")
    def shard_gate_events(limit: int = 50, profile: dict = Depends(require_operator)):
        return {"ok": True, "items": ShardGuard(get_store()).recent_events(min(max(limit, 1), 500))}

    @app.get("/api/lab/samples")
    def lab_samples(profile: dict = Depends(require_operator)):
        return {"ok": True, "items": [sample_metadata()]}

    @app.get("/api/lab/samples/{sample_id}/bytes")
    def lab_sample_bytes(sample_id: str, profile: dict = Depends(require_operator)):
        if sample_id != WS_SHD_10_SAMPLE_ID:
            return JSONResponse({"ok": False, "message": "未知段样本"}, status_code=404)
        data = build_ws_shd_10_segment()
        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": 'inline; filename="page_ws_shd_10.bin"',
                "X-Walseg-Case": "walseg-10",
                "X-Walseg-Sample": WS_SHD_10_SAMPLE_ID,
                "X-Walseg-Shard-Byte": "02",
            },
        )

    @app.get("/api/lab/ws-shd-10/panels")
    def lab_ws_shd_10_panels(profile: dict = Depends(require_operator)):
        return {"ok": True, "panel": ShardGuard(get_store()).three_panel_snapshot()}

    @app.get("/api/lab/run-report")
    def lab_run_report(profile: dict = Depends(require_operator)):
        report = load_run_report()
        return {"ok": True, "available": report is not None, "report": report}

    @app.get("/api/lexicon/samples")
    def lexicon_samples(profile: dict = Depends(require_operator)):
        return {"ok": True, "stats": lexicon_stats(), "items": export_flat()[:40]}

    app.mount("/assets", StaticFiles(directory=str(static_root / "assets")), name="assets")

    @app.get("/")
    def index_page():
        return FileResponse(static_root / "index.html")

    return app
