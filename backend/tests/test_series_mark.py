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
    # 真实库常见的「章节号在前」写法，父目录名对不上也算章节。
    assert is_chapter_like("第1話-[作者]-作品名", "其他")
    assert is_chapter_like("第1-26話-[作者]-作品名", "其他")
    assert is_chapter_like("ch.2-作品名", "其他")
    # 带范围、卷、上中下的后缀写法。
    assert is_chapter_like("作品名-20話", "作品名")
    assert is_chapter_like("作品名 1-4", "作品名")
    assert is_chapter_like("作品名 上巻", "作品名")
    assert is_chapter_like("TS少女ハルキくん総集編・上", "TS少女ハルキくん総集編")
    assert is_chapter_like("[作者] 第2話", "作品名")
    assert is_chapter_like("第1話-[Lonely-Church-(鈴音れな)]-生意気メスガキに催眠制裁", "其他")
    assert not is_chapter_like("作品A", "作者")
    assert not is_chapter_like("作品名 第1话", "其他")
    # 作者目录里的不同作品，章节号在括号外也认不出父目录作品名。
    assert not is_chapter_like("[作者] 作品A 第1話", "作者")
    # 作者目录里只是作品编号，不是纯章节号。
    assert not is_chapter_like("[作者][作品名]01", "作者")
    assert work_stem("作品名 第8话") == work_stem("作品名")
    assert work_stem("第3话") == ""
    assert work_stem("[汉化组][C99] 作品名 第1话") == work_stem("作品名")
    assert work_stem("第1話-作品名") == work_stem("作品名")
    assert work_stem("[8cm] レンタル水泳部カノジョ 第8話") == work_stem(
        "[8cm]-レンタル水泳部カノジョ1-4"
    )
    assert work_stem("作品名&#124;副标题") == work_stem("作品名 副标题")
    assert work_stem("[封存个人汉化(主要是拼接)] 作品名") == work_stem("作品名")


def test_suggest_only_chapter_folders(client, gallery):
    nodes = _scan(client, gallery)
    body = client.get("/api/nodes/series-suggestions").json()
    paths = {item["path"] for item in body["items"]}
    assert paths == {"长篇/系列1", "作品名", "汉化系列"}
    series = next(item for item in body["items"] if item["path"] == "长篇/系列1")
    assert series["chapter_count"] == 2
    assert series["chapter_names"] == ["第1话", "第2话"]
    assert [cover["name"] for cover in series["covers"]] == ["第1话", "第2话"]
    assert series["covers"][0]["node_id"] == nodes["长篇/系列1/第1话"]["id"]
    assert series["covers"][0]["cover_rel_path"]
    assert "长篇" not in paths
    assert "作者" not in paths
    assert "下载" not in paths
    assert "散装" not in paths
    assert nodes["长篇"]["series_mark"] is None


def test_suggest_chapter_prefix_and_range(client, gallery):
    _touch(gallery / "长篇" / "[作者]-作品名-1-3" / "第1話-[作者]-作品名")
    _touch(gallery / "长篇" / "[作者]-作品名-1-3" / "第2話-[作者]-作品名")
    _touch(gallery / "长篇" / "[作者]-作品名-1-3" / "第3話-[作者]-作品名")
    _touch(gallery / "作品" / "作品 上巻")
    _touch(gallery / "作品" / "作品 下巻")
    _touch(gallery / "作者" / "作品A")
    _touch(gallery / "作者" / "作品B")
    _touch(gallery / "作者二" / "[作者二] 作品甲 第1話")
    _touch(gallery / "作者二" / "[作者二] 作品乙 第2話")
    _touch(gallery / "作者三" / "[作者三][作品丙]01")
    _touch(gallery / "作者三" / "[作者三][作品丙]02")
    client.post("/api/scan/trigger")

    paths = {item["path"] for item in client.get("/api/nodes/series-suggestions").json()["items"]}
    assert paths == {"长篇/[作者]-作品名-1-3", "作品"}
    assert "长篇" not in paths
    assert "作者" not in paths
    assert "作者二" not in paths
    assert "作者三" not in paths


def test_suggest_author_folder_with_prefix_chapters_is_skipped(client, gallery):
    _touch(gallery / "作者四" / "第1話-[作者四]-作品A")
    _touch(gallery / "作者四" / "第2話-[作者四]-作品B")
    _touch(gallery / "作者五" / "第3話-[作者五]-作品C")
    _touch(gallery / "作者五" / "第4話-[作者五]-作品D")
    client.post("/api/scan/trigger")
    assert client.get("/api/nodes/series-suggestions").json()["items"] == []


def test_suggest_shared_work_without_chapter_marker(client, gallery):
    _touch(gallery / "水蓮の宿" / "[水蓮の宿 (浅川)] 夏のヤリなおし1-5 総集編")
    _touch(gallery / "水蓮の宿" / "[水蓮の宿 (浅川)] 夏のヤリなおし6 -夏と田舎と幼馴染の妹-")
    _touch(gallery / "援助交配" / "[作者] 援助交配12-[中国翻訳]-[DL版]")
    _touch(gallery / "援助交配" / "[作者] 援助交配13-[中国翻訳]-[DL版]")
    client.post("/api/scan/trigger")
    paths = {item["path"] for item in client.get("/api/nodes/series-suggestions").json()["items"]}
    assert paths == {"水蓮の宿", "援助交配"}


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


def test_recommend_path_with_chapter_prefix(client, gallery):
    _touch(gallery / "[作者]-作品名-1-2" / "第1話-[作者]-作品名")
    _touch(gallery / "[作者]-作品名-1-2" / "第2話-[作者]-作品名")
    _touch(gallery / "系列P" / "第1話-[作者]-外传")
    _touch(gallery / "系列P" / "第2話-[作者]-外传")
    client.post("/api/scan/trigger")
    nodes = _scan_index(client)
    client.post(
        "/api/nodes/series-marks",
        json={"ids": [nodes["[作者]-作品名-1-2"]["id"], nodes["系列P"]["id"]], "mark": "series"},
    )
    by_name = client.post("/api/download/series-paths", json={"titles": ["[作者] 作品名 第8話"]}).json()
    assert [item["path"] for item in by_name["matches"]] == ["[作者]-作品名-1-2"]

    shared = client.post("/api/download/series-paths", json={"titles": ["[作者] 外传 第8話"]}).json()
    assert [item["path"] for item in shared["matches"]] == ["系列P"]


def _scan_index(client) -> dict[str, dict]:
    found: dict[str, dict] = {}
    pending = client.get("/api/nodes").json()
    while pending:
        node = pending.pop()
        found[node["path"]] = node
        pending.extend(client.get("/api/nodes", params={"parent_id": node["id"]}).json())
    return found
