"""虚拟合集。"""

import time

from PIL import Image


def _jpg(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 40), (20, 20, 20)).save(path, format="JPEG")


def _library(gallery):
    _jpg(gallery / "series" / "ch2" / "a.jpg")
    _jpg(gallery / "series" / "ch10" / "a.jpg")
    _jpg(gallery / "series" / "nested" / "ch1" / "a.jpg")
    _jpg(gallery / "mix" / "cover.jpg")
    _jpg(gallery / "mix" / "extra" / "1.jpg")
    _jpg(gallery / "mix" / "extra" / "2.jpg")
    _jpg(gallery / "solo" / "1.jpg")
    (gallery / "empty-branch" / "child").mkdir(parents=True)


def _index(client):
    found = {}

    def walk(parent_id=None):
        params = {} if parent_id is None else {"parent_id": parent_id}
        for node in client.get("/api/nodes", params=params).json():
            found[node["path"]] = node
            walk(node["id"])

    walk()
    return found


def _scan(client, gallery):
    _library(gallery)
    assert client.post("/api/scan/trigger").status_code == 200
    return _index(client)


def _create(client, name="合集"):
    res = client.post("/api/collections", json={"name": name})
    assert res.status_code == 200
    return res.json()


def test_reject_blank_name(client):
    res = client.post("/api/collections", json={"name": "   "})
    assert res.status_code == 400
    assert client.post("/api/collections", json={"name": "x" * 201}).status_code == 400


def test_strip_name(client):
    body = _create(client, "  第一季  ")
    assert body["name"] == "第一季"


def test_expand_container_in_name_order(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    res = client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["series"]["id"]]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["added"] == 3
    assert body["skipped"] == 0
    assert [item["name"] for item in body["chapters"]] == ["ch1", "ch2", "ch10"]
    assert [item["sort_order"] for item in body["chapters"]] == [0, 1, 2]
    assert "series" not in [item["name"] for item in body["chapters"]]


def test_expand_both_self_then_descendants(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    res = client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["mix"]["id"]]},
    )
    body = res.json()
    assert [item["name"] for item in body["chapters"]] == ["mix", "extra"]
    detail = client.get(f"/api/collections/{created['id']}").json()
    assert detail["chapter_count"] == 2
    assert detail["image_count"] == 3


def test_skip_duplicates_and_append(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    first = client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["solo"]["id"], nodes["solo"]["id"]]},
    ).json()
    assert first["added"] == 1
    assert first["skipped"] == 1
    second = client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["series"]["id"], nodes["solo"]["id"], 999999]},
    ).json()
    assert second["added"] == 3
    assert second["skipped"] == 2
    assert [item["name"] for item in second["chapters"]] == ["solo", "ch1", "ch2", "ch10"]
    assert [item["sort_order"] for item in second["chapters"]] == [0, 1, 2, 3]


def test_empty_container_counts_as_skipped(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    body = client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["empty-branch"]["id"]]},
    ).json()
    assert body["added"] == 0
    assert body["skipped"] == 1
    assert body["chapters"] == []


def test_same_album_can_join_two_collections(client, gallery):
    nodes = _scan(client, gallery)
    first = _create(client, "甲")
    second = _create(client, "乙")
    for item in (first, second):
        res = client.post(
            f"/api/collections/{item['id']}/chapters",
            json={"node_ids": [nodes["solo"]["id"]]},
        )
        assert res.json()["added"] == 1
    assert (gallery / "solo").exists()


def test_cover_must_be_member_and_falls_back(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["mix"]["id"]]},
    )
    detail = client.get(f"/api/collections/{created['id']}").json()
    extra = next(item for item in detail["chapters"] if item["name"] == "extra")
    mix = next(item for item in detail["chapters"] if item["name"] == "mix")
    assert detail["cover_choice_node_id"] is None
    assert detail["cover_node_id"] == mix["node_id"]

    bad = client.patch(
        f"/api/collections/{created['id']}",
        json={"cover_node_id": nodes["solo"]["id"]},
    )
    assert bad.status_code == 400

    patched = client.patch(
        f"/api/collections/{created['id']}",
        json={"cover_node_id": extra["node_id"]},
    ).json()
    assert patched["cover_choice_node_id"] == extra["node_id"]
    assert patched["cover_node_id"] == extra["node_id"]

    reset = client.patch(
        f"/api/collections/{created['id']}",
        json={"cover_node_id": None},
    ).json()
    assert reset["cover_choice_node_id"] is None
    assert reset["cover_node_id"] == mix["node_id"]
    client.patch(
        f"/api/collections/{created['id']}",
        json={"cover_node_id": extra["node_id"]},
    )

    removed = client.delete(
        f"/api/collections/{created['id']}/chapters/{extra['node_id']}"
    ).json()
    assert removed["cover_choice_node_id"] is None
    assert [item["name"] for item in removed["chapters"]] == ["mix"]
    assert removed["cover_node_id"] == mix["node_id"]


def test_reorder_rejects_partial_list(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    body = client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["series"]["id"]]},
    ).json()
    ids = [item["node_id"] for item in body["chapters"]]
    bad = client.put(
        f"/api/collections/{created['id']}/chapters/order",
        json={"node_ids": ids[:2]},
    )
    assert bad.status_code == 400
    swapped = client.put(
        f"/api/collections/{created['id']}/chapters/order",
        json={"node_ids": [ids[2], ids[0], ids[1]]},
    ).json()
    assert [item["node_id"] for item in swapped["chapters"]] == [ids[2], ids[0], ids[1]]
    assert [item["sort_order"] for item in swapped["chapters"]] == [0, 1, 2]


def test_list_orders_by_recent_update(client):
    first = _create(client, "旧")
    second = _create(client, "新")
    names = [item["name"] for item in client.get("/api/collections").json()]
    assert names[:2] == ["新", "旧"]
    time.sleep(0.2)
    client.patch(f"/api/collections/{first['id']}", json={"name": "更新"})
    names = [item["name"] for item in client.get("/api/collections").json()]
    assert names[0] == "更新"
    assert names[1] == second["name"]


def test_delete_all_collections_keeps_nodes(client, gallery):
    nodes = _scan(client, gallery)
    first = _create(client, "一")
    second = _create(client, "二")
    client.post(f"/api/collections/{first['id']}/chapters", json={"node_ids": [nodes["solo"]["id"]]})
    client.post(f"/api/collections/{second['id']}/chapters", json={"node_ids": [nodes["mix"]["id"]]})
    deleted = client.delete("/api/collections")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] == 2
    assert client.get("/api/collections").json() == []
    assert client.get(f"/api/nodes/{nodes['solo']['id']}").status_code == 200
    assert (gallery / "solo").exists()
    assert (gallery / "mix").exists()


def test_delete_collection_keeps_nodes(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["solo"]["id"]]},
    )
    assert client.delete(f"/api/collections/{created['id']}").status_code == 200
    assert client.get(f"/api/collections/{created['id']}").status_code == 404
    assert client.get(f"/api/nodes/{nodes['solo']['id']}").status_code == 200
    assert (gallery / "solo").exists()


def test_delete_node_removes_chapter_and_cover(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    client.post(
        f"/api/collections/{created['id']}/chapters",
        json={"node_ids": [nodes["mix"]["id"]]},
    )
    detail = client.get(f"/api/collections/{created['id']}").json()
    extra = next(item for item in detail["chapters"] if item["name"] == "extra")
    client.patch(
        f"/api/collections/{created['id']}",
        json={"cover_node_id": extra["node_id"]},
    )
    deleted = client.post("/api/nodes/batch-delete", json={"ids": [extra["node_id"]]})
    assert deleted.status_code == 200
    fresh = client.get(f"/api/collections/{created['id']}").json()
    assert extra["node_id"] not in [item["node_id"] for item in fresh["chapters"]]
    assert fresh["cover_choice_node_id"] is None
    assert fresh["chapter_count"] == 1


def test_missing_chapter_delete_is_404(client, gallery):
    nodes = _scan(client, gallery)
    created = _create(client)
    res = client.delete(f"/api/collections/{created['id']}/chapters/{nodes['solo']['id']}")
    assert res.status_code == 404
