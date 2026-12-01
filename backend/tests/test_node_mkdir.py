"""mkdir 节点目录测试。"""

import threading
import time

import pytest


@pytest.fixture(autouse=True)
def _join_mkdir_scans():
    yield
    for thread in threading.enumerate():
        if thread.name == "scan-mkdir":
            thread.join(timeout=5)


def test_mkdir_root(client, gallery):
    res = client.post("/api/nodes/mkdir", json={"name": "download-test"})
    assert res.status_code == 200
    body = res.json()
    assert body["path"] == "download-test"
    assert (gallery / "download-test").is_dir()

    dup = client.post("/api/nodes/mkdir", json={"name": "download-test"})
    assert dup.status_code == 200
    assert dup.json()["id"] == body["id"]


def test_mkdir_nested(client, gallery):
    root = client.post("/api/nodes/mkdir", json={"name": "imports-batch"}).json()
    child = client.post("/api/nodes/mkdir", json={"parent_id": root["id"], "name": "wnacg"})
    assert child.status_code == 200
    assert child.json()["path"] == "imports-batch/wnacg"
    assert (gallery / "imports-batch" / "wnacg").is_dir()
    parent = client.get(f"/api/nodes/{root['id']}").json()
    assert parent["subdir_count"] == 1


def test_mkdir_returns_without_waiting_for_scan(client, monkeypatch):
    def slow_scan(*_args, **_kwargs):
        time.sleep(2)

    monkeypatch.setattr("app.services.scan_runner.run_scan", slow_scan)
    started = time.perf_counter()
    res = client.post("/api/nodes/mkdir", json={"name": "fast-folder"})
    assert res.status_code == 200
    assert time.perf_counter() - started < 1


def test_mkdir_node_survives_hot_scan(client):
    from app.services.scan_runner import run_scan

    created = client.post("/api/nodes/mkdir", json={"name": "keep-empty"}).json()
    for thread in threading.enumerate():
        if thread.name == "scan-mkdir":
            thread.join(timeout=5)
    job = run_scan(source="test", changed_paths=[created["path"]])
    assert job is not None
    assert job.removed == 0
    assert client.get(f"/api/nodes/{created['id']}").status_code == 200
