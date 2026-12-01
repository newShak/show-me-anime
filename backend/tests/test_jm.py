"""JM 号与图片还原。"""

from PIL import Image

from app.services.jm.client import JmLookupError, normalize_jm_id, parse_series_chapters, tag_names
from app.services.jm.scramble import descramble_image, segment_count
from app.services.download.jobs import default_target_rel_path
from app.services.download.registry import list_sources


def test_normalize_jm_id():
    assert normalize_jm_id("621947") == "621947"
    assert normalize_jm_id("jm621947") == "621947"
    assert normalize_jm_id(" JM621947 ") == "621947"
    try:
        normalize_jm_id("abc")
    except JmLookupError as exc:
        assert exc.status_code == 400
    else:
        raise AssertionError("expected invalid id")


def test_tag_names():
    assert tag_names({"tags": ["全彩", " 中文 ", "全彩"]}) == ("全彩", "中文")
    assert tag_names({"tags": "全彩 中文"}) == ("全彩", "中文")
    assert tag_names({}) == ()


def test_segment_count_uses_filename_without_suffix():
    assert segment_count(220980, 621947, "00001") == 4
    assert segment_count(220980, 100, "00001") == 0
    assert segment_count(220980, 221000, "00001") == 10


def test_descramble_swaps_halves_when_even():
    src = Image.new("RGB", (4, 10))
    for y in range(10):
        for x in range(4):
            src.putpixel((x, y), (y, 0, 0))
    out = descramble_image(src, 2)
    assert out.size == src.size
    assert out.getpixel((0, 0)) == (5, 0, 0)
    assert out.getpixel((0, 5)) == (0, 0, 0)


def test_parse_series_chapters():
    chapters = parse_series_chapters(
        [
            {"id": "11", "name": " 第一话 ", "sort": "2"},
            {"id": "", "name": "空"},
            "bad",
            {"id": "10", "sort": 1},
        ]
    )
    assert [(c.id, c.index, c.name) for c in chapters] == [("11", 2, "第一话"), ("10", 1, "第1話")]
    assert parse_series_chapters(None) == ()


def test_jm_resolve_single_and_series(monkeypatch):
    from app.services.download.jm_adapter import JmAdapter
    from app.services.jm.client import JmAlbum, JmChapter

    def album(**kwargs):
        base = dict(
            album_id="1",
            title="单本",
            page_count=2,
            tags=(),
            chapters=(),
            photo_id="9",
            images=("00001.webp", "00002.webp"),
            scramble_id=1,
            image_hosts=("cdn.example",),
            cover_id="1",
        )
        base.update(kwargs)
        return JmAlbum(**base)

    monkeypatch.setattr(
        "app.services.download.jm_adapter.lookup_album",
        lambda raw_id, settings=None: album(),
    )
    target = JmAdapter().resolve_download("1")
    assert target.kind == "images"
    assert target.urls == ["jm://9/0", "jm://9/1"]

    monkeypatch.setattr(
        "app.services.download.jm_adapter.lookup_album",
        lambda raw_id, settings=None: album(chapters=(JmChapter("2", 1, "第一话"),)),
    )
    try:
        JmAdapter().resolve_download("1")
    except ValueError as exc:
        assert "合集" in str(exc)
    else:
        raise AssertionError("series must not download as one album")
    sources = list_sources()
    assert any(s["id"] == "jm" and s["name"] == "JM" for s in sources)
    path = default_target_rel_path("jm", "示例", "621947")
    assert path == "imports/示例"


def test_decode_domain_list_reads_server():
    import base64
    import hashlib
    import json

    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    from app.services.jm.client import _DOMAIN_LIST_SECRET, _decode_domain_list

    payload = json.dumps(
        {"Server": ["https://www.example.com/path", "www.example.com", "cdn.example"]}
    ).encode()
    pad = 16 - (len(payload) % 16)
    payload += bytes([pad]) * pad
    key = hashlib.md5(_DOMAIN_LIST_SECRET.encode()).hexdigest().encode()
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    text = base64.b64encode(encryptor.update(payload) + encryptor.finalize()).decode()
    assert _decode_domain_list("\u00ff" + text) == ("www.example.com", "cdn.example")


def test_domain_order_uses_three_layers(monkeypatch):
    import app.services.jm.client as client

    monkeypatch.setattr(client, "_api_domain", "last.example")
    monkeypatch.setattr(client, "_dynamic_api_domains", lambda: ("dyn.example", "last.example"))

    class _Settings:
        download_jm_api_domain = "https://cfg.example/album"

    monkeypatch.setattr(client, "get_settings", lambda: _Settings())
    assert client._domain_order() == ["last.example", "cfg.example", "dyn.example"]


def test_fetched_images_reuse_client_and_skip_cache(tmp_path, monkeypatch):
    from contextlib import nullcontext

    from app.services.download.jobs import _write_fetched_images

    cache = tmp_path / "pages"
    dest = tmp_path / "dest"
    cache.mkdir()
    dest.mkdir()
    (cache / "001.jpg").write_bytes(b"already")
    calls = []

    class Adapter:
        def open_download_client(self):
            return nullcontext("same-client")

        def fetch_download_file(self, album_id, index, client=None):
            calls.append((index, client))
            return b"new", "image/jpeg"

    monkeypatch.setattr("app.services.download.jobs._update", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.services.download.jobs._check_cancel", lambda job_id: None)
    skipped = _write_fetched_images(Adapter(), "1", 2, cache, dest, "job", False)
    assert calls == [(1, "same-client")]
    assert (cache / "002.jpg").read_bytes() == b"new"
    assert skipped == 0


def test_fetched_images_download_together(tmp_path, monkeypatch):
    import threading
    from contextlib import nullcontext

    from app.services.download.jobs import _write_fetched_images

    cache = tmp_path / "pages"
    dest = tmp_path / "dest"
    cache.mkdir()
    dest.mkdir()
    started = threading.Event()
    release = threading.Event()
    calls: list[int] = []

    class Adapter:
        def open_download_client(self):
            return nullcontext("same-client")

        def fetch_download_file(self, album_id, index, client=None):
            calls.append(index)
            if len(calls) >= 2:
                started.set()
            assert release.wait(2)
            return b"page", "image/jpeg"

    monkeypatch.setattr("app.services.download.jobs._update", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.services.download.jobs._check_cancel", lambda job_id: None)
    monkeypatch.setattr("app.services.download.jobs._jm_image_limit", lambda: 2)

    def finish():
        assert started.wait(2)
        release.set()

    threading.Thread(target=finish, daemon=True).start()
    _write_fetched_images(Adapter(), "1", 2, cache, dest, "job", False)
    assert sorted(calls) == [0, 1]
    assert (cache / "001.jpg").read_bytes() == b"page"
    assert (cache / "002.jpg").read_bytes() == b"page"


def test_retry_keeps_saved_pages(tmp_path, monkeypatch):
    from app.services.download import jobs as download_jobs
    from app.services.download.types import DownloadJobState

    cache = tmp_path / "job1"
    cache.mkdir()
    (cache / "001.jpg").write_bytes(b"page")
    job = DownloadJobState(
        id="job1",
        source="jm",
        album_id="1",
        title="t",
        target_rel_path="imports/t",
        status="failed",
    )

    class IdleThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr(download_jobs, "get_job", lambda job_id: job)
    monkeypatch.setattr(download_jobs, "job_cache_dir", lambda settings, job_id: cache)
    monkeypatch.setattr(download_jobs, "_update", lambda *args, **kwargs: None)
    monkeypatch.setattr(download_jobs.threading, "Thread", IdleThread)
    download_jobs.retry_download_job("job1")
    assert (cache / "001.jpg").read_bytes() == b"page"

