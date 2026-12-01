"""最近浏览与收藏业务逻辑。"""

import logging
import time

from sqlalchemy.orm import Session

from app import constants
from app.db.models import Favorite, Node, ReadProgress, RecentView

logger = logging.getLogger(__name__)


def touch_recent_view(db: Session, node_id: int) -> None:
    """只记录相册。容器和混合节点不写入最近浏览。"""
    node = db.get(Node, node_id)
    if node is None or node.node_type != constants.ALBUM:
        return
    row = db.get(RecentView, node_id)
    now = time.time()
    if row:
        row.viewed_at = now
    else:
        db.add(RecentView(node_id=node_id, viewed_at=now))


def purge_non_album_recent_views(db: Session) -> int:
    """删掉已经记下的非相册记录，避免占着最近浏览名额。"""
    ids = [
        row[0]
        for row in (
            db.query(RecentView.node_id)
            .join(Node, Node.id == RecentView.node_id)
            .filter(Node.node_type != constants.ALBUM)
            .all()
        )
    ]
    if not ids:
        return 0
    db.query(RecentView).filter(RecentView.node_id.in_(ids)).delete(synchronize_session=False)
    logger.info("purge non-album recent views, count=%s", len(ids))
    return len(ids)


def trim_recent_views(db: Session, limit: int) -> None:
    if limit < 1:
        return
    rows = db.query(RecentView.node_id).order_by(RecentView.viewed_at.desc()).all()
    if len(rows) <= limit:
        return
    stale = [row[0] for row in rows[limit:]]
    db.query(RecentView).filter(RecentView.node_id.in_(stale)).delete(synchronize_session=False)


def list_recent_entries(db: Session, limit: int) -> list[tuple[Node, float, int | None]]:
    """按浏览时间倒序返回节点、浏览时间、阅读页码（无进度时为 None）。"""
    rows = (
        db.query(RecentView, Node, ReadProgress.page_index)
        .join(Node, Node.id == RecentView.node_id)
        .filter(Node.node_type == constants.ALBUM)
        .outerjoin(ReadProgress, ReadProgress.node_id == Node.id)
        .order_by(RecentView.viewed_at.desc())
        .limit(limit)
        .all()
    )
    return [(node, viewed.viewed_at, page_index) for viewed, node, page_index in rows]


def clear_recent_views(db: Session) -> None:
    db.query(RecentView).delete(synchronize_session=False)


def toggle_favorite(db: Session, node_id: int) -> bool:
    row = db.get(Favorite, node_id)
    if row:
        db.delete(row)
        return False
    db.add(Favorite(node_id=node_id, created_at=time.time()))
    return True


def list_favorite_ids(db: Session) -> list[int]:
    rows = db.query(Favorite.node_id).order_by(Favorite.created_at.desc()).all()
    return [row[0] for row in rows]


def list_favorite_nodes(db: Session, offset: int = 0, limit: int = 20) -> tuple[list[Node], int]:
    total = db.query(Favorite).count()
    if total == 0:
        return [], 0
    rows = (
        db.query(Favorite, Node)
        .join(Node, Node.id == Favorite.node_id)
        .order_by(Favorite.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [node for _, node in rows], total


def clear_favorites(db: Session) -> None:
    db.query(Favorite).delete(synchronize_session=False)
