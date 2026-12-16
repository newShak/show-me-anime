"""搜索索引与查询（名称/路径/标签包含匹配）。"""

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.constants import ORDER_ASC, SORT_NAME
from app.db.models import Node, NodeTag
from app.services.display_name import shown_name
from app.services.node_sort import sort_nodes

TagSearchMode = str  # "or" | "and"


def sync_node_search(db: Session, node_id: int, title: str, path: str, tags: str = "") -> None:
    db.execute(text("DELETE FROM search_index WHERE node_id = :node_id"), {"node_id": node_id})
    db.execute(
        text(
            "INSERT INTO search_index (node_id, title, path, tags) "
            "VALUES (:node_id, :title, :path, :tags)"
        ),
        {"node_id": node_id, "title": title, "path": path, "tags": tags},
    )


def remove_node_search(db: Session, node_id: int) -> None:
    db.execute(text("DELETE FROM search_index WHERE node_id = :node_id"), {"node_id": node_id})


def extract_search_terms(raw: str) -> list[str]:
    """按空格拆分关键词，每个词在 title/path/tags 中任意包含即算命中（多词 AND）。"""
    return [part for part in raw.strip().split() if part]


def _like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _build_contains_where(terms: list[str]) -> tuple[str, dict[str, str]]:
    clauses: list[str] = []
    params: dict[str, str] = {}
    for i, term in enumerate(terms):
        key = f"t{i}"
        params[key] = _like_pattern(term)
        clauses.append(
            f"(title LIKE :{key} ESCAPE '\\' OR path LIKE :{key} ESCAPE '\\' "
            f"OR tags LIKE :{key} ESCAPE '\\')"
        )
    return " AND ".join(clauses), params


def search_nodes(db: Session, q: str, limit: int = 20, offset: int = 0) -> tuple[list[Node], int]:
    terms = extract_search_terms(q)
    if not terms:
        return [], 0

    where, params = _build_contains_where(terms)
    query_params = {**params, "limit": limit, "offset": offset}

    count_row = db.execute(
        text(f"SELECT COUNT(*) FROM search_index WHERE {where}"),
        params,
    ).scalar_one()

    rows = db.execute(
        text(
            f"""
            SELECT node_id FROM search_index
            WHERE {where}
            ORDER BY CASE WHEN title LIKE :t0 ESCAPE '\\' THEN 0 ELSE 1 END, title
            LIMIT :limit OFFSET :offset
            """
        ),
        query_params,
    ).fetchall()

    ids = [row[0] for row in rows]
    if not ids:
        return [], count_row

    nodes = db.query(Node).filter(Node.id.in_(ids)).all()
    order = {node_id: idx for idx, node_id in enumerate(ids)}
    nodes.sort(key=lambda n: order[n.id])
    return nodes, count_row


def _text_match_ids(db: Session, q: str) -> set[int]:
    terms = extract_search_terms(q)
    if not terms:
        return set()
    where, params = _build_contains_where(terms)
    rows = db.execute(text(f"SELECT node_id FROM search_index WHERE {where}"), params).fetchall()
    return {row[0] for row in rows}


def _tag_match_ids(db: Session, tag_ids: list[int], mode: TagSearchMode = "or") -> set[int]:
    if not tag_ids:
        return set()
    if mode == "and" and len(tag_ids) > 1:
        rows = (
            db.query(NodeTag.node_id)
            .filter(NodeTag.tag_id.in_(tag_ids))
            .group_by(NodeTag.node_id)
            .having(func.count(func.distinct(NodeTag.tag_id)) == len(tag_ids))
            .all()
        )
        return {row[0] for row in rows}
    rows = (
        db.query(NodeTag.node_id)
        .filter(NodeTag.tag_id.in_(tag_ids))
        .distinct()
        .all()
    )
    return {row[0] for row in rows}


def search_nodes_by_tags(
    db: Session,
    tag_ids: list[int],
    limit: int = 20,
    offset: int = 0,
    mode: TagSearchMode = "or",
) -> tuple[list[Node], int]:
    """按标签搜索，mode 为 or（任一）或 and（全部）。"""
    ids = _tag_match_ids(db, tag_ids, mode)
    if not ids:
        return [], 0
    total = len(ids)
    nodes = (
        db.query(Node)
        .filter(Node.id.in_(ids))
        .order_by(Node.name)
        .offset(offset)
        .limit(limit)
        .all()
    )
    return nodes, total


def _order_title_matches(nodes: list[Node], query: str) -> list[Node]:
    """只保留名称包含全部关键词的节点。完全相同的名称在前，其次路径更浅，再按名称。"""
    terms = [term.casefold() for term in extract_search_terms(query)]
    if not terms:
        return nodes
    exact = query.strip().casefold()
    ranked: list[tuple[int, int, str, Node]] = []
    for node in nodes:
        folder = node.name.casefold()
        shown = shown_name(node.name, node.display_name).casefold()
        if any(term not in folder and term not in shown for term in terms):
            continue
        ranked.append((0 if folder == exact or shown == exact else 1, node.path.count("/"), shown, node))
    ranked.sort(key=lambda item: (item[0], item[1], item[2]))
    return [item[3] for item in ranked]


def search_nodes_filtered(
    db: Session,
    q: str | None = None,
    tag_ids: list[int] | None = None,
    limit: int = 20,
    offset: int = 0,
    tag_mode: TagSearchMode = "or",
    node_types: list[str] | None = None,
    match: str | None = None,
    sort_by: str = SORT_NAME,
    sort_order: str = ORDER_ASC,
) -> tuple[list[Node], int]:
    """关键词与标签组合搜索；同时存在时为 AND，标签之间由 tag_mode 决定。

    node_types 在分页前过滤，避免相册占满限额后目录被挤掉。
    match 为 title 时，分页前只保留名称命中，避免子路径占满第一页。
    其余结果按名称或目录修改时间排序后再分页。
    """
    ids: set[int] | None = None
    if q and q.strip():
        text_ids = _text_match_ids(db, q.strip())
        ids = text_ids
    if tag_ids:
        tag_node_ids = _tag_match_ids(db, tag_ids, tag_mode)
        ids = tag_node_ids if ids is None else ids & tag_node_ids
    if ids is None:
        return [], 0
    if not ids:
        return [], 0

    query = db.query(Node).filter(Node.id.in_(ids))
    if node_types:
        query = query.filter(Node.node_type.in_(node_types))
    ordered = query.order_by(Node.name).all()
    if match == "title" and q and q.strip():
        ordered = _order_title_matches(ordered, q)
    else:
        ordered = sort_nodes(ordered, sort_by, sort_order)
    total = len(ordered)
    page = ordered[offset : offset + limit]
    return page, total
