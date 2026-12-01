"""AI 整理合集。"""

import json

from PIL import Image

from app.services import collection as collection_service
from app.services.ai_chat import AiChatError, chat_payload, chat_url, parse_reply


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


def _configure(client):
    assert client.put(
        "/api/settings",
        json={"ai_base_url": "https://api.deepseek.com", "ai_api_key": "sk-test", "ai_model": "deepseek-flash"},
    ).status_code == 200


def test_prompt_requires_series_not_author_only():
    from app.services.ai_collections import AlbumFact, build_messages

    album = AlbumFact(1, "示例", "a/b", "作者甲")
    organize = build_messages("organize", [album], [], None)
    assert "同一系列" in organize[0]["content"]
    assert "不要因为作者相同" in organize[0]["content"]
    gather = build_messages("gather", [album], [], 3)
    assert gather[0]["content"] == organize[0]["content"]
    assert gather[1]["content"] == organize[1]["content"]
    assert "系列不同的不要加入" in gather[2]["content"]
    assert "系列不同的不要加入" not in gather[0]["content"]


def test_ai_settings_roundtrip(client):
    saved = client.put(
        "/api/settings",
        json={
            "ai_base_url": "https://api.deepseek.com",
            "ai_api_key": "sk-test",
            "ai_model": "deepseek-flash",
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["ai_base_url"] == "https://api.deepseek.com"
    assert body["ai_api_key"] == "sk-test"
    assert body["ai_model"] == "deepseek-flash"
    again = client.get("/api/settings")
    assert again.json()["ai_model"] == "deepseek-flash"


def test_chat_url_appends_completions():
    assert chat_url(" https://api.deepseek.com/ ") == "https://api.deepseek.com/chat/completions"
    assert chat_url("https://example.com/v1/chat/completions") == "https://example.com/v1/chat/completions"


def test_deepseek_disables_thinking():
    body = chat_payload("deepseek-flash", "https://api.deepseek.com", [{"role": "user", "content": "ping"}])
    assert body["temperature"] == 0
    assert body["stream"] is False
    assert body["thinking"] == {"type": "disabled"}
    other = chat_payload("m", "https://example.com", [])
    assert "thinking" not in other


def test_parse_reply_strips_fence_and_rejects_shape():
    data = parse_reply('```json\n{"assign": [], "create": [{"name": "A", "node_ids": [1, 2]}]}\n```')
    assert data["create"][0]["name"] == "A"
    try:
        parse_reply('{"assign": []}')
    except AiChatError:
        return
    raise AssertionError("缺少 create 时应失败")


def test_ai_test_uses_form_and_does_not_save(client, monkeypatch):
    def fake(base_url, api_key, model, messages, timeout):
        assert base_url == "https://api.deepseek.com"
        assert api_key == "sk-test"
        assert model == "deepseek-flash"
        assert timeout == 30
        assert messages[-1]["content"] == "ping"
        return "pong"

    monkeypatch.setattr("app.api.ai.complete_chat", fake)
    res = client.post(
        "/api/ai/test",
        json={"ai_base_url": "https://api.deepseek.com", "ai_api_key": "sk-test", "ai_model": "deepseek-flash"},
    )
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert client.get("/api/settings").json()["ai_api_key"] == ""


def test_ai_test_blank_is_400(client):
    res = client.post("/api/ai/test", json={"ai_base_url": "  ", "ai_api_key": "k", "ai_model": "m"})
    assert res.status_code == 400


def test_suggest_filters_and_drops_short_create(client, gallery, monkeypatch):
    nodes = _scan(client, gallery)
    created = _create(client, "已有")
    client.post(f"/api/collections/{created['id']}/chapters", json={"node_ids": [nodes["solo"]["id"]]})
    _configure(client)
    captured = {}

    def fake(base_url, api_key, model, messages, timeout):
        captured["messages"] = messages
        captured["timeout"] = timeout
        solo = nodes["solo"]["id"]
        ch1 = nodes["series/nested/ch1"]["id"]
        ch2 = nodes["series/ch2"]["id"]
        return (
            '{"assign": [{"collection_id": %s, "node_ids": [%s, %s]}],'
            '"create": [{"name": " 太短 ", "node_ids": [%s]}]}'
        ) % (created["id"], ch2, solo, ch1)

    monkeypatch.setattr("app.api.collections.complete_chat", fake)
    res = client.post("/api/collections/suggest", json={"mode": "organize"})
    assert res.status_code == 200
    groups = res.json()["groups"]
    assert captured["timeout"] == 180
    sent = json.loads(captured["messages"][1]["content"])
    sent_ids = {item["id"] for item in sent["albums"]}
    assert nodes["solo"]["id"] not in sent_ids
    assert nodes["series"]["id"] not in sent_ids
    assert nodes["series/ch2"]["id"] in sent_ids
    assert len(groups) == 1
    assert groups[0]["kind"] == "assign"
    assert [item["node_id"] for item in groups[0]["albums"]] == [nodes["series/ch2"]["id"]]
    assert groups[0]["name"] == "已有"


def test_suggest_empty_does_not_call_model(client, monkeypatch):
    _configure(client)
    called = {"n": 0}

    def fake(*args, **kwargs):
        called["n"] += 1
        return '{"assign": [], "create": []}'

    monkeypatch.setattr("app.api.collections.complete_chat", fake)
    res = client.post("/api/collections/suggest", json={"mode": "organize"})
    assert res.status_code == 200
    assert res.json() == {"groups": []}
    assert called["n"] == 0


def test_suggest_requires_config(client):
    res = client.post("/api/collections/suggest", json={"mode": "organize"})
    assert res.status_code == 400
    assert res.json()["detail"] == "请先在 AI 配置中填写接口地址、密钥和模型"


def test_suggest_rejects_bad_mode(client):
    _configure(client)
    assert client.post("/api/collections/suggest", json={"mode": "nope"}).status_code == 400


def test_gather_drops_other_collections_and_creates(client, gallery, monkeypatch):
    nodes = _scan(client, gallery)
    current = _create(client, "当前")
    other = _create(client, "别的")
    _configure(client)
    ch1 = nodes["series/nested/ch1"]["id"]
    ch2 = nodes["series/ch2"]["id"]
    ch10 = nodes["series/ch10"]["id"]

    def fake(*args, **kwargs):
        return (
            '{"assign": [{"collection_id": %s, "node_ids": [%s]}, {"collection_id": %s, "node_ids": [%s]}],'
            '"create": [{"name": "新", "node_ids": [%s, %s]}]}'
        ) % (other["id"], ch1, current["id"], ch2, ch10, nodes["solo"]["id"])

    monkeypatch.setattr("app.api.collections.complete_chat", fake)
    res = client.post("/api/collections/suggest", json={"mode": "gather", "collection_id": current["id"]})
    assert res.status_code == 200
    groups = res.json()["groups"]
    assert len(groups) == 1
    assert groups[0]["collection_id"] == current["id"]
    assert [item["node_id"] for item in groups[0]["albums"]] == [ch2]


def test_duplicate_node_keeps_first_group(client, gallery, monkeypatch):
    nodes = _scan(client, gallery)
    created = _create(client, "已有")
    _configure(client)
    ch1 = nodes["series/nested/ch1"]["id"]
    ch2 = nodes["series/ch2"]["id"]
    ch10 = nodes["series/ch10"]["id"]

    def fake(*args, **kwargs):
        return (
            '{"assign": [{"collection_id": %s, "node_ids": [%s, "x", true]}],'
            '"create": [{"name": "两本", "node_ids": [%s, %s, %s]}]}'
        ) % (created["id"], ch1, ch1, ch2, ch10)

    monkeypatch.setattr("app.api.collections.complete_chat", fake)
    res = client.post("/api/collections/suggest", json={"mode": "organize"})
    groups = res.json()["groups"]
    assert [group["kind"] for group in groups] == ["assign", "create"]
    assert [item["node_id"] for item in groups[0]["albums"]] == [ch1]
    assert [item["node_id"] for item in groups[1]["albums"]] == [ch2, ch10]


def test_suggest_sends_all_unassigned_albums_once(client, gallery, monkeypatch):
    nodes = _scan(client, gallery)
    _configure(client)
    calls = {"n": 0}

    def fake(base_url, api_key, model, messages, timeout):
        calls["n"] += 1
        calls["ids"] = {item["id"] for item in json.loads(messages[1]["content"])["albums"]}
        return '{"assign": [], "create": []}'

    monkeypatch.setattr("app.api.collections.complete_chat", fake)
    res = client.post("/api/collections/suggest", json={"mode": "organize"})
    assert res.status_code == 200
    assert calls["n"] == 1
    expected = {node["id"] for node in nodes.values() if node["node_type"] in ("album", "both")}
    assert calls["ids"] == expected


def test_suggest_failure_returns_502(client, gallery, monkeypatch):
    _scan(client, gallery)
    _configure(client)

    def fake(*args, **kwargs):
        raise AiChatError("boom")

    monkeypatch.setattr("app.api.collections.complete_chat", fake)
    res = client.post("/api/collections/suggest", json={"mode": "organize"})
    assert res.status_code == 502
    assert res.json()["detail"] == "模型请求失败"


def test_apply_skips_album_that_joined_a_collection(client, gallery):
    nodes = _scan(client, gallery)
    target = _create(client, "目标")
    other = _create(client, "其他")
    ch1 = nodes["series/nested/ch1"]["id"]
    ch2 = nodes["series/ch2"]["id"]
    client.post(f"/api/collections/{other['id']}/chapters", json={"node_ids": [ch1]})
    res = client.post(
        "/api/collections/suggest/apply",
        json={"groups": [{"kind": "assign", "collection_id": target["id"], "name": "", "node_ids": [ch1, ch2]}]},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["added"] == 1
    assert body["skipped"] == 1
    assert body["written_groups"] == 1
    assert body["stopped"] is False
    detail = client.get(f"/api/collections/{target['id']}").json()
    assert [item["node_id"] for item in detail["chapters"]] == [ch2]


def test_apply_create_under_two_does_not_create(client, gallery):
    nodes = _scan(client, gallery)
    before = len(client.get("/api/collections").json())
    res = client.post(
        "/api/collections/suggest/apply",
        json={"groups": [{"kind": "create", "collection_id": None, "name": "一本", "node_ids": [nodes["solo"]["id"]]}]},
    )
    assert res.status_code == 200
    assert res.json()["written_groups"] == 0
    assert res.json()["skipped"] == 1
    assert len(client.get("/api/collections").json()) == before


def test_apply_create_failure_deletes_new_collection_and_stops(client, gallery, monkeypatch):
    nodes = _scan(client, gallery)
    existing = _create(client, "已成功")
    ch2 = nodes["series/ch2"]["id"]
    real_add = collection_service.add_collection_chapters

    def boom(db, collection_id, node_ids):
        if collection_id != existing["id"]:
            raise RuntimeError("add failed")
        return real_add(db, collection_id, node_ids)

    monkeypatch.setattr("app.services.ai_collections.collection_service.add_collection_chapters", boom)
    res = client.post(
        "/api/collections/suggest/apply",
        json={
            "groups": [
                {"kind": "assign", "collection_id": existing["id"], "node_ids": [nodes["series/ch10"]["id"]]},
                {"kind": "create", "name": "新系列", "node_ids": [ch2, nodes["mix"]["id"]]},
            ]
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["stopped"] is True
    assert body["written_groups"] == 1
    names = [item["name"] for item in client.get("/api/collections").json()]
    assert "新系列" not in names
    assert "已成功" in names
