"""合集 API。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.collection import (
    ChapterAdd,
    ChapterAddResult,
    ChapterOrder,
    CollectionCreate,
    CollectionDetail,
    CollectionSummary,
    CollectionUpdate,
)
from app.services import collection as collection_service

router = APIRouter(prefix="/collections", tags=["collections"])


def _call(action):
    try:
        return action()
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("", response_model=list[CollectionSummary])
@router.get("/", response_model=list[CollectionSummary])
def list_collections(db: Session = Depends(get_db)) -> list[CollectionSummary]:
    return collection_service.list_collection_views(db)


@router.post("", response_model=CollectionDetail)
@router.post("/", response_model=CollectionDetail)
def post_collection(body: CollectionCreate, db: Session = Depends(get_db)) -> CollectionDetail:
    return _call(lambda: collection_service.create_collection(db, body.name))


@router.get("/{collection_id}", response_model=CollectionDetail)
def get_collection(collection_id: int, db: Session = Depends(get_db)) -> CollectionDetail:
    return _call(lambda: collection_service.get_collection_detail(db, collection_id))


@router.patch("/{collection_id}", response_model=CollectionDetail)
def patch_collection(
    collection_id: int,
    body: CollectionUpdate,
    db: Session = Depends(get_db),
) -> CollectionDetail:
    fields = body.model_fields_set
    return _call(
        lambda: collection_service.update_collection(
            db,
            collection_id,
            name=body.name if "name" in fields else None,
            cover_node_id=body.cover_node_id,
            set_cover="cover_node_id" in fields,
        )
    )


@router.delete("/{collection_id}")
def remove_collection(collection_id: int, db: Session = Depends(get_db)) -> dict:
    _call(lambda: collection_service.delete_collection(db, collection_id))
    return {"ok": True}


@router.post("/{collection_id}/chapters", response_model=ChapterAddResult)
def post_chapters(
    collection_id: int,
    body: ChapterAdd,
    db: Session = Depends(get_db),
) -> ChapterAddResult:
    return _call(lambda: collection_service.add_collection_chapters(db, collection_id, body.node_ids))


@router.put("/{collection_id}/chapters/order", response_model=CollectionDetail)
def put_chapter_order(
    collection_id: int,
    body: ChapterOrder,
    db: Session = Depends(get_db),
) -> CollectionDetail:
    return _call(lambda: collection_service.reorder_collection_chapters(db, collection_id, body.node_ids))


@router.delete("/{collection_id}/chapters/{node_id}", response_model=CollectionDetail)
def delete_chapter(
    collection_id: int,
    node_id: int,
    db: Session = Depends(get_db),
) -> CollectionDetail:
    return _call(lambda: collection_service.remove_collection_chapter(db, collection_id, node_id))
