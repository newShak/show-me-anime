"""节点与相册相关 DTO。"""

from typing import Literal

from pydantic import BaseModel, Field


class NodeResponse(BaseModel):
    id: int
    parent_id: int | None
    name: str
    display_name: str | None = None
    path: str
    node_type: str
    source_type: str
    image_count: int
    subdir_count: int
    archive_count: int = 0
    cover_rel_path: str | None = None
    cover_manual: bool = False
    series_mark: str | None = None
    dir_mtime: float | None = None
    created_at: float | None = None

    model_config = {"from_attributes": True}


class RecentNodesResponse(BaseModel):
    total: int
    items: list[NodeResponse]


class ImageItem(BaseModel):
    index: int
    filename: str


class ImageListResponse(BaseModel):
    node_id: int
    total: int
    items: list[ImageItem]


class CoverCandidate(BaseModel):
    value: str
    label: str
    source_node_id: int


class CoverCandidateListResponse(BaseModel):
    node_id: int
    items: list[CoverCandidate]


class NodeUpdate(BaseModel):
    node_type: str | None = None
    display_name: str | None = Field(default=None, max_length=200)
    cover_rel_path: str | None = None
    cover_index: int | None = Field(default=None, ge=0)
    cover_manual: bool | None = None


class NodeBatchDelete(BaseModel):
    ids: list[int] = Field(min_length=1)


class NodeBatchDeleteResponse(BaseModel):
    deleted: int
    errors: list[str] = []


class NodeMove(BaseModel):
    ids: list[int] = Field(min_length=1)
    target_parent_id: int | None = None


class NodeMoveResponse(BaseModel):
    moved: int
    errors: list[str] = []


class NodeMkdir(BaseModel):
    parent_id: int | None = None
    name: str = Field(min_length=1, max_length=120)


class NodeMkdirResponse(BaseModel):
    id: int
    path: str
    name: str


class SeriesMarkUpdate(BaseModel):
    ids: list[int] = Field(min_length=1)
    mark: Literal["series", "not_series"] | None


class SeriesMarkChildren(BaseModel):
    parent_id: int | None = None
    mark: Literal["series", "not_series"] = "series"


class SeriesMarkResult(BaseModel):
    updated: int
    skipped: int = 0


class SeriesSuggestionCover(BaseModel):
    node_id: int
    name: str
    cover_rel_path: str | None = None


class SeriesSuggestion(BaseModel):
    node_id: int
    name: str
    display_name: str | None = None
    path: str
    chapter_count: int
    chapter_names: list[str]
    covers: list[SeriesSuggestionCover] = []


class SeriesSuggestionList(BaseModel):
    items: list[SeriesSuggestion]
