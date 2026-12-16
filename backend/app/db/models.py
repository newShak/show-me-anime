"""SQLAlchemy 模型。"""

import time

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Node(Base):
    __tablename__ = "nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("nodes.id"), nullable=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    path: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    node_type: Mapped[str] = mapped_column(String, nullable=False)
    source_type: Mapped[str] = mapped_column(String, nullable=False, default="folder")
    image_count: Mapped[int] = mapped_column(Integer, default=0)
    subdir_count: Mapped[int] = mapped_column(Integer, default=0)
    archive_count: Mapped[int] = mapped_column(Integer, default=0)
    cover_rel_path: Mapped[str | None] = mapped_column(String, nullable=True)
    cover_manual: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    series_mark: Mapped[str | None] = mapped_column(String, nullable=True)
    dir_mtime: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())
    updated_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())

    parent: Mapped["Node | None"] = relationship(remote_side=[id])


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)


class NodeTag(Base):
    __tablename__ = "node_tags"

    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id"), primary_key=True)


class ReadProgress(Base):
    __tablename__ = "read_progress"

    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"), primary_key=True)
    page_index: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())


class RecentView(Base):
    __tablename__ = "recent_views"

    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"), primary_key=True)
    viewed_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())


class Favorite(Base):
    __tablename__ = "favorites"

    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id"), primary_key=True)
    created_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())


class ScanJob(Base):
    __tablename__ = "scan_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False, default="manual")
    mode: Mapped[str] = mapped_column(String, nullable=False, default="incremental")
    started_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    finished_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    added: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    removed: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)


class DownloadRecord(Base):
    __tablename__ = "download_records"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    album_id: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    target_rel_path: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    saved_files: Mapped[int] = mapped_column(Integer, default=0)
    skipped_files: Mapped[int] = mapped_column(Integer, default=0)
    target_existed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tag_ids_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    import_remote_tags_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    auto_import_remote_tags: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())
    finished_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class TaskLog(Base):
    __tablename__ = "task_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_type: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    started_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    finished_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)


class Collection(Base):
    """虚拟合集。cover_node_id 为空时展示第一话封面。"""

    __tablename__ = "collections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    cover_node_id: Mapped[int | None] = mapped_column(
        ForeignKey("nodes.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())
    updated_at: Mapped[float] = mapped_column(Float, default=lambda: time.time())


class CollectionChapter(Base):
    """合集中的一话，指向一个相册节点。"""

    __tablename__ = "collection_chapters"

    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        primary_key=True,
    )
    node_id: Mapped[int] = mapped_column(
        ForeignKey("nodes.id", ondelete="CASCADE"),
        primary_key=True,
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
