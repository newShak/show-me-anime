"""外站下载任务（内存队列 + DB 记录，后台线程）。"""

import hashlib
import logging
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path

from PIL import Image
from sqlalchemy.exc import OperationalError

from app.config import Settings, get_settings
from app.db.session import SessionLocal, get_engine
from app.db.models import DownloadRecord
from app.services.download.cache import (
    IMAGE_SUFFIXES,
    cleanup_job_cache,
    job_cache_dir,
    move_cache_files_to_dest,
)
from app.services.download.records import (
    create_record,
    get_record,
    list_failed_record_ids,
    record_to_job,
    update_record,
)
from app.services.download.jm_adapter import SOURCE_ID as JM_SOURCE_ID
from app.services.memory import release_heap
from app.services.download.registry import get_adapter
from app.services.download.types import DownloadCancelled, DownloadJobState, RetryAllFailedResult, RetryJobResult
from app.services.download.naming import album_folder_name
from app.services.download.tagging import apply_tags_to_node, resolve_job_tag_ids
from app.services.scan_runner import run_scan_wait

logger = logging.getLogger(__name__)

_jobs: dict[str, DownloadJobState] = {}
_running_ids: set[str] = set()
_force_overwrite: set[str] = set()
_cancel_ids: set[str] = set()
_series_expand_ids: set[str] = set()
_spawned_ids: dict[str, list[str]] = {}
_lock = threading.Lock()
_run_sem: threading.Semaphore | None = None
_run_sem_size = 0
_jm_job_sem: threading.Semaphore | None = None
_jm_job_sem_size = 0
_jm_image_sem: threading.Semaphore | None = None
_jm_image_sem_size = 0


def _safe_rel_path(raw: str) -> str:
    parts = []
    for seg in raw.replace("\\", "/").split("/"):
        seg = seg.strip().strip(".")
        if not seg or seg in {".", ".."}:
            continue
        parts.append(seg)
    return "/".join(parts)


def _sized_semaphore(current: threading.Semaphore | None, current_size: int, size: int) -> tuple[threading.Semaphore, int]:
    size = max(1, size)
    if current is None or current_size != size:
        return threading.Semaphore(size), size
    return current, current_size


def _run_semaphore() -> threading.Semaphore:
    """wnacg 任务并发。图片请求另有 CDN 信号量，调高容易 503。"""
    global _run_sem, _run_sem_size
    _run_sem, _run_sem_size = _sized_semaphore(_run_sem, _run_sem_size, get_settings().download_concurrency)
    return _run_sem


def _jm_image_limit() -> int:
    return max(1, get_settings().download_jm_concurrency)


def _jm_job_semaphore() -> threading.Semaphore:
    """JM 任务并发，与 wnacg 分开。"""
    global _jm_job_sem, _jm_job_sem_size
    _jm_job_sem, _jm_job_sem_size = _sized_semaphore(_jm_job_sem, _jm_job_sem_size, _jm_image_limit())
    return _jm_job_sem


def _jm_image_semaphore() -> threading.Semaphore:
    """同时进行的 JM 图片请求数。多话同时下时也共用这一上限。"""
    global _jm_image_sem, _jm_image_sem_size
    _jm_image_sem, _jm_image_sem_size = _sized_semaphore(_jm_image_sem, _jm_image_sem_size, _jm_image_limit())
    return _jm_image_sem


def _job_semaphore(source: str) -> threading.Semaphore:
    if source == JM_SOURCE_ID:
        return _jm_job_semaphore()
    return _run_semaphore()


_DB_LOCK_RETRIES = 12
_DB_LOCK_BASE_SLEEP = 0.05

_progress_throttle: dict[str, tuple[float, int]] = {}


def _persist(job_id: str, **kwargs) -> None:
    last_exc: Exception | None = None
    for attempt in range(_DB_LOCK_RETRIES):
        db = SessionLocal(bind=get_engine())
        try:
            update_record(db, job_id, **kwargs)
            return
        except OperationalError as exc:
            last_exc = exc
            if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                raise
            db.rollback()
            time.sleep(_DB_LOCK_BASE_SLEEP * (attempt + 1))
        finally:
            db.close()
    if last_exc:
        logger.warning("download persist gave up job_id=%s: %s", job_id, last_exc)
        raise last_exc


def _should_throttle_progress_persist(job_id: str, kwargs: dict) -> bool:
    """进度轮询不必每次写库，减轻与扫描长事务争锁。"""
    if kwargs.get("status") in {"done", "failed", "pending", "running"}:
        return False
    if set(kwargs.keys()) - {"progress", "message"}:
        return False
    prog = kwargs.get("progress")
    if prog is None:
        return False
    now = time.time()
    with _lock:
        last = _progress_throttle.get(job_id)
        if last is None:
            _progress_throttle[job_id] = (now, int(prog))
            return False
        t, prev = last
        if now - t >= 1.0 or abs(int(prog) - prev) >= 8:
            _progress_throttle[job_id] = (now, int(prog))
            return False
    return True


def _insert_record(job: DownloadJobState) -> None:
    db = SessionLocal(bind=get_engine())
    try:
        create_record(db, job)
    finally:
        db.close()


def _dest_dir(settings: Settings, target_rel_path: str) -> Path:
    dest = (settings.gallery_root / target_rel_path).resolve()
    root = settings.gallery_root.resolve()
    if not str(dest).startswith(str(root)):
        raise ValueError("target path escapes gallery root")
    return dest


def target_path_exists(settings: Settings, target_rel_path: str) -> bool:
    """目标目录已存在且含非隐藏内容时视为占用。"""
    dest = _dest_dir(settings, target_rel_path)
    if not dest.is_dir():
        return False
    return any(not item.name.startswith(".") for item in dest.iterdir())


def count_dest_files(dest_dir: Path) -> int:
    if not dest_dir.is_dir():
        return 0
    return sum(1 for item in dest_dir.iterdir() if item.is_file() and not item.name.startswith("."))


def _is_cancelled(job_id: str) -> bool:
    with _lock:
        return job_id in _cancel_ids


def _check_cancel(job_id: str) -> None:
    if _is_cancelled(job_id):
        raise DownloadCancelled()


def _clear_cancel(job_id: str) -> None:
    with _lock:
        _cancel_ids.discard(job_id)


def _finish_message(saved: int, skipped: int) -> str:
    if saved and skipped:
        return f"已保存 {saved} 个文件，跳过 {skipped} 个已存在"
    if skipped and not saved:
        return f"跳过 {skipped} 个已存在文件，未新增"
    return f"已保存 {saved} 个文件"


def _apply_job_tags(job: DownloadJobState) -> None:
    """下载完成或跳过后，为入库节点追加标签。"""
    import_remote = list(job.import_remote_tags)
    if job.auto_import_remote_tags and not import_remote:
        import_remote = _fetch_detail_remote_tags(job.source, job.album_id)
    if not job.tag_ids and not import_remote:
        return
    db = SessionLocal(bind=get_engine())
    try:
        tag_ids = resolve_job_tag_ids(db, job.tag_ids, import_remote)
        if not tag_ids:
            return
        for attempt in range(40):
            result = apply_tags_to_node(db, job.target_rel_path, tag_ids)
            if result is not None:
                if result == 0 and attempt == 0:
                    logger.info(
                        "apply tags path=%s no new tags (already present or empty)",
                        job.target_rel_path,
                    )
                return
            db.expire_all()
            time.sleep(0.25)
        logger.error(
            "apply tags gave up path=%s tag_ids=%s import_remote=%s",
            job.target_rel_path,
            job.tag_ids,
            import_remote,
        )
    finally:
        db.close()


def create_download_job(
    source: str,
    album_id: str,
    title: str,
    target_rel_path: str,
    tag_ids: list[int] | None = None,
    import_remote_tags: list[str] | None = None,
    auto_import_remote_tags: bool = False,
    expand_series: bool = True,
) -> DownloadJobState:
    rel = _safe_rel_path(target_rel_path)
    if not rel:
        raise ValueError("invalid target_rel_path")

    settings = get_settings()
    existed = target_path_exists(settings, rel)
    job = DownloadJobState(
        id=uuid.uuid4().hex[:12],
        source=source,
        album_id=album_id,
        title=title,
        target_rel_path=rel,
        status="pending",
        target_existed=existed,
        message="目标路径已存在，将跳过下载" if existed else None,
        tag_ids=list(tag_ids or []),
        import_remote_tags=[t.strip() for t in (import_remote_tags or []) if t.strip()],
        auto_import_remote_tags=auto_import_remote_tags,
    )
    with _lock:
        _jobs[job.id] = job
        if expand_series:
            _series_expand_ids.add(job.id)
    _insert_record(job)
    with _lock:
        _running_ids.add(job.id)
    threading.Thread(target=_run_job, args=(job.id,), daemon=True).start()
    return job


def get_job(job_id: str) -> DownloadJobState | None:
    with _lock:
        job = _jobs.get(job_id)
    if job is not None:
        return job
    db = SessionLocal(bind=get_engine())
    try:
        row = get_record(db, job_id)
        return record_to_job(row) if row else None
    finally:
        db.close()


def is_download_job_running(job_id: str) -> bool:
    """任务是否仍有工作线程占用（含排队等信号量）。DB 已终态则清理残留标记。"""
    with _lock:
        if job_id not in _running_ids:
            return False
    db = SessionLocal(bind=get_engine())
    try:
        row = get_record(db, job_id)
        if row is not None and row.status in {"done", "failed"}:
            with _lock:
                _running_ids.discard(job_id)
                _cancel_ids.discard(job_id)
                _jobs.pop(job_id, None)
            return False
    finally:
        db.close()
    return True


def reconcile_stale_download_jobs(db) -> int:
    """将无运行线程的 pending/running 下载标记为已中断。"""
    rows = (
        db.query(DownloadRecord)
        .filter(DownloadRecord.status.in_(["pending", "running"]))
        .all()
    )
    stale = [r for r in rows if not is_download_job_running(r.id)]
    if not stale:
        return 0

    settings = get_settings()
    from app.services.download.transfer import is_job_resumable

    now = time.time()
    for row in stale:
        cache_dir = settings.download_cache_dir / row.id
        row.status = "failed"
        row.message = "任务已中断，可续传" if is_job_resumable(cache_dir) else "任务已中断"
        row.finished_at = now
        with _lock:
            _jobs.pop(row.id, None)

    db.commit()
    logger.info("reconciled %s stale download jobs", len(stale))
    return len(stale)


def _update(job_id: str, **kwargs) -> None:
    with _lock:
        job = _jobs.get(job_id)
        if job is not None:
            for key, val in kwargs.items():
                setattr(job, key, val)
    if _should_throttle_progress_persist(job_id, kwargs):
        return
    try:
        _persist(job_id, **kwargs)
    except OperationalError:
        if kwargs.get("status") not in {"done", "failed"}:
            return
        raise


def default_target_rel_path(source: str, title: str, album_id: str, settings: Settings | None = None) -> str:
    return album_target_rel_path(default_parent_rel_path(settings), title, album_id)


def default_parent_rel_path(settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    return _safe_rel_path(settings.download_default_subdir) or "imports"


def album_target_rel_path(parent_rel_path: str, title: str, album_id: str) -> str:
    base = _safe_rel_path(parent_rel_path)
    folder = album_folder_name(title, album_id)
    return f"{base}/{folder}" if base else folder


def _fetch_detail_remote_tags(source: str, album_id: str, settings: Settings | None = None) -> list[str]:
    """从外站详情页解析标签（列表/搜索接口通常不含 tags）。"""
    settings = settings or get_settings()
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            adapter = get_adapter(source, settings)
            detail = adapter.get_detail(album_id)
            tags = [t.strip() for t in (detail.tags or []) if t.strip()]
            if tags:
                return tags
            if attempt == 0:
                logger.info("fetch remote tags empty source=%s album=%s, retry once", source, album_id)
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "fetch remote tags failed source=%s album=%s attempt=%s: %s",
                source,
                album_id,
                attempt + 1,
                exc,
            )
        if attempt == 0:
            time.sleep(0.4)
    if last_exc:
        logger.warning("fetch remote tags gave up source=%s album=%s", source, album_id)
    return []


def _join_rel_path(parent: str, folder: str) -> str:
    parent = _safe_rel_path(parent)
    folder = _safe_rel_path(folder)
    if parent and folder:
        return f"{parent}/{folder}"
    return parent or folder


def _chapter_job_title(index: int, name: str) -> str:
    return f"第{index}話 {name}"


def create_download_jobs_batch(
    items: list[tuple[str, str, str, list[int], list[str]]],
    parent_rel_path: str,
    shared_tag_ids: list[int] | None = None,
    auto_import_remote_tags: bool = True,
    expand_series: bool = True,
) -> list[DownloadJobState]:
    """每条先落成 pending 并返回。合集是否拆章由下载线程处理。"""
    used: set[str] = set()
    jobs: list[DownloadJobState] = []
    shared = list(shared_tag_ids or [])
    base = _safe_rel_path(parent_rel_path)
    for source, album_id, title, tag_ids, import_remote_tags in items:
        remote = [t.strip() for t in (import_remote_tags or []) if t.strip()]
        auto_tags = bool(auto_import_remote_tags and not remote)
        folder = album_folder_name(title, album_id)
        rel = _join_rel_path(base, folder)
        if rel in used:
            suffix = album_id[-6:] if len(album_id) >= 6 else album_id
            rel = _join_rel_path(base, f"{folder}-{suffix}")
        used.add(rel)
        merged_tag_ids = list(dict.fromkeys([*shared, *tag_ids]))
        jobs.append(
            create_download_job(
                source,
                album_id,
                title,
                rel,
                tag_ids=merged_tag_ids,
                import_remote_tags=remote,
                auto_import_remote_tags=auto_tags,
                expand_series=expand_series,
            )
        )
    return jobs


def spawned_jobs_for(job_id: str) -> list[DownloadJobState]:
    """合集任务在后台拆出的章节任务。"""
    with _lock:
        ids = list(_spawned_ids.get(job_id, []))
    return [job for sid in ids if (job := get_job(sid)) is not None]


def _consume_series_expand(job_id: str) -> bool:
    with _lock:
        if job_id not in _series_expand_ids:
            return False
        _series_expand_ids.discard(job_id)
        return True


def _spawn_series_chapters(job: DownloadJobState, detail) -> None:
    """按已取到的章节目录建子任务，父任务标为完成。"""
    if not detail.chapters:
        raise ValueError(f"合集「{job.title}」没有可下载章节")
    settings = get_settings()
    cleanup_job_cache(job_cache_dir(settings, job.id))
    series_parent = job.target_rel_path
    used: set[str] = set()
    spawned: list[DownloadJobState] = []
    for ch in detail.chapters:
        title = _chapter_job_title(ch.index, ch.name)
        folder = album_folder_name(title, ch.id)
        rel = _join_rel_path(series_parent, folder)
        if rel in used:
            suffix = ch.id[-6:] if len(ch.id) >= 6 else ch.id
            rel = _join_rel_path(series_parent, f"{folder}-{suffix}")
        used.add(rel)
        spawned.append(
            create_download_job(
                job.source,
                ch.id,
                title,
                rel,
                tag_ids=list(job.tag_ids),
                import_remote_tags=list(job.import_remote_tags),
                auto_import_remote_tags=job.auto_import_remote_tags,
                expand_series=False,
            )
        )

    n = len(spawned)
    _update(
        job.id,
        status="done",
        progress=100,
        message=f"合集已拆分为 {n} 个章节任务",
        saved_files=0,
        skipped_files=0,
    )
    updated = get_job(job.id) or job
    with _lock:
        _jobs[job.id] = updated
        _spawned_ids[job.id] = [item.id for item in spawned]
    logger.info("download job_id=%s series spawned=%s chapters", job.id, n)


def _expand_series_job(job_id: str) -> bool:
    """后台判断合集。是合集则拆章并返回 True，调用方不再下载这条任务。"""
    job = get_job(job_id)
    if job is None:
        return True
    _update(job_id, message="正在准备")
    settings = get_settings()
    try:
        detail = get_adapter(job.source, settings).get_detail(job.album_id)
    except Exception as exc:
        logger.warning("series check job_id=%s: %s", job_id, exc)
        return False
    if not detail.is_series:
        return False
    _check_cancel(job_id)
    _spawn_series_chapters(job, detail)
    return True


def retry_download_job(job_id: str) -> RetryJobResult:
    """重试失败任务：立刻回到 pending。续传、清缓存和合集拆章都在后台做。"""
    job = get_job(job_id)
    if job is None:
        raise ValueError("job not found")
    if job.status == "done":
        raise ValueError("job already done")
    if is_download_job_running(job_id):
        raise ValueError("job already running")
    if job.status != "failed":
        raise ValueError("job cannot be retried")

    settings = get_settings()
    cache_dir = job_cache_dir(settings, job_id)
    from app.services.download.transfer import is_job_resumable

    if is_job_resumable(cache_dir) or _cache_has_pages(cache_dir):
        message = "等待续传"
    else:
        cleanup_job_cache(cache_dir)
        message = "等待重试"

    with _lock:
        _jobs[job_id] = job
        _force_overwrite.discard(job_id)
        _cancel_ids.discard(job_id)
        _series_expand_ids.add(job_id)
    _update(job_id, status="pending", progress=0, message=message, saved_files=0, skipped_files=0)
    with _lock:
        _running_ids.add(job_id)
    threading.Thread(target=_run_job, args=(job_id,), daemon=True).start()
    return RetryJobResult(job=get_job(job_id) or job)


def retry_all_failed_download_jobs() -> RetryAllFailedResult:
    """重试数据库中全部 status=failed 的下载记录。"""
    db = SessionLocal(bind=get_engine())
    try:
        job_ids = list_failed_record_ids(db)
    finally:
        db.close()

    result = RetryAllFailedResult()
    for job_id in job_ids:
        try:
            one = retry_download_job(job_id)
            result.retried += 1
            result.spawned += len(one.spawned_jobs)
        except ValueError as exc:
            result.skipped += 1
            result.errors.append(f"{job_id}: {exc}")
        except Exception as exc:
            result.skipped += 1
            result.errors.append(f"{job_id}: {exc}")
            logger.warning("retry all failed job_id=%s: %s", job_id, exc)
    logger.info(
        "retry all failed done retried=%s spawned=%s skipped=%s",
        result.retried,
        result.spawned,
        result.skipped,
    )
    return result


def cancel_download_job(job_id: str) -> DownloadJobState:
    """中断等待中或进行中的下载任务。"""
    job = get_job(job_id)
    if job is None:
        raise ValueError("job not found")
    if job.status not in {"pending", "running"}:
        raise ValueError("job cannot be cancelled")
    with _lock:
        _cancel_ids.add(job_id)
    if job.status == "pending":
        _update(job_id, status="failed", progress=0, message="已取消")
    else:
        _update(job_id, message="正在取消…")
    return get_job(job_id) or job


def overwrite_download_job(job_id: str) -> DownloadJobState:
    """强制覆盖：重新下载并覆盖目标目录已有文件。"""
    job = get_job(job_id)
    if job is None:
        raise ValueError("job not found")
    if is_download_job_running(job_id):
        raise ValueError("job already running")
    if job.status != "done":
        raise ValueError("job cannot be overwritten")
    if not job.target_existed and job.skipped_files <= 0:
        raise ValueError("job has nothing to overwrite")

    settings = get_settings()
    cleanup_job_cache(job_cache_dir(settings, job_id))
    with _lock:
        _jobs[job_id] = job
        _force_overwrite.add(job_id)
        _cancel_ids.discard(job_id)
    _update(
        job_id,
        status="pending",
        progress=0,
        message="等待强制覆盖",
        saved_files=0,
        skipped_files=0,
    )
    with _lock:
        _running_ids.add(job_id)
    threading.Thread(target=_run_job, args=(job_id,), daemon=True).start()
    return get_job(job_id) or job


def resume_download_job(job_id: str) -> RetryJobResult:
    return retry_download_job(job_id)


def delete_download_record(job_id: str) -> None:
    """删除下载记录并清理缓存；进行中的任务不可删。"""
    db = SessionLocal(bind=get_engine())
    try:
        reconcile_stale_download_jobs(db)
        row = get_record(db, job_id)
        if row is None:
            raise ValueError("job not found")
        if row.status in {"pending", "running"} and is_download_job_running(job_id):
            raise ValueError("job is running")
    finally:
        db.close()

    settings = get_settings()
    cleanup_job_cache(job_cache_dir(settings, job_id))
    with _lock:
        _jobs.pop(job_id, None)
        _running_ids.discard(job_id)
        _force_overwrite.discard(job_id)
        _cancel_ids.discard(job_id)

    from app.services.download.records import delete_record

    db = SessionLocal(bind=get_engine())
    try:
        if not delete_record(db, job_id):
            raise ValueError("job not found")
    finally:
        db.close()


def _take_force_overwrite(job_id: str) -> bool:
    with _lock:
        if job_id in _force_overwrite:
            _force_overwrite.discard(job_id)
            return True
        return False


def _run_job(job_id: str) -> None:
    job = get_job(job_id)
    sem = _job_semaphore(job.source if job else "")
    with _lock:
        _running_ids.add(job_id)
    acquired = False
    try:
        _check_cancel(job_id)
        if _consume_series_expand(job_id) and _expand_series_job(job_id):
            return
        sem.acquire()
        acquired = True
        _check_cancel(job_id)
        job = get_job(job_id)
        if job is None:
            return
        with _lock:
            _jobs[job_id] = job
        settings = get_settings()
        overwrite = _take_force_overwrite(job_id)
        dest_dir = _dest_dir(settings, job.target_rel_path)
        existed = job.target_existed or target_path_exists(settings, job.target_rel_path)
        if existed and not overwrite:
            skipped = count_dest_files(dest_dir)
            _update(
                job_id,
                status="done",
                progress=100,
                message="目标路径已存在，已跳过",
                saved_files=0,
                skipped_files=skipped,
                target_existed=True,
            )
            logger.info(
                "download job_id=%s skipped existing path=%s files=%s",
                job_id,
                job.target_rel_path,
                skipped,
            )
            if job.tag_ids or job.import_remote_tags or job.auto_import_remote_tags:
                run_scan_wait(source="download", changed_paths=[job.target_rel_path])
            _apply_job_tags(job)
            return
        _update(job_id, status="running", progress=5, message="准备下载", target_existed=existed)
        _check_cancel(job_id)
        adapter = get_adapter(job.source, settings)
        target = adapter.resolve_download(job.album_id)
        _check_cancel(job_id)
        cache_dir = job_cache_dir(settings, job_id)
        pre_skipped = 0

        if settings.download_use_mock or str(target.urls[0]).startswith("mock://"):
            pre_skipped = _write_mock_images(cache_dir, job.title, job.album_id, dest_dir, overwrite)
        elif target.kind == "images" and hasattr(adapter, "fetch_download_file"):
            pre_skipped = _write_fetched_images(
                adapter,
                job.album_id,
                len(target.urls),
                cache_dir,
                dest_dir,
                job_id,
                overwrite,
            )
        elif target.kind == "images":
            pre_skipped = _write_images(
                target.urls, cache_dir, dest_dir, job_id, len(target.urls), target.referer, overwrite
            )
        else:
            _write_archive(target, cache_dir, job_id, overwrite, lambda: _check_cancel(job_id))

        move = move_cache_files_to_dest(cache_dir, dest_dir, overwrite=overwrite)
        cleanup_job_cache(cache_dir)
        saved = move.saved
        skipped = move.skipped + pre_skipped
        if saved == 0 and skipped == 0:
            raise ValueError("没有可写入画廊的文件")

        msg = _finish_message(saved, skipped)
        _update(job_id, progress=90, message="触发扫描", saved_files=saved, skipped_files=skipped)
        run_scan_wait(source="download", changed_paths=[job.target_rel_path])
        _apply_job_tags(job)
        _update(
            job_id,
            status="done",
            progress=100,
            message=msg,
            saved_files=saved,
            skipped_files=skipped,
            target_existed=existed,
        )
        logger.info(
            "download job_id=%s done path=%s saved=%s skipped=%s",
            job_id,
            job.target_rel_path,
            saved,
            skipped,
        )
    except DownloadCancelled:
        settings = get_settings()
        cleanup_job_cache(job_cache_dir(settings, job_id))
        _update(job_id, status="failed", progress=0, message="已取消")
        logger.info("download job_id=%s cancelled", job_id)
    except Exception as exc:
        logger.exception("download job_id=%s failed: %s", job_id, exc)
        _update(job_id, status="failed", message=str(exc))
    finally:
        with _lock:
            _running_ids.discard(job_id)
            _force_overwrite.discard(job_id)
            _cancel_ids.discard(job_id)
        if acquired:
            sem.release()
        release_heap()


def _write_mock_images(
    cache_dir: Path, title: str, album_id: str, dest_dir: Path, overwrite: bool
) -> int:
    count = 3
    skipped = 0
    seed_base = int(hashlib.md5(album_id.encode()).hexdigest()[:8], 16)
    for i in range(1, count + 1):
        name = f"{i:03d}.jpg"
        if not overwrite and (dest_dir / name).is_file():
            skipped += 1
            continue
        seed = seed_base + i
        color = ((seed * 40) % 200 + 30, (seed * 70) % 200 + 30, (seed * 110) % 200 + 30)
        img = Image.new("RGB", (800, 1200), color)
        img.save(cache_dir / name, format="JPEG", quality=88)
    (cache_dir / ".mock-source.txt").write_text(f"mock wnacg {album_id} {title}\n", encoding="utf-8")
    return skipped


def _page_file(directory: Path, index: int) -> bool:
    """这一页是否已经有非空图片。缓存和画廊都认。"""
    if not directory.is_dir():
        return False
    stem = f"{index + 1:03d}"
    return any(
        (path := directory / f"{stem}{ext}").is_file() and path.stat().st_size > 0
        for ext in IMAGE_SUFFIXES
    )


def _cache_has_pages(cache_dir: Path) -> bool:
    """缓存里是否已有下完的单页，用于失败后续传而不是整本重下。"""
    if not cache_dir.is_dir():
        return False
    return any(
        item.is_file()
        and not item.name.startswith(".")
        and item.suffix.lower() in IMAGE_SUFFIXES
        and item.stat().st_size > 0
        for item in cache_dir.iterdir()
    )


def _write_fetched_images(
    adapter,
    album_id: str,
    total: int,
    cache_dir: Path,
    dest_dir: Path,
    job_id: str,
    overwrite: bool,
) -> int:
    """按适配器取图。JM 同时下载多张，张数由 download_jm_concurrency 限制，不占用 wnacg 并发。"""
    from app.services.download.transfer import SpeedLimiter

    if total <= 0:
        return 0
    settings = get_settings()
    workers = min(total, _jm_image_limit())
    limiter = SpeedLimiter(settings.download_speed_limit_kbps)
    image_sem = _jm_image_semaphore()
    state_lock = threading.Lock()
    stop = threading.Event()
    failed: list[BaseException] = []
    skipped = done = 0
    logger.info("download pages job_id=%s total=%s concurrency=%s", job_id, total, workers)

    def mark_done(count_skipped: bool) -> None:
        nonlocal skipped, done
        with state_lock:
            if count_skipped:
                skipped += 1
            done += 1
            current = done
        _update(job_id, progress=5 + int(80 * current / total), message=f"下载 {current}/{total}")

    def fetch_one(index: int, client) -> None:
        if stop.is_set():
            return
        try:
            _check_cancel(job_id)
            if not overwrite and _page_file(dest_dir, index):
                mark_done(True)
                return
            if not overwrite and _page_file(cache_dir, index):
                mark_done(False)
                return
            with image_sem:
                if stop.is_set():
                    return
                _check_cancel(job_id)
                data, media = adapter.fetch_download_file(album_id, index, client)
            ext = _guess_ext("", media)
            limiter.wait(len(data))
            (cache_dir / f"{index + 1:03d}{ext}").write_bytes(data)
            mark_done(False)
        except Exception as exc:
            stop.set()
            with state_lock:
                if not failed:
                    failed.append(exc)

    opener = getattr(adapter, "open_download_client", None)
    with opener() if opener else nullcontext() as client:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="jm-page") as pool:
            list(pool.map(lambda index: fetch_one(index, client), range(total)))
    if failed:
        raise failed[0]
    return skipped


def _write_images(
    urls: list[str],
    cache_dir: Path,
    dest_dir: Path,
    job_id: str,
    total: int,
    referer: str | None,
    overwrite: bool,
) -> int:
    from app.services.download.http_client import download_client
    from app.services.download.transfer import SpeedLimiter

    settings = get_settings()
    headers = {"Referer": referer} if referer else {}
    limiter = SpeedLimiter(settings.download_speed_limit_kbps)
    fetched = skipped = 0
    with download_client(settings) as client:
        for idx, url in enumerate(urls, start=1):
            _check_cancel(job_id)
            ext = _guess_ext(url, None)
            name = f"{idx:03d}{ext}"
            if not overwrite and (dest_dir / name).is_file():
                skipped += 1
                continue
            res = client.get(url, headers=headers)
            res.raise_for_status()
            ext = _guess_ext(url, res.headers.get("content-type"))
            name = f"{idx:03d}{ext}"
            limiter.wait(len(res.content))
            (cache_dir / name).write_bytes(res.content)
            fetched += 1
            pct = 5 + int(80 * fetched / max(total, 1))
            _update(job_id, progress=pct, message=f"下载 {fetched}/{total}")
    return skipped


def _write_archive(
    target,
    cache_dir: Path,
    job_id: str,
    overwrite: bool,
    should_cancel,
) -> None:
    from app.services.download.http_client import download_client
    from app.services.download.transfer import (
        ZIP_NAME,
        clear_resume_meta,
        download_file_resumable,
        try_extract_or_none,
    )

    settings = get_settings()
    url = target.urls[0]
    zip_path = cache_dir / ZIP_NAME

    extracted = try_extract_or_none(zip_path, cache_dir, overwrite=overwrite)
    if extracted is not None:
        saved, skipped = extracted
        _update(job_id, progress=75, message="解压中")
        zip_path.unlink(missing_ok=True)
        clear_resume_meta(cache_dir)
        if saved == 0 and skipped == 0:
            raise ValueError("压缩包内没有可用文件")
        return

    partial = zip_path.stat().st_size if zip_path.is_file() else 0
    _update(job_id, progress=15, message=f"续传下载 ({partial // 1024}KB)" if partial else "下载压缩包")

    def on_progress(done: int, total: int | None) -> None:
        should_cancel()
        if total and total > 0:
            pct = 15 + int(55 * done / total)
            msg = f"续传 {done // 1024}KB/{total // 1024}KB" if partial else "下载压缩包"
            _update(job_id, progress=pct, message=msg)

    with download_client(settings) as client:
        download_file_resumable(
            client,
            url,
            target.referer,
            zip_path,
            target.file_key,
            on_progress,
            settings.download_speed_limit_kbps,
            should_cancel=should_cancel,
        )

    _update(job_id, progress=75, message="解压中")
    extracted = try_extract_or_none(zip_path, cache_dir, overwrite=overwrite)
    if extracted is None:
        raise ValueError("压缩包损坏或不完整")
    saved, skipped = extracted
    zip_path.unlink(missing_ok=True)
    clear_resume_meta(cache_dir)
    if saved == 0 and skipped == 0:
        raise ValueError("压缩包内没有可用文件")


def _guess_ext(url: str, content_type: str | None) -> str:
    if content_type and "jpeg" in content_type:
        return ".jpg"
    if content_type and "png" in content_type:
        return ".png"
    if content_type and "webp" in content_type:
        return ".webp"
    if content_type and "gif" in content_type:
        return ".gif"
    m = re.search(r"\.(jpe?g|png|webp|gif)(?:\?|$)", url, re.I)
    return f".{m.group(1).lower()}" if m else ".jpg"
