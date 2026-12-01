"""JM 号查询 API。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.config import Settings, get_settings
from app.schemas.jm import JmAlbumResponse
from app.services.jm.client import JmLookupError, fetch_cover_bytes, fetch_preview_bytes, lookup_album

router = APIRouter(prefix="/jm", tags=["jm"])


@router.get("/album", response_model=JmAlbumResponse)
def jm_album(album_id: str = Query(..., alias="id"), settings: Settings = Depends(get_settings)) -> JmAlbumResponse:
    """按 JM 号返回标题、页数和封面地址。"""
    try:
        album = lookup_album(album_id, settings)
    except JmLookupError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return JmAlbumResponse(
        id=album.album_id,
        title=album.title,
        page_count=album.page_count,
        tags=list(album.tags),
        cover_url=album.cover_path,
    )


@router.get("/cover")
def jm_cover(album_id: str = Query(..., alias="id"), settings: Settings = Depends(get_settings)):
    """代理封面，避免页面直接请求图床。"""
    try:
        data, media = fetch_cover_bytes(album_id, settings)
    except JmLookupError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return Response(content=data, media_type=media, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/preview")
def jm_preview(
    album_id: str = Query(..., alias="id"),
    index: int = Query(..., ge=0, alias="n"),
    settings: Settings = Depends(get_settings),
):
    """代理并还原一张预览图。"""
    try:
        data, media = fetch_preview_bytes(album_id, index, settings)
    except JmLookupError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return Response(content=data, media_type=media, headers={"Cache-Control": "private, max-age=3600"})
