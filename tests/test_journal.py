def _login(client):
    client.post("/api/auth/login", json={"login": "walseg01", "password": "walseg01"})


def test_journal_seed_rows(client):
    _login(client)
    res = client.get("/api/journal/recent")
    assert res.status_code == 200
    items = res.json()["items"]
    assert len(items) >= 1
    assert any(row["action"] == "seed_segment" for row in items)


def test_slotbook_discover(client):
    _login(client)
    res = client.get("/api/slotbook/faults")
    items = res.json()["items"]
    assert len(items) == 15
    slugs = {item["slug"]: item for item in items}
    assert "torn_magic" in slugs
    assert "mix_read_quarantine" in slugs
    # walseg-10 切口已接线为甲路径分片键错位拒落，其余 14 个切口仍为空桩。
    wired = {item["slug"]: item["wired"] for item in items}
    assert wired["shard_mismatch"] is True
    assert sum(1 for flag in wired.values() if flag) == 1
    assert slugs["shard_mismatch"]["page_type"] == 0xAA
