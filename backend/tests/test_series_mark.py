"""系列标记：规则建议、确认写入、下载路径推荐。"""

from pathlib import Path

from app.services.series_mark import is_chapter_like, work_stem


def _touch(dir_path: Path, name: str = "1.jpg") -> None:
    dir_path.mkdir(parents=True, exist_ok=True)
    (dir_path / name).write_bytes(b"x")


def _scan(client, gallery: Path) -> dict[str, dict]:
    _touch(gallery / "长篇" / "系列1" / "第1话")
    _touch(gallery / "长篇" / "系列1" / "第2话")
    _touch(gallery / "长篇" / "系列2" / "第1话")
    _touch(gallery / "作者" / "作品A")
    _touch(gallery / "作者" / "作品B")
    _touch(gallery / "下载" / "单话")
    _touch(gallery / "作品名" / "作品名 第1话")
    _touch(gallery / "作品名" / "作品名 第2话")
    _touch(gallery / "汉化系列" / "[汉化组] 第1话")
    _touch(gallery / "汉化系列" / "[汉化组] 第2话")
    _touch(gallery / "散装" / "作品甲 第1话")
    _touch(gallery / "散装" / "作品乙 第2话")
    client.post("/api/scan/trigger")
    nodes = client.get("/api/nodes").json()
    found: dict[str, dict] = {}
    pending = list(nodes)
    while pending:
        node = pending.pop()
        found[node["path"]] = node
        children = client.get("/api/nodes", params={"parent_id": node["id"]}).json()
        pending.extend(children)
    return found


def test_chapter_like_names():
    assert is_chapter_like("第1话", "系列1")
    assert is_chapter_like("[汉化组] 第2话", "系列1")
    assert is_chapter_like("作品名 第1话", "作品名")
    assert is_chapter_like("作品名-03", "作品名")
    assert not is_chapter_like("作品A", "作者")
    assert not is_chapter_like("作品名 第1话", "其他")
    assert work_stem("作品名 第8话") == work_stem("作品名")
    assert work_stem("第3话") == ""
    assert work_stem("[汉化组][C99] 作品名 第1话") == work_stem("作品名")


def test_suggest_only_chapter_folders(client, gallery):
    nodes = _scan(client, gallery)
    body = client.get("/api/nodes/series-suggestions").json()
    paths = {item["path"] for item in body["items"]}
    assert paths == {"长篇/系列1", "作品名", "汉化系列"}
    series = next(item for item in body["items"] if item["path"] == "长篇/系列1")
    assert series["chapter_count"] == 2
    assert series["chapter_names"] == ["第1话", "第2话"]
    assert "长篇" not in paths
    assert "作者" not in paths
    assert "下载" not in paths
    assert "散装" not in paths
    assert nodes["长篇"]["series_mark"] is None


def test_apply_mark_skips_albums_and_hides_from_suggest(client, gallery):
    nodes = _scan(client, gallery)
    album_id = nodes["长篇/系列1/第1话"]["id"]
    folder_id = nodes["长篇/系列1"]["id"]
    res = client.post("/api/nodes/series-marks", json={"ids": [folder_id, album_id], "mark": "series"})
    assert res.status_code == 200
    assert res.json() == {"updated": 1, "skipped": 1}

    again = client.get("/api/nodes/series-suggestions").json()
    assert "长篇/系列1" not in {item["path"] for item in again["items"]}
    assert "作品名" in {item["path"] for item in again["items"]}

    cleared = client.post("/api/nodes/series-marks", json={"ids": [folder_id], "mark": None})
    assert cleared.status_code == 200
    assert cleared.json()["updated"] == 1
    restored = client.get("/api/nodes/series-suggestions").json()
    assert "长篇/系列1" in {item["path"] for item in restored["items"]}


def test_not_series_stays_out_of_suggest(client, gallery):
    nodes = _scan(client, gallery)
    folder_id = nodes["作品名"]["id"]
    res = client.post("/api/nodes/series-marks", json={"ids": [folder_id], "mark": "not_series"})
    assert res.status_code == 200
    paths = {item["path"] for item in client.get("/api/nodes/series-suggestions").json()["items"]}
    assert "作品名" not in paths


def test_mark_direct_children(client, gallery):
    nodes = _scan(client, gallery)
    parent_id = nodes["长篇"]["id"]
    res = client.post("/api/nodes/series-marks/children", json={"parent_id": parent_id, "mark": "series"})
    assert res.status_code == 200
    assert res.json()["updated"] == 2
    parent = client.get(f"/api/nodes/{parent_id}").json()
    assert parent["series_mark"] is None
    child = client.get(f"/api/nodes/{nodes['长篇/系列1']['id']}").json()
    assert child["series_mark"] == "series"
    missing = client.post("/api/nodes/series-marks/children", json={"parent_id": 999999, "mark": "series"})
    assert missing.status_code == 404


def test_scan_keeps_series_mark(client, gallery):
    nodes = _scan(client, gallery)
    folder_id = nodes["长篇/系列1"]["id"]
    client.post("/api/nodes/series-marks", json={"ids": [folder_id], "mark": "series"})
    _touch(gallery / "长篇" / "系列1" / "第1话", "2.jpg")
    client.post("/api/scan/trigger")
    refreshed = client.get(f"/api/nodes/{folder_id}").json()
    assert refreshed["series_mark"] == "series"


def test_recommend_path_by_folder_name_and_chapter_stem(client, gallery):
    nodes = _scan(client, gallery)
    _touch(gallery / "系列1" / "1话")
    _touch(gallery / "系列1" / "2话")
    client.post("/api/scan/trigger")
    nodes = _scan_index(client)
    client.post(
        "/api/nodes/series-marks",
        json={
            "ids": [nodes["作品名"]["id"], nodes["系列1"]["id"], nodes["长篇/系列1"]["id"]],
            "mark": "series",
        },
    )
    by_name = client.post("/api/download/series-paths", json={"titles": ["作品名 第8话"]}).json()
    assert [item["path"] for item in by_name["matches"]] == ["作品名"]

    numbered = client.post("/api/download/series-paths", json={"titles": ["某作品 第3话"]}).json()
    assert numbered["matches"] == []

    diverge = client.post(
        "/api/download/series-paths",
        json={"titles": ["作品名 第1话", "某作品 第2话"]},
    ).json()
    assert diverge["matches"] == []

    same = client.post(
        "/api/download/series-paths",
        json={"titles": ["作品名 第3话", "作品名 第4话"]},
    ).json()
    assert [item["path"] for item in same["matches"]] == ["作品名"]


def test_recommend_uses_shared_chapter_stem(client, gallery):
    _touch(gallery / "口袋" / "海边 第1话")
    _touch(gallery / "口袋" / "海边 第2话")
    client.post("/api/scan/trigger")
    nodes = _scan_index(client)
    client.post("/api/nodes/series-marks", json={"ids": [nodes["口袋"]["id"]], "mark": "series"})
    body = client.post("/api/download/series-paths", json={"titles": ["海边 第8话"]}).json()
    assert [item["path"] for item in body["matches"]] == ["口袋"]
    unmarked = client.post("/api/nodes/series-marks", json={"ids": [nodes["口袋"]["id"]], "mark": None})
    assert unmarked.status_code == 200
    hidden = client.post("/api/download/series-paths", json={"titles": ["海边 第8话"]}).json()
    assert hidden["matches"] == []


def _scan_index(client) -> dict[str, dict]:
    found: dict[str, dict] = {}
    pending = client.get("/api/nodes").json()
    while pending:
        node = pending.pop()
        found[node["path"]] = node
        pending.extend(client.get("/api/nodes", params={"parent_id": node["id"]}).json())
    return found
