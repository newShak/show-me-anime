"""JM 下载适配器。任务、路径、打标与 wnacg 相同，图片从 JM 图床拉取并还原。"""

from app.config import Settings, get_settings
from app.services.download.types import DownloadTarget, PreviewBatch, RemoteChapter, RemoteDetail
from app.services.jm.client import (
    JmLookupError,
    SITE_ORIGIN,
    chapter_image_count,
    fetch_cover_bytes,
    fetch_preview_bytes,
    lookup_album,
    open_image_client,
)

SOURCE_ID = "jm"
DISPLAY_NAME = "JM"


def _cover_path(album_id: str) -> str:
    return f"/api/download/cover?source={SOURCE_ID}&id={album_id}"


def _preview_path(album_id: str, index: int) -> str:
    return f"/api/download/preview?source={SOURCE_ID}&id={album_id}&n={index}"


class JmAdapter:
    """单本按页下载，合集在任务里拆成每一话。"""

    source_id = SOURCE_ID
    display_name = DISPLAY_NAME

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    def search(self, q: str, page: int = 1, page_size: int = 24, search_type: str = "keyword"):
        raise NotImplementedError("JM 不提供站内搜索，请在 JM 页按号码查询")

    def browse(self, cate_id: int | None = None, page: int = 1, page_size: int = 24):
        raise NotImplementedError("JM 不提供分类浏览")

    def get_detail(self, album_id: str) -> RemoteDetail:
        album = self._album(album_id)
        if album.chapters:
            return self._series_detail(album)
        cover = _cover_path(album.album_id)
        total = album.page_count
        batch = self.get_preview_batch(album.album_id, 0, self._batch_size())
        return RemoteDetail(
            source=SOURCE_ID,
            id=album.album_id,
            title=album.title,
            page_count=total,
            cover_url=cover,
            preview_urls=batch.preview_urls or [cover],
            preview_has_more=batch.has_more,
            preview_total=batch.total,
            tags=list(album.tags),
        )

    def get_preview_batch(self, album_id: str, offset: int = 0, limit: int | None = None) -> PreviewBatch:
        album = self._album(album_id)
        total = 0 if album.chapters else album.page_count
        size = limit or self._batch_size()
        start = min(offset, total)
        end = min(start + size, total)
        urls = [_preview_path(album.album_id, index) for index in range(start, end)]
        return PreviewBatch(
            preview_urls=urls,
            offset=start,
            count=len(urls),
            total=total,
            has_more=end < total,
        )

    def fetch_cover_bytes(self, album_id: str) -> tuple[bytes, str]:
        try:
            return fetch_cover_bytes(album_id, self.settings)
        except JmLookupError as exc:
            raise ValueError(exc.message) from exc

    def fetch_preview_bytes(self, album_id: str, index: int) -> tuple[bytes, str]:
        return self.fetch_download_file(album_id, index)

    def open_download_client(self):
        """整本内页共用一条连接。"""
        return open_image_client(self.settings)

    def fetch_download_file(self, album_id: str, index: int, client=None) -> tuple[bytes, str]:
        """还原后的单页，供下载任务按 001.jpg 写入。"""
        try:
            return fetch_preview_bytes(album_id, index, self.settings, client)
        except JmLookupError as exc:
            raise ValueError(exc.message) from exc

    def resolve_download(self, album_id: str) -> DownloadTarget:
        album = self._album(album_id)
        if album.chapters:
            raise ValueError("该条目为合集，请在详情中选择章节下载")
        if album.page_count <= 0:
            raise ValueError("没有可下载的图片")
        return DownloadTarget(
            kind="images",
            urls=[f"jm://{album.photo_id}/{index}" for index in range(album.page_count)],
            referer=f"{SITE_ORIGIN}/",
        )

    def _series_detail(self, album) -> RemoteDetail:
        chapters: list[RemoteChapter] = []
        for chapter in album.chapters:
            try:
                page_count = chapter_image_count(chapter.id, self.settings)
            except JmLookupError:
                page_count = 0
            chapters.append(
                RemoteChapter(
                    id=chapter.id,
                    index=chapter.index,
                    name=chapter.name,
                    page_count=page_count,
                )
            )
        cover = _cover_path(album.album_id)
        return RemoteDetail(
            source=SOURCE_ID,
            id=album.album_id,
            title=album.title,
            page_count=sum(item.page_count for item in chapters),
            cover_url=cover,
            preview_urls=[cover],
            tags=list(album.tags),
            is_series=True,
            chapter_count=len(chapters),
            chapters=chapters,
        )

    def _album(self, album_id: str):
        try:
            return lookup_album(album_id, self.settings)
        except JmLookupError as exc:
            raise ValueError(exc.message) from exc

    def _batch_size(self) -> int:
        return self.settings.download_preview_batch_size
