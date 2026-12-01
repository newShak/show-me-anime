"""按文字为未分组相册提出合集建议，并在确认后写入。"""

import json
import logging
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.constants import ALBUM, BOTH
from app.db.models import Collection, CollectionChapter, Node, NodeTag, Tag
from app.services import collection as collection_service
from app.services.ai_chat import AiChatError, parse_reply
from app.utils.natural_sort import natural_sort_key

logger = logging.getLogger(__name__)
SUGGEST_TIMEOUT = 180

_SYSTEM = (
    "你只返回一个 JSON 对象，不要解释。"
    '格式为 {"assign":[{"collection_id":1,"node_ids":[2]}],"create":[{"name":"名称","node_ids":[3,4]}]}。'
    "只使用给定的相册 id 和合集 id。同一相册只出现一次。新建合集至少两本。没有把握的相册不要输出。"
    "按作品内容分组：必须是同一部作品或同一系列，名称、路径或标签里的系列名、章节号要能对上。"
    "可以是某作者的某一个系列。不要因为作者相同就把不同作品放进同一个合集。"
    "不要新建只以作者名命名的合集。已有合集若只是作者名，也不要加入仅作者相同、内容不同的相册。"
    "第一条用户消息是全部未分组相册。第二条用户消息是这次的合集和任务。"
)

_GATHER_RULE = (
    "这次只能把相册加入指定合集。create 必须是空数组。不要使用其他 collection_id。"
    "只加入和该合集已有章节属于同一系列的相册。作者相同但系列不同的不要加入。"
)


@dataclass(frozen=True)
class AlbumFact:
    """交给模型的一本未分组相册。"""

    id: int
    name: str
    path: str
    tags: str


@dataclass(frozen=True)
class ChapterFact:
    """搜集模式里，当前合集已有的一话。"""

    name: str
    path: str
    tags: str


@dataclass(frozen=True)
class CollectionFact:
    """已有合集的文字样本。"""

    id: int
    name: str
    sample_names: tuple[str, ...]
    chapters: tuple[ChapterFact, ...]


def _tag_text(db: Session, node_ids: list[int]) -> dict[int, str]:
    if not node_ids:
        return {}
    rows = (
        db.query(NodeTag.node_id, Tag.name)
        .join(Tag, Tag.id == NodeTag.tag_id)
        .filter(NodeTag.node_id.in_(node_ids))
        .all()
    )
    grouped: dict[int, list[str]] = {}
    for node_id, name in rows:
        grouped.setdefault(node_id, []).append(name)
    return {node_id: ",".join(sorted(names)) for node_id, names in grouped.items()}


def list_unassigned(db: Session) -> list[AlbumFact]:
    """还没有任何合集的相册，按名称自然序再按路径排序。"""
    assigned = {row[0] for row in db.query(CollectionChapter.node_id).distinct()}
    rows = [row for row in db.query(Node).filter(Node.node_type.in_((ALBUM, BOTH))).all() if row.id not in assigned]
    rows.sort(key=lambda row: (natural_sort_key(row.name), row.path))
    tags = _tag_text(db, [row.id for row in rows])
    return [AlbumFact(row.id, row.name, row.path, tags.get(row.id, "")) for row in rows]


def list_collection_facts(db: Session, mode: str, collection_id: int | None) -> list[CollectionFact]:
    """整理模式带全部合集的前 5 话名称；搜集模式只带当前合集的全部章节。"""
    query = db.query(Collection)
    if mode == "gather":
        query = query.filter(Collection.id == collection_id)
    facts = []
    for row in query.order_by(Collection.id).all():
        chapters = collection_service._chapters(db, row.id)
        nodes = collection_service._nodes_by_id(db, [chapter.node_id for chapter in chapters])
        ordered = [nodes[chapter.node_id] for chapter in chapters if chapter.node_id in nodes]
        tags = _tag_text(db, [node.id for node in ordered])
        names = tuple(node.name for node in ordered)
        sample = names[:5] if mode == "organize" else names
        full = tuple() if mode == "organize" else tuple(
            ChapterFact(node.name, node.path, tags.get(node.id, "")) for node in ordered
        )
        facts.append(CollectionFact(row.id, row.name, sample, full))
    return facts


def _ints(values) -> list[int]:
    if not isinstance(values, list):
        return []
    return [item for item in values if isinstance(item, int) and not isinstance(item, bool)]


def _dump(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def build_messages(mode: str, albums: list[AlbumFact], facts: list[CollectionFact], collection_id: int | None) -> list[dict]:
    """系统说明和相册列表保持稳定前缀，本次任务放在最后一条。"""
    if mode == "organize":
        collection_payload = [{"id": item.id, "name": item.name, "sample_names": list(item.sample_names)} for item in facts]
        task: dict = {"collections": collection_payload}
    else:
        collection_payload = [
            {
                "id": item.id,
                "name": item.name,
                "chapters": [{"name": chapter.name, "path": chapter.path, "tags": chapter.tags} for chapter in item.chapters],
            }
            for item in facts
        ]
        task = {"collection_id": collection_id, "rule": _GATHER_RULE, "collections": collection_payload}
    album_payload = {
        "albums": [
            {"id": album.id, "name": album.name, "path": album.path, "tags": album.tags}
            for album in sorted(albums, key=lambda album: album.id)
        ]
    }
    return [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": _dump(album_payload)},
        {"role": "user", "content": _dump(task)},
    ]


def merge_replies(
    batches: list[tuple[list[int], dict]],
    albums_by_id: dict[int, AlbumFact],
    collections: list[CollectionFact],
    *,
    mode: str,
    collection_id: int | None,
) -> list[dict]:
    """按批次顺序合并。同一相册只保留第一次，不足两本的新建组丢掉。"""
    allowed = {item.id: item.name for item in collections}
    used: set[int] = set()
    groups = []
    for candidate_ids, reply in batches:
        batch_ids = set(candidate_ids)

        def take(raw_ids: list) -> list[AlbumFact]:
            picked = []
            for node_id in _ints(raw_ids):
                if node_id not in batch_ids or node_id in used or node_id not in albums_by_id:
                    continue
                used.add(node_id)
                picked.append(albums_by_id[node_id])
            return picked

        for item in reply.get("assign") or []:
            if not isinstance(item, dict):
                continue
            target = item.get("collection_id")
            if isinstance(target, bool) or not isinstance(target, int) or target not in allowed:
                continue
            if mode == "gather" and target != collection_id:
                continue
            picked = take(item.get("node_ids"))
            if not picked:
                continue
            groups.append({
                "kind": "assign",
                "collection_id": target,
                "name": allowed[target],
                "albums": [{"node_id": album.id, "name": album.name, "path": album.path} for album in picked],
            })
        if mode == "gather":
            continue
        for item in reply.get("create") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()[:200]
            if not name:
                continue
            picked = take(item.get("node_ids"))
            if len(picked) < 2:
                continue
            groups.append({
                "kind": "create",
                "collection_id": None,
                "name": name,
                "albums": [{"node_id": album.id, "name": album.name, "path": album.path} for album in picked],
            })
    return groups


def suggest_collections(db: Session, mode: str, collection_id: int | None, complete) -> list[dict]:
    """一次把全部未分组相册交给模型。没有候选时不调用模型。"""
    if mode not in ("organize", "gather"):
        raise ValueError("mode 无效")
    if mode == "gather":
        if collection_id is None:
            raise ValueError("缺少合集")
        collection_service.get_collection_detail(db, collection_id)
    albums = list_unassigned(db)
    facts = list_collection_facts(db, mode, collection_id)
    logger.info("suggest start mode=%s collection_id=%s candidates=%s", mode, collection_id, len(albums))
    if not albums:
        logger.info("suggest done mode=%s collection_id=%s groups=%s result=%s", mode, collection_id, 0, "SUCCESS")
        return []
    try:
        parsed = parse_reply(complete(build_messages(mode, albums, facts, collection_id)))
    except AiChatError:
        raise
    except Exception as exc:
        raise AiChatError("模型请求失败") from exc
    groups = merge_replies(
        [([album.id for album in albums], parsed)],
        {album.id: album for album in albums},
        facts,
        mode=mode,
        collection_id=collection_id,
    )
    logger.info("suggest done mode=%s collection_id=%s groups=%s result=%s", mode, collection_id, len(groups), "SUCCESS")
    return groups


def _finish(written: int, added: int, skipped: int, stopped: bool, missing: bool) -> dict:
    parts = []
    if stopped:
        parts.append("添加章节失败，已停止后续分组")
    if missing:
        parts.append("有合集不存在，已跳过")
    if skipped:
        parts.append(f"已跳过 {skipped} 本")
    return {
        "written_groups": written,
        "added": added,
        "skipped": skipped,
        "stopped": stopped,
        "message": "；".join(parts),
    }


def _fresh_ids(db: Session, node_ids: list[int], taken: set[int]) -> tuple[list[int], int]:
    assigned = {row[0] for row in db.query(CollectionChapter.node_id).all()}
    fresh = []
    skipped = 0
    for node_id in node_ids:
        if not isinstance(node_id, int) or isinstance(node_id, bool):
            continue
        node = db.get(Node, node_id)
        if node is None or node.node_type not in (ALBUM, BOTH):
            continue
        if node_id in assigned or node_id in taken:
            skipped += 1
            continue
        fresh.append(node_id)
    return fresh, skipped


def apply_suggestion(db: Session, groups: list[dict]) -> dict:
    """按顺序写入。已进合集的跳过，新建不足两本不创建。"""
    written = added = skipped = 0
    taken: set[int] = set()
    missing = False
    for group in groups:
        kind = group.get("kind")
        fresh, dropped = _fresh_ids(db, group.get("node_ids") or [], taken)
        if kind == "assign":
            target = group.get("collection_id")
            if db.get(Collection, target) is None:
                missing = True
                continue
            skipped += dropped
            if not fresh:
                continue
            before = {row.node_id for row in collection_service._chapters(db, target)}
            result = collection_service.add_collection_chapters(db, target, fresh)
            taken.update({item.node_id for item in result.chapters} - before)
            added += result.added
            written += 1
            continue
        if kind != "create":
            continue
        skipped += dropped
        if len(fresh) < 2:
            skipped += len(fresh)
            continue
        created = collection_service.create_collection(db, str(group.get("name") or ""))
        try:
            before = {row.node_id for row in collection_service._chapters(db, created.id)}
            result = collection_service.add_collection_chapters(db, created.id, fresh)
        except Exception as exc:
            logger.error("apply add chapters failed collection_id=%s error=%s", created.id, type(exc).__name__)
            db.rollback()
            collection_service.delete_collection(db, created.id)
            logger.info(
                "apply suggestion written_groups=%s added=%s skipped=%s stopped=%s result=%s",
                written, added, skipped, True, "FAIL",
            )
            return _finish(written, added, skipped, True, missing)
        taken.update({item.node_id for item in result.chapters} - before)
        added += result.added
        written += 1
    logger.info(
        "apply suggestion written_groups=%s added=%s skipped=%s stopped=%s result=%s",
        written, added, skipped, False, "SUCCESS",
    )
    return _finish(written, added, skipped, False, missing)
