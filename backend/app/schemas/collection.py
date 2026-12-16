"""合集 DTO。"""

from pydantic import BaseModel, Field


class ChapterItem(BaseModel):
    node_id: int
    name: str
    display_name: str | None = None
    image_count: int
    cover_rel_path: str | None = None
    sort_order: int


class CollectionSummary(BaseModel):
    id: int
    name: str
    chapter_count: int
    image_count: int
    cover_node_id: int | None = None
    cover_rel_path: str | None = None
    updated_at: float


class CollectionDetail(CollectionSummary):
    cover_choice_node_id: int | None = None
    chapters: list[ChapterItem] = Field(default_factory=list)


class CollectionCreate(BaseModel):
    name: str


class CollectionUpdate(BaseModel):
    name: str | None = None
    cover_node_id: int | None = None


class ChapterAdd(BaseModel):
    node_ids: list[int] = Field(default_factory=list)


class ChapterAddResult(BaseModel):
    added: int
    skipped: int
    chapters: list[ChapterItem]


class ChapterOrder(BaseModel):
    node_ids: list[int] = Field(default_factory=list)
