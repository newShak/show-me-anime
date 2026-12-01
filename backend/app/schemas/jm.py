"""JM 查询响应。"""

from pydantic import BaseModel, Field


class JmAlbumResponse(BaseModel):
    """给页面展示的漫画摘要。"""

    id: str
    title: str
    page_count: int = Field(description="页数，页面展示为 19P 这种形式")
    tags: list[str] = Field(default_factory=list, description="作品标签")
    cover_url: str
