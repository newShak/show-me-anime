"""搜索 API。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.constants import ALBUM, BOTH, CONTAINER, ORDER_ASC, SORT_NAME
from app.services.node_sort import SORT_FIELDS, SORT_ORDERS
from app.db.session import get_db
from app.schemas.node import NodeResponse
from app.schemas.search import SearchResponse
from app.services.search import search_nodes_filtered

_NODE_TYPES = {CONTAINER, ALBUM, BOTH}

router = APIRouter(prefix="/search", tags=["search"])


def _parse_tag_ids(raw: str | None) -> list[int]:
    if not raw:
        return []
    return [int(part) for part in raw.split(",") if part.strip().isdigit()]


def _parse_node_types(raw: str | None) -> list[str]:
    """解析逗号分隔的节点类型，只接受 container、album、both。"""
    if not raw:
        return []
    types = [part.strip() for part in raw.split(",") if part.strip()]
    if any(item not in _NODE_TYPES for item in types):
        raise HTTPException(status_code=400, detail="invalid node_types")
    return types


@router.get("", response_model=SearchResponse)
def search(
    q: str | None = Query(default=None),
    tags: str | None = Query(default=None, description="逗号分隔的标签 id"),
    tag_mode: str = Query(default="or", pattern="^(or|and)$", description="多标签关系：or 任一，and 全部"),
    node_types: str | None = Query(default=None, description="逗号分隔的节点类型：container,album,both"),
    match: str | None = Query(default=None, description="title 时只按节点名称匹配并排序"),
    sort_by: str = Query(default=SORT_NAME),
    sort_order: str = Query(default=ORDER_ASC),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SearchResponse:
    text = (q or "").strip()
    tag_ids = _parse_tag_ids(tags)
    types = _parse_node_types(node_types)
    if match not in (None, "title"):
        raise HTTPException(status_code=400, detail="invalid match")
    if sort_by not in SORT_FIELDS:
        raise HTTPException(status_code=400, detail="invalid sort_by")
    if sort_order not in SORT_ORDERS:
        raise HTTPException(status_code=400, detail="invalid sort_order")
    if not text and not tag_ids:
        raise HTTPException(status_code=400, detail="q or tags required")

    nodes, total = search_nodes_filtered(
        db,
        text or None,
        tag_ids or None,
        limit=limit,
        offset=offset,
        tag_mode=tag_mode,
        node_types=types or None,
        match=match,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    items = [NodeResponse.model_validate(node) for node in nodes]
    return SearchResponse(q=text, tag_ids=tag_ids, tag_mode=tag_mode, total=total, items=items)
