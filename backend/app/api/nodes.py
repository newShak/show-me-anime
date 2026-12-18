"""节点与相册 API。"""

import logging
import mimetypes
import time
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app import constants
from app.constants import ORDER_ASC, SORT_NAME
from app.config import Settings, get_settings
from app.db.models import Node, ReadProgress
from app.db.session import get_db
from app.schemas.node import (
    CoverCandidate,
    CoverCandidateListResponse,
    ImageItem,
    ImageListResponse,
    NodeBatchDelete,
    NodeBatchDeleteResponse,
    NodeMkdir,
    NodeMkdirResponse,
    NodeMove,
    NodeMoveResponse,
    NodeResponse,
    NodeUpdate,
    RecentNodesResponse,
    SeriesMarkChildren,
    SeriesMarkResult,
    SeriesMarkUpdate,
    SeriesSuggestion,
    SeriesSuggestionCover,
    SeriesSuggestionList,
)
from app.schemas.progress import ProgressResponse, ProgressUpdate
from app.services.album_reader import AlbumReader, get_album_reader
from app.services.display_name import normalize_display_name
from app.services.cover_candidates import (
    candidate_values,
    inherit_container_cover,
    list_cover_candidates,
)
from app.services.media import ImageSource, resolve_cover_source, resolve_image_source
from app.services.node_admin import sync_node_search_index
from app.services.node_delete import delete_nodes
from app.services.node_mkdir import mkdir_node
from app.services.node_move import move_nodes
from app.services.node_sort import SORT_FIELDS, SORT_ORDERS, sort_nodes
from app.services.memory import release_heap
from app.services.series_mark import (
    apply_series_marks,
    mark_series_children,
    suggest_series,
)
from app.services.thumbnail import get_or_create_thumbnail, get_or_create_thumbnail_bytes

logger = logging.getLogger(__name__)

router = APIRouter(tags=["nodes"])


def _image_response(source: ImageSource) -> FileResponse | Response:
    media_type = mimetypes.guess_type(source.filename)[0] or "application/octet-stream"
    cache = {"Cache-Control": "private, max-age=3600, must-revalidate"}
    if source.data is not None:
        headers = {**cache, "ETag": f'W/"{source.mtime}-{len(source.data)}"'}
        return Response(content=source.data, media_type=media_type, headers=headers)
    stat = source.path.stat()
    return FileResponse(
        source.path,
        media_type=media_type,
        filename=source.filename,
        stat_result=stat,
        headers=cache,
    )


def _thumb_path(node: Node, source: ImageSource, settings) -> Path:
    if source.path is not None:
        return get_or_create_thumbnail(source.path, node.path, source.filename, settings)
    return get_or_create_thumbnail_bytes(
        source.data or b"",
        node.path,
        source.filename,
        source.mtime,
        settings,
    )


@router.get("/nodes", response_model=list[NodeResponse])
def list_nodes(
    parent_id: int | None = Query(default=None),
    sort_by: str = Query(default=SORT_NAME),
    sort_order: str = Query(default=ORDER_ASC),
    db: Session = Depends(get_db),
) -> list[Node]:
    if sort_by not in SORT_FIELDS:
        raise HTTPException(status_code=400, detail="invalid sort_by")
    if sort_order not in SORT_ORDERS:
        raise HTTPException(status_code=400, detail="invalid sort_order")

    query = db.query(Node)
    if parent_id is None:
        query = query.filter(Node.parent_id.is_(None))
    else:
        query = query.filter(Node.parent_id == parent_id)
    return sort_nodes(query.all(), sort_by, sort_order)


@router.get("/nodes/progress", response_model=list[ProgressResponse])
def list_nodes_progress(
    ids: str = Query(..., description="逗号分隔的 node id"),
    db: Session = Depends(get_db),
) -> list[ProgressResponse]:
    """批量读取相册阅读进度。"""
    node_ids = [int(part) for part in ids.split(",") if part.strip().isdigit()]
    if not node_ids:
        return []

    rows = db.query(ReadProgress).filter(ReadProgress.node_id.in_(node_ids)).all()
    row_map = {row.node_id: row for row in rows}
    return [
        ProgressResponse(
            node_id=nid,
            page_index=row_map[nid].page_index if nid in row_map else 0,
            updated_at=row_map[nid].updated_at if nid in row_map else None,
        )
        for nid in node_ids
    ]


def _parse_node_ids(raw: str) -> list[int]:
    return [int(part) for part in raw.split(",") if part.strip().isdigit()]


@router.get("/nodes/recent", response_model=RecentNodesResponse)
def recent_nodes(
    since: float | None = Query(default=None, description="入库时间下限（unix 秒）"),
    until: float | None = Query(default=None, description="入库时间上限（unix 秒）"),
    offset: int = Query(default=0, ge=0),
    limit: int | None = Query(default=None, ge=1, le=500),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RecentNodesResponse:
    """按入库时间返回最近添加的相册（不含纯文件夹）。"""
    if since is not None or until is not None:
        cap = limit if limit is not None else 500
    else:
        cap = limit if limit is not None else settings.recent_added_limit

    query = db.query(Node).filter(Node.node_type != constants.CONTAINER)
    if since is not None:
        query = query.filter(Node.created_at >= since)
    if until is not None:
        query = query.filter(Node.created_at <= until)

    total = query.count()
    items = query.order_by(Node.created_at.desc()).offset(offset).limit(cap).all()
    return RecentNodesResponse(total=total, items=items)


@router.get("/nodes/batch", response_model=list[NodeResponse])
def batch_nodes(
    ids: str = Query(..., description="逗号分隔的 node id，按传入顺序返回"),
    db: Session = Depends(get_db),
) -> list[Node]:
    node_ids = _parse_node_ids(ids)
    if not node_ids:
        return []
    nodes = db.query(Node).filter(Node.id.in_(node_ids)).all()
    order = {node_id: idx for idx, node_id in enumerate(node_ids)}
    nodes.sort(key=lambda n: order.get(n.id, len(node_ids)))
    return nodes


@router.get("/nodes/series-suggestions", response_model=SeriesSuggestionList)
def series_suggestions(db: Session = Depends(get_db)) -> SeriesSuggestionList:
    """用规则列出还没打标、看起来像系列的文件夹。"""
    items = [
        SeriesSuggestion(
            node_id=item.node_id,
            name=item.name,
            display_name=item.display_name,
            path=item.path,
            chapter_count=item.chapter_count,
            chapter_names=list(item.chapter_names),
            covers=[
                SeriesSuggestionCover(
                    node_id=cover.node_id,
                    name=cover.name,
                    cover_rel_path=cover.cover_rel_path,
                )
                for cover in item.covers
            ],
        )
        for item in suggest_series(db)
    ]
    return SeriesSuggestionList(items=items)


@router.post("/nodes/series-marks", response_model=SeriesMarkResult)
def update_series_marks(body: SeriesMarkUpdate, db: Session = Depends(get_db)) -> SeriesMarkResult:
    """确认把选中的文件夹标为系列、不是系列，或清除标记。"""
    try:
        updated, skipped = apply_series_marks(db, body.ids, body.mark)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SeriesMarkResult(updated=updated, skipped=skipped)


@router.post("/nodes/series-marks/children", response_model=SeriesMarkResult)
def update_series_mark_children(body: SeriesMarkChildren, db: Session = Depends(get_db)) -> SeriesMarkResult:
    """把某个目录的直接子文件夹标为系列。"""
    try:
        updated = mark_series_children(db, body.parent_id, body.mark)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SeriesMarkResult(updated=updated, skipped=0)


@router.get("/nodes/{node_id}/ancestors", response_model=list[NodeResponse])
def node_ancestors(node_id: int, db: Session = Depends(get_db)) -> list[Node]:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    chain: list[Node] = []
    cur = node
    while cur.parent_id is not None:
        parent = db.get(Node, cur.parent_id)
        if parent is None:
            break
        chain.insert(0, parent)
        cur = parent
    return chain


@router.get("/nodes/{node_id}", response_model=NodeResponse)
def get_node(node_id: int, db: Session = Depends(get_db)) -> Node:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    return node


@router.patch("/nodes/{node_id}", response_model=NodeResponse)
def update_node(
    node_id: int,
    body: NodeUpdate,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
) -> Node:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")

    data = body.model_dump(exclude_unset=True)
    if not data:
        return node

    if "node_type" in data:
        allowed = {constants.CONTAINER, constants.ALBUM, constants.BOTH}
        if data["node_type"] not in allowed:
            raise HTTPException(status_code=400, detail="invalid node_type")
        node.node_type = data["node_type"]

    if "display_name" in data:
        try:
            node.display_name = normalize_display_name(data["display_name"], node.name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid display_name") from exc
        logger.info(
            "update node display name, nodeId=%s, result=%s",
            node.id,
            "cleared" if node.display_name is None else "set",
        )

    settings = get_settings()

    if data.get("cover_manual") is False and "cover_index" not in data and "cover_rel_path" not in data:
        node.cover_manual = False
        node.cover_rel_path = None
        if node.node_type == constants.CONTAINER and node.image_count == 0:
            node.cover_rel_path = inherit_container_cover(db, node)

    if "cover_index" in data:
        names = reader.list_images(db, node)
        idx = data["cover_index"]
        if idx >= len(names):
            raise HTTPException(status_code=400, detail="cover_index out of range")
        node.cover_rel_path = names[idx]
        node.cover_manual = True
    elif "cover_rel_path" in data:
        cover = data["cover_rel_path"]
        if cover is None:
            node.cover_rel_path = None
            if data.get("cover_manual") is False:
                node.cover_manual = False
                if node.node_type == constants.CONTAINER and node.image_count == 0:
                    node.cover_rel_path = inherit_container_cover(db, node)
        else:
            allowed = candidate_values(db, node)
            if node.image_count > 0 and node.node_type != constants.CONTAINER:
                names = reader.list_images(db, node)
                allowed = allowed | set(names)
            if cover not in allowed:
                raise HTTPException(status_code=400, detail="invalid cover_rel_path")
            node.cover_rel_path = cover
            node.cover_manual = True
            try:
                resolve_cover_source(node, db, reader, settings)
            except HTTPException as exc:
                raise HTTPException(status_code=400, detail="cover not found") from exc
    elif data.get("cover_manual") is True:
        node.cover_manual = True

    node.updated_at = time.time()
    db.commit()
    db.refresh(node)
    sync_node_search_index(db, node)
    db.commit()
    return node


@router.post("/nodes/batch-delete", response_model=NodeBatchDeleteResponse)
def batch_delete_nodes(
    body: NodeBatchDelete,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
) -> NodeBatchDeleteResponse:
    deleted, errors = delete_nodes(db, body.ids)
    reader.invalidate()
    return NodeBatchDeleteResponse(deleted=deleted, errors=errors)


@router.post("/nodes/move", response_model=NodeMoveResponse)
def batch_move_nodes(
    body: NodeMove,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
) -> NodeMoveResponse:
    moved, errors = move_nodes(db, body.ids, body.target_parent_id)
    reader.invalidate()
    return NodeMoveResponse(moved=moved, errors=errors)


@router.post("/nodes/mkdir", response_model=NodeMkdirResponse)
def create_node_dir(
    body: NodeMkdir,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
    settings: Settings = Depends(get_settings),
) -> NodeMkdirResponse:
    try:
        node, _path = mkdir_node(db, settings, body.parent_id, body.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    reader.invalidate()
    return NodeMkdirResponse(id=node.id, path=node.path, name=node.name)


@router.get("/nodes/{node_id}/cover/candidates", response_model=CoverCandidateListResponse)
def list_node_cover_candidates(node_id: int, db: Session = Depends(get_db)) -> CoverCandidateListResponse:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    if node.node_type == constants.ALBUM:
        raise HTTPException(status_code=400, detail="album node uses local images for cover")
    items = [CoverCandidate(**item) for item in list_cover_candidates(db, node)]
    return CoverCandidateListResponse(node_id=node.id, items=items)


@router.get("/nodes/{node_id}/images", response_model=ImageListResponse)
def list_node_images(
    node_id: int,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
) -> ImageListResponse:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    if node.node_type == "container":
        raise HTTPException(status_code=400, detail="container node has no images")

    names = reader.list_images(db, node)
    return ImageListResponse(
        node_id=node.id,
        total=len(names),
        items=[ImageItem(index=i, filename=name) for i, name in enumerate(names)],
    )


@router.get("/nodes/{node_id}/images/{index}/file", response_model=None)
def get_image_file(
    node_id: int,
    index: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
):
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    source = resolve_image_source(node, index, db, reader)
    if source.data is not None:
        background_tasks.add_task(release_heap)
    return _image_response(source)


@router.get("/nodes/{node_id}/images/{index}/thumb")
def get_image_thumb(
    node_id: int,
    index: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
) -> FileResponse:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    settings = get_settings()
    source = resolve_image_source(node, index, db, reader, settings)
    held_archive = source.data is not None
    thumb_path = _thumb_path(node, source, settings)
    if held_archive:
        background_tasks.add_task(release_heap)
    return FileResponse(thumb_path, media_type="image/webp")


@router.get("/nodes/{node_id}/cover/thumb")
def get_cover_thumb(
    node_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
) -> FileResponse:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    settings = get_settings()
    source = resolve_cover_source(node, db, reader, settings)
    held_archive = source.data is not None
    thumb_path = _thumb_path(node, source, settings)
    if held_archive:
        background_tasks.add_task(release_heap)
    return FileResponse(thumb_path, media_type="image/webp")


@router.get("/nodes/{node_id}/progress", response_model=ProgressResponse)
def get_progress(node_id: int, db: Session = Depends(get_db)) -> ProgressResponse:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    row = db.get(ReadProgress, node_id)
    if row is None:
        return ProgressResponse(node_id=node_id, page_index=0, updated_at=None)
    return ProgressResponse(node_id=node_id, page_index=row.page_index, updated_at=row.updated_at)


@router.put("/nodes/{node_id}/progress", response_model=ProgressResponse)
def save_progress(
    node_id: int,
    body: ProgressUpdate,
    db: Session = Depends(get_db),
    reader: AlbumReader = Depends(get_album_reader),
) -> ProgressResponse:
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="node not found")
    if node.node_type == "container":
        raise HTTPException(status_code=400, detail="container node has no images")

    total = len(reader.list_images(db, node))
    if body.page_index >= total:
        raise HTTPException(status_code=400, detail="page_index out of range")

    row = db.get(ReadProgress, node_id)
    now = time.time()
    if row is None:
        row = ReadProgress(node_id=node_id, page_index=body.page_index, updated_at=now)
        db.add(row)
    else:
        row.page_index = body.page_index
        row.updated_at = now
    db.commit()
    db.refresh(row)
    return ProgressResponse(node_id=node_id, page_index=row.page_index, updated_at=row.updated_at)
