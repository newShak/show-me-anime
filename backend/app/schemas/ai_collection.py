"""AI 合集建议 DTO。"""

from pydantic import BaseModel, Field


class SuggestAlbum(BaseModel):
    """建议清单里的一本相册。"""

    node_id: int
    name: str
    path: str


class SuggestGroup(BaseModel):
    """一组建议：加入已有合集，或新建合集。"""

    kind: str
    collection_id: int | None = None
    name: str
    albums: list[SuggestAlbum]


class SuggestRequest(BaseModel):
    """整理整库或从某个合集搜集。"""

    mode: str
    collection_id: int | None = None


class SuggestResponse(BaseModel):
    """尚未写入数据库的分组。"""

    groups: list[SuggestGroup]


class ApplyGroup(BaseModel):
    """用户确认后要写入的一组。"""

    kind: str
    collection_id: int | None = None
    name: str = ""
    node_ids: list[int] = Field(default_factory=list)


class ApplyRequest(BaseModel):
    """按清单顺序写入。"""

    groups: list[ApplyGroup]


class ApplyResponse(BaseModel):
    """写入结果。message 为空表示没有跳过也没有中断。"""

    written_groups: int
    added: int
    skipped: int
    stopped: bool
    message: str
