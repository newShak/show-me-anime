"""集合搜索 API 测试。"""

import os

from PIL import Image


def _make_album(gallery, name: str, image_name: str = "1.jpg"):
    path = gallery / name
    path.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 40), (255, 0, 0)).save(path / image_name, format="JPEG")


def test_search_by_folder_name(client, gallery):
    _make_album(gallery, "my-comic-collection")
    _make_album(gallery, "other-folder")
    client.post("/api/scan/trigger")

    res = client.get("/api/search", params={"q": "comic"})
    assert res.status_code == 200
    body = res.json()
    assert body["total"] >= 1
    assert any("comic" in item["name"].lower() or "comic" in item["path"].lower() for item in body["items"])


def test_search_node_types_returns_directories_only(client, gallery):
    _make_album(gallery, "loli/aaa")
    client.post("/api/scan/trigger")

    dirs = client.get(
        "/api/search",
        params={"q": "loli", "node_types": "container,both", "limit": 1},
    )
    assert dirs.status_code == 200
    body = dirs.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "loli"
    assert body["items"][0]["node_type"] == "container"

    invalid = client.get("/api/search", params={"q": "loli", "node_types": "nope"})
    assert invalid.status_code == 400


def test_search_title_match_keeps_named_folder_on_first_page(client, gallery):
    _make_album(gallery, "长篇/aaa/book")
    _make_album(gallery, "长篇/长篇外传/book")
    client.post("/api/scan/trigger")

    plain = client.get("/api/search", params={"q": "长篇", "node_types": "container", "limit": 1}).json()
    assert plain["items"][0]["name"] == "aaa"
    assert plain["total"] == 3

    matched = client.get(
        "/api/search",
        params={"q": "长篇", "node_types": "container", "match": "title", "limit": 1},
    ).json()
    assert matched["total"] == 2
    assert matched["items"][0]["name"] == "长篇"
    assert matched["items"][0]["path"] == "长篇"

    page = client.get(
        "/api/search",
        params={"q": "长篇", "node_types": "container", "match": "title"},
    ).json()
    assert [item["name"] for item in page["items"]] == ["长篇", "长篇外传"]

    library = client.get("/api/search", params={"q": "长篇"}).json()
    assert any(item["path"] == "长篇/aaa" for item in library["items"])

    invalid = client.get("/api/search", params={"q": "长篇", "match": "path"})
    assert invalid.status_code == 400


def test_search_sort_by_name_and_mtime(client, gallery):
    _make_album(gallery, "b-item")
    _make_album(gallery, "a-item")
    os.utime(gallery / "b-item", (1, 1_000))
    os.utime(gallery / "a-item", (1, 2_000))
    client.post("/api/scan/trigger")

    by_name = client.get("/api/search", params={"q": "item", "sort_by": "name", "sort_order": "asc"}).json()
    assert [item["name"] for item in by_name["items"]] == ["a-item", "b-item"]

    by_name_desc = client.get("/api/search", params={"q": "item", "sort_by": "name", "sort_order": "desc"}).json()
    assert [item["name"] for item in by_name_desc["items"]] == ["b-item", "a-item"]

    by_time = client.get("/api/search", params={"q": "item", "sort_by": "mtime", "sort_order": "desc"}).json()
    assert [item["name"] for item in by_time["items"]] == ["a-item", "b-item"]

    by_time_asc = client.get("/api/search", params={"q": "item", "sort_by": "mtime", "sort_order": "asc"}).json()
    assert [item["name"] for item in by_time_asc["items"]] == ["b-item", "a-item"]

    invalid = client.get("/api/search", params={"q": "item", "sort_by": "size"})
    assert invalid.status_code == 400


def test_search_does_not_find_image_filename(client, gallery):
    _make_album(gallery, "album-a", "secret-page-99.jpg")
    client.post("/api/scan/trigger")

    res = client.get("/api/search", params={"q": "secret-page-99"})
    assert res.status_code == 200
    assert res.json()["total"] == 0


def test_search_substring_chinese_and_digits(client, gallery):
    _make_album(gallery, "东京")
    _make_album(gallery, "东京222")
    _make_album(gallery, "素晴")
    client.post("/api/scan/trigger")

    jing = client.get("/api/search", params={"q": "京"}).json()
    assert jing["total"] == 2
    assert {item["name"] for item in jing["items"]} == {"东京", "东京222"}

    digits = client.get("/api/search", params={"q": "222"}).json()
    assert digits["total"] == 1
    assert digits["items"][0]["name"] == "东京222"


def test_search_by_tags_and(client, gallery):
    _make_album(gallery, "album-a")
    _make_album(gallery, "album-b")
    _make_album(gallery, "album-c")
    client.post("/api/scan/trigger")

    t1 = client.post("/api/tags", json={"name": "科幻"}).json()["id"]
    t2 = client.post("/api/tags", json={"name": "冒险"}).json()["id"]
    nodes = {n["name"]: n["id"] for n in client.get("/api/nodes").json()}

    client.put(f"/api/tags/nodes/{nodes['album-a']}", json={"tag_ids": [t1, t2]})
    client.put(f"/api/tags/nodes/{nodes['album-b']}", json={"tag_ids": [t1]})
    client.put(f"/api/tags/nodes/{nodes['album-c']}", json={"tag_ids": [t2]})

    or_res = client.get("/api/search", params={"tags": f"{t1},{t2}", "tag_mode": "or"}).json()
    assert {item["name"] for item in or_res["items"]} == {"album-a", "album-b", "album-c"}

    and_res = client.get("/api/search", params={"tags": f"{t1},{t2}", "tag_mode": "and"}).json()
    assert and_res["total"] == 1
    assert and_res["items"][0]["name"] == "album-a"


def test_search_by_tags_or(client, gallery):
    _make_album(gallery, "album-a")
    _make_album(gallery, "album-b")
    _make_album(gallery, "album-c")
    client.post("/api/scan/trigger")

    t1 = client.post("/api/tags", json={"name": "科幻"}).json()["id"]
    t2 = client.post("/api/tags", json={"name": "冒险"}).json()["id"]
    nodes = {n["name"]: n["id"] for n in client.get("/api/nodes").json()}

    client.put(f"/api/tags/nodes/{nodes['album-a']}", json={"tag_ids": [t1]})
    client.put(f"/api/tags/nodes/{nodes['album-b']}", json={"tag_ids": [t2]})

    res = client.get("/api/search", params={"tags": f"{t1},{t2}"})
    assert res.status_code == 200
    names = {item["name"] for item in res.json()["items"]}
    assert names == {"album-a", "album-b"}

    single = client.get("/api/search", params={"tags": str(t1)}).json()
    assert len(single["items"]) == 1
    assert single["items"][0]["name"] == "album-a"
