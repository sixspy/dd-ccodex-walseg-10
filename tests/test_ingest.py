from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _login(client):
    client.post("/api/auth/login", json={"login": "walseg01", "password": "walseg01"})


def test_ingest_good_segment(client):
    _login(client)
    # seed_seg_a.bin 已按新页布局重建：两页页头分片键字节域均为 1（A 卷目录），
    # 因此其归属卷就是 VOL-SHARD-01；旧用例把它投到 VOL-SHARD-02 在 walseg-10
    # 主链路下属于跨分片错投，会被分片键闸拒落。
    raw = (ROOT / "fixtures" / "seed_seg_a.bin").read_bytes()
    files = {"file": ("seg.bin", raw, "application/octet-stream")}
    data = {"vol_key": "VOL-SHARD-01", "source_name": "pytest-good", "strict_crc": "true"}
    res = client.post("/api/ingest/upload", data=data, files=files)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["outcome"]["good_pages"] == 2
    assert body["outcome"]["bad_pages"] == 0
    assert body["outcome"]["shard_mismatch_pages"] == 0


def test_ingest_rejects_bad_crc(client):
    _login(client)
    raw = (ROOT / "fixtures" / "pages" / "page_crc_bad.bin").read_bytes()
    files = {"file": ("bad.bin", raw, "application/octet-stream")}
    data = {"vol_key": "VOL-SHARD-02", "source_name": "pytest-bad", "strict_crc": "true"}
    res = client.post("/api/ingest/upload", data=data, files=files)
    body = res.json()
    assert body["ok"] is True
    assert body["outcome"]["bad_pages"] == 1
