"""在画廊根目录下创建文件夹并写入节点索引。"""

import logging
import re
import time

from sqlalchemy.orm import Session

from app import constants
from app.config import Settings
from app.db.models import Node
from app.services.node_admin import sync_node_search_index
from app.services.scan_runner import schedule_scan
from app.utils.paths import is_archive_file

logger = logging.getLogger(__name__)


def _safe_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name.strip())
    cleaned = cleaned.strip(". ")
    return cleaned[:120]


def _resolve_parent_id(db: Session, path: str) -> int | None:
    if "/" not in path:
        return None
    parent_path = path.rsplit("/", 1)[0]
    parent = db.query(Node).filter(Node.path == parent_path).one_or_none()
    return parent.id if parent else None


def _sync_parent_dir(db: Session, settings: Settings, parent: Node) -> None:
    """按磁盘刷新父目录的子项数量和 mtime，避免等全库扫描才更新计数。"""
    directory = (settings.gallery_root / parent.path).resolve()
    entries = list(directory.iterdir())
    parent.subdir_count = sum(1 for entry in entries if entry.is_dir())
    parent.archive_count = sum(1 for entry in entries if entry.is_file() and is_archive_file(entry.name))
    parent.dir_mtime = directory.stat().st_mtime
    parent.updated_at = time.time()
    db.commit()


def _upsert_container_node(db: Session, settings: Settings, rel: str, name: str) -> Node:
    node = db.query(Node).filter(Node.path == rel).one_or_none()
    if node is not None:
        return node
    dest = (settings.gallery_root / rel).resolve()
    mtime = dest.stat().st_mtime
    node = Node(
        name=name,
        path=rel,
        parent_id=_resolve_parent_id(db, rel),
        node_type=constants.CONTAINER,
        source_type=constants.SOURCE_FOLDER,
        image_count=0,
        subdir_count=0,
        archive_count=0,
        cover_rel_path=None,
        dir_mtime=mtime,
        created_at=time.time(),
        updated_at=time.time(),
    )
    db.add(node)
    db.flush()
    sync_node_search_index(db, node)
    db.commit()
    db.refresh(node)
    return node


def mkdir_node(db: Session, settings: Settings, parent_id: int | None, name: str) -> tuple[Node, str]:
    """创建文件夹并写入节点。请求内只做这一步，全库扫描放到后台。"""
    folder = _safe_name(name)
    if not folder:
        raise ValueError("invalid folder name")

    parent_path = ""
    if parent_id is not None:
        parent = db.get(Node, parent_id)
        if parent is None:
            raise ValueError("parent not found")
        if parent.source_type == "zip":
            raise ValueError("cannot mkdir inside archive")
        parent_path = parent.path

    rel = f"{parent_path}/{folder}" if parent_path else folder
    rel = rel.replace("\\", "/")
    dest = (settings.gallery_root / rel).resolve()
    root = settings.gallery_root.resolve()
    if not str(dest).startswith(str(root)):
        raise ValueError("path escapes gallery root")

    if dest.exists() and not dest.is_dir():
        raise ValueError("path already exists")

    inserted = db.query(Node.id).filter(Node.path == rel).first() is None
    if not dest.exists():
        dest.mkdir(parents=False, exist_ok=False)
    node = _upsert_container_node(db, settings, rel, folder)
    if inserted and parent_id is not None:
        parent = db.get(Node, parent_id)
        if parent is not None:
            _sync_parent_dir(db, settings, parent)
    if inserted:
        # 节点已经可查。扫描只补父级统计，不能挡住这次请求。
        schedule_scan(source="mkdir", changed_paths=[rel])
    logger.info("mkdir done path=%s nodeId=%s inserted=%s", rel, node.id, inserted)
    return node, rel
