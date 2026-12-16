"""节点 PATCH API 测试。"""

from PIL import Image


def _make_album(gallery, names: list[str]):
    path = gallery / "patch-album"
    path.mkdir(parents=True)
    for name in names:
        Image.new("RGB", (40, 40), (255, 0, 0)).save(path / name, format="JPEG")


def test_patch_node_type_and_cover(client, gallery):
    _make_album(gallery, ["1.jpg", "2.jpg", "10.jpg"])
    client.post("/api/scan/trigger")

    nodes = client.get("/api/nodes").json()
    node_id = next(n["id"] for n in nodes if n["name"] == "patch-album")

    patch = client.patch(f"/api/nodes/{node_id}", json={"node_type": "album", "cover_index": 2})
    assert patch.status_code == 200
    body = patch.json()
    assert body["node_type"] == "album"
    assert body["cover_rel_path"] == "10.jpg"

    cover = client.get(f"/api/nodes/{node_id}/cover/thumb")
    assert cover.status_code == 200


def test_patch_display_name_and_search(client, gallery):
    _make_album(gallery, ["1.jpg"])
    client.post("/api/scan/trigger")
    node_id = next(n["id"] for n in client.get("/api/nodes").json() if n["name"] == "patch-album")

    renamed = client.patch(f"/api/nodes/{node_id}", json={"display_name": "  我的相册  "})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "patch-album"
    assert renamed.json()["display_name"] == "我的相册"

    by_label = client.get("/api/search", params={"q": "我的相册", "match": "title"})
    assert by_label.status_code == 200
    assert node_id in {item["id"] for item in by_label.json()["items"]}

    by_folder = client.get("/api/search", params={"q": "patch-album", "match": "title"})
    assert node_id in {item["id"] for item in by_folder.json()["items"]}

    same = client.patch(f"/api/nodes/{node_id}", json={"display_name": "patch-album"})
    assert same.status_code == 200
    assert same.json()["display_name"] is None

    cleared = client.patch(f"/api/nodes/{node_id}", json={"display_name": "  "})
    assert cleared.status_code == 200
    assert cleared.json()["display_name"] is None

    client.patch(f"/api/nodes/{node_id}", json={"display_name": "保留的名字"})
    client.post("/api/scan/trigger")
    again = client.get(f"/api/nodes/{node_id}").json()
    assert again["name"] == "patch-album"
    assert again["display_name"] == "保留的名字"


def test_patch_invalid_node_type(client, gallery):
    _make_album(gallery, ["1.jpg"])
    client.post("/api/scan/trigger")
    node_id = client.get("/api/nodes").json()[0]["id"]

    res = client.patch(f"/api/nodes/{node_id}", json={"node_type": "invalid"})
    assert res.status_code == 400
