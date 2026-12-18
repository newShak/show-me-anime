"""封面解码后把空闲堆交还操作系统。"""

import zipfile
from io import BytesIO

from PIL import Image


def _jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (80, 120), (255, 0, 0)).save(buf, format="JPEG")
    return buf.getvalue()


def test_release_heap_is_safe_without_glibc():
    from app.services.memory import release_heap

    release_heap()


def test_folder_thumb_releases_heap_only_when_generated(client, gallery, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr("app.services.thumbnail.release_heap", lambda: calls.append("thumb"))
    monkeypatch.setattr("app.api.nodes.release_heap", lambda: calls.append("api"))

    album = gallery / "sample"
    album.mkdir()
    Image.new("RGB", (120, 160), (0, 128, 255)).save(album / "1.jpg", format="JPEG")
    client.post("/api/scan/trigger")
    node_id = client.get("/api/nodes").json()[0]["id"]

    first = client.get(f"/api/nodes/{node_id}/images/0/thumb")
    assert first.status_code == 200
    assert calls == ["thumb"]

    second = client.get(f"/api/nodes/{node_id}/images/0/thumb")
    assert second.status_code == 200
    assert calls == ["thumb"]

    folder_file = client.get(f"/api/nodes/{node_id}/images/0/file")
    assert folder_file.status_code == 200
    assert calls == ["thumb"]


def test_archive_page_releases_heap_after_response(client, gallery, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr("app.api.nodes.release_heap", lambda: calls.append("api"))
    monkeypatch.setattr("app.services.thumbnail.release_heap", lambda: calls.append("thumb"))

    archive = gallery / "comic.cbz"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("1.jpg", _jpeg_bytes())
    client.post("/api/scan/trigger")
    node_id = client.get("/api/nodes").json()[0]["id"]

    file_res = client.get(f"/api/nodes/{node_id}/images/0/file")
    assert file_res.status_code == 200
    assert calls == ["api"]

    thumb_res = client.get(f"/api/nodes/{node_id}/images/0/thumb")
    assert thumb_res.status_code == 200
    assert calls == ["api", "thumb", "api"]

    again = client.get(f"/api/nodes/{node_id}/images/0/thumb")
    assert again.status_code == 200
    assert calls == ["api", "thumb", "api", "api"]
