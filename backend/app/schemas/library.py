"""最近浏览与收藏 DTO。"""

from pydantic import BaseModel

from app.schemas.node import NodeResponse


class FavoriteToggleResponse(BaseModel):
    node_id: int
    favorited: bool


class RecentViewItem(NodeResponse):
    viewed_at: float
    page_index: int | None = None


class FavoritesResponse(BaseModel):
    total: int
    items: list[NodeResponse]
