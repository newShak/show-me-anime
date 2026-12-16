"""虚拟合集。"""

import logging
import time

from sqlalchemy.orm import Session

from app import constants
from app.db.models import Collection, CollectionChapter, Node
from app.schemas.collection import ChapterAddResult, ChapterItem, CollectionDetail, CollectionSummary
from app.utils.natural_sort import natural_sort_key

logger = logging.getLogger(__name__)

NAME_MAX = 200


def normalize_name(name: str) -> str:
    """去掉首尾空白并限制长度。"""
    cleaned = name.strip()
    if not cleaned or len(cleaned) > NAME_MAX:
        raise ValueError("invalid name")
    return cleaned


def _get(db: Session, collection_id: int) -> Collection:
    row = db.get(Collection, collection_id)
    if row is None:
        raise LookupError("collection not found")
    return row


def _chapters(db: Session, collection_id: int) -> list[CollectionChapter]:
    return (
        db.query(CollectionChapter)
        .filter(CollectionChapter.collection_id == collection_id)
        .order_by(CollectionChapter.sort_order.asc(), CollectionChapter.node_id.asc())
        .all()
    )


def _nodes_by_id(db: Session, ids: list[int]) -> dict[int, Node]:
    if not ids:
        return {}
    rows = db.query(Node).filter(Node.id.in_(ids)).all()
    return {row.id: row for row in rows}


def _chapter_items(chapters: list[CollectionChapter], nodes: dict[int, Node]) -> list[ChapterItem]:
    items: list[ChapterItem] = []
    for chapter in chapters:
        node = nodes.get(chapter.node_id)
        if node is None:
            continue
        items.append(
            ChapterItem(
                node_id=node.id,
                name=node.name,
                display_name=node.display_name,
                image_count=node.image_count,
                cover_rel_path=node.cover_rel_path,
                sort_order=chapter.sort_order,
            )
        )
    return items


def _display_cover(collection: Collection, items: list[ChapterItem]) -> tuple[int | None, str | None]:
    member_ids = {item.node_id for item in items}
    if collection.cover_node_id in member_ids:
        chosen = next(item for item in items if item.node_id == collection.cover_node_id)
        return chosen.node_id, chosen.cover_rel_path
    if not items:
        return None, None
    first = min(items, key=lambda item: (item.sort_order, item.node_id))
    return first.node_id, first.cover_rel_path


def _detail(db: Session, collection: Collection) -> CollectionDetail:
    chapters = _chapters(db, collection.id)
    items = _chapter_items(chapters, _nodes_by_id(db, [row.node_id for row in chapters]))
    cover_id, cover_path = _display_cover(collection, items)
    member_ids = {item.node_id for item in items}
    choice = collection.cover_node_id if collection.cover_node_id in member_ids else None
    return CollectionDetail(
        id=collection.id,
        name=collection.name,
        chapter_count=len(items),
        image_count=sum(item.image_count for item in items),
        cover_node_id=cover_id,
        cover_rel_path=cover_path,
        updated_at=collection.updated_at,
        cover_choice_node_id=choice,
        chapters=items,
    )


def _summary(detail: CollectionDetail) -> CollectionSummary:
    return CollectionSummary(**detail.model_dump(exclude={"cover_choice_node_id", "chapters"}))


def list_collection_views(db: Session) -> list[CollectionSummary]:
    rows = db.query(Collection).order_by(Collection.updated_at.desc(), Collection.id.desc()).all()
    return [_summary(_detail(db, row)) for row in rows]


def get_collection_detail(db: Session, collection_id: int) -> CollectionDetail:
    return _detail(db, _get(db, collection_id))


def create_collection(db: Session, name: str) -> CollectionDetail:
    now = time.time()
    row = Collection(name=normalize_name(name), created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    db.refresh(row)
    logger.info("create collection id=%s result=%s", row.id, "SUCCESS")
    return _detail(db, row)


def _descendant_albums(db: Session, node: Node) -> list[Node]:
    prefix = f"{node.path}/"
    rows = db.query(Node).filter(Node.path.startswith(prefix)).all()
    albums = [row for row in rows if row.node_type in (constants.ALBUM, constants.BOTH)]
    return sorted(albums, key=lambda row: (natural_sort_key(row.name), row.path))


def _group_for(db: Session, node: Node) -> list[Node] | None:
    """返回这一选中节点展开出的章节。空容器返回 None。"""
    if node.node_type == constants.ALBUM:
        return [node]
    if node.node_type == constants.CONTAINER:
        albums = _descendant_albums(db, node)
        return albums or None
    if node.node_type == constants.BOTH:
        return [node, *_descendant_albums(db, node)]
    return None


def add_collection_chapters(db: Session, collection_id: int, node_ids: list[int]) -> ChapterAddResult:
    collection = _get(db, collection_id)
    existing = _chapters(db, collection.id)
    seen = {row.node_id for row in existing}
    max_order = max((row.sort_order for row in existing), default=-1)
    added = 0
    skipped = 0
    for node_id in node_ids:
        node = db.get(Node, node_id)
        if node is None:
            skipped += 1
            continue
        group = _group_for(db, node)
        if group is None:
            skipped += 1
            continue
        for item in group:
            if item.id in seen:
                skipped += 1
                continue
            seen.add(item.id)
            max_order += 1
            db.add(
                CollectionChapter(
                    collection_id=collection.id,
                    node_id=item.id,
                    sort_order=max_order,
                )
            )
            added += 1
    if added:
        collection.updated_at = time.time()
    db.commit()
    logger.info(
        "add collection chapters id=%s added=%s skipped=%s result=%s",
        collection.id,
        added,
        skipped,
        "SUCCESS",
    )
    detail = _detail(db, collection)
    return ChapterAddResult(added=added, skipped=skipped, chapters=detail.chapters)


def update_collection(
    db: Session,
    collection_id: int,
    *,
    name: str | None,
    cover_node_id: int | None,
    set_cover: bool,
) -> CollectionDetail:
    collection = _get(db, collection_id)
    if name is not None:
        collection.name = normalize_name(name)
    if set_cover:
        if cover_node_id is not None and not any(
            row.node_id == cover_node_id for row in _chapters(db, collection.id)
        ):
            raise ValueError("cover is not a chapter")
        collection.cover_node_id = cover_node_id
    collection.updated_at = time.time()
    db.commit()
    logger.info("update collection id=%s result=%s", collection.id, "SUCCESS")
    return _detail(db, collection)


def delete_collection(db: Session, collection_id: int) -> None:
    collection = _get(db, collection_id)
    db.query(CollectionChapter).filter(CollectionChapter.collection_id == collection.id).delete(
        synchronize_session=False
    )
    db.delete(collection)
    db.commit()
    logger.info("delete collection id=%s result=%s", collection_id, "SUCCESS")


def delete_all_collections(db: Session) -> int:
    """删除全部合集和章节关系，相册节点与磁盘文件保留。"""
    count = db.query(Collection).count()
    db.query(CollectionChapter).delete(synchronize_session=False)
    db.query(Collection).delete(synchronize_session=False)
    db.commit()
    logger.info("delete all collections, count=%s result=%s", count, "SUCCESS")
    return count


def remove_collection_chapter(db: Session, collection_id: int, node_id: int) -> CollectionDetail:
    collection = _get(db, collection_id)
    chapter = (
        db.query(CollectionChapter)
        .filter(
            CollectionChapter.collection_id == collection.id,
            CollectionChapter.node_id == node_id,
        )
        .one_or_none()
    )
    if chapter is None:
        raise LookupError("chapter not found")
    db.delete(chapter)
    if collection.cover_node_id == node_id:
        collection.cover_node_id = None
    collection.updated_at = time.time()
    db.commit()
    logger.info(
        "remove collection chapter id=%s nodeId=%s result=%s",
        collection.id,
        node_id,
        "SUCCESS",
    )
    return _detail(db, collection)


def reorder_collection_chapters(db: Session, collection_id: int, node_ids: list[int]) -> CollectionDetail:
    collection = _get(db, collection_id)
    chapters = _chapters(db, collection.id)
    current = {row.node_id for row in chapters}
    if set(node_ids) != current or len(node_ids) != len(current):
        raise ValueError("invalid order")
    by_id = {row.node_id: row for row in chapters}
    for index, node_id in enumerate(node_ids):
        by_id[node_id].sort_order = index
    collection.updated_at = time.time()
    db.commit()
    logger.info("reorder collection id=%s count=%s result=%s", collection.id, len(node_ids), "SUCCESS")
    return _detail(db, collection)
