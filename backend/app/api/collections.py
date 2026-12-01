"""合集 API。"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_db
from app.schemas.ai_collection import ApplyRequest, ApplyResponse, SuggestRequest, SuggestResponse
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
from app.services.ai_chat import AiChatError, complete_chat
from app.services.ai_collections import SUGGEST_TIMEOUT, apply_suggestion, suggest_collections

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


@router.delete("")
@router.delete("/")
def remove_all_collections(db: Session = Depends(get_db)) -> dict:
    """删除全部合集，相册文件保留。"""
    count = collection_service.delete_all_collections(db)
    return {"ok": True, "deleted": count}


def _ai_ready(settings) -> None:
    if not (settings.ai_base_url.strip() and settings.ai_api_key.strip() and settings.ai_model.strip()):
        raise ValueError("请先在 AI 配置中填写接口地址、密钥和模型")


@router.post("/suggest", response_model=SuggestResponse)
def post_suggest(body: SuggestRequest, db: Session = Depends(get_db)) -> SuggestResponse:
    """向模型要分组建议，不写数据库。"""
    settings = get_settings()
    try:
        _ai_ready(settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    def complete(messages):
        return complete_chat(settings.ai_base_url, settings.ai_api_key, settings.ai_model, messages, SUGGEST_TIMEOUT)

    try:
        groups = suggest_collections(db, body.mode, body.collection_id, complete)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AiChatError as exc:
        raise HTTPException(status_code=502, detail="模型请求失败") from exc
    return SuggestResponse(groups=groups)


@router.post("/suggest/apply", response_model=ApplyResponse)
def post_apply(body: ApplyRequest, db: Session = Depends(get_db)) -> ApplyResponse:
    """把确认过的分组写入合集。"""
    payload = _call(lambda: apply_suggestion(db, [group.model_dump() for group in body.groups]))
    return ApplyResponse(**payload)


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
