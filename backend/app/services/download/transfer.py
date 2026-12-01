"""支持 Range 的断点续传下载。"""

import json
import logging
import random
import re
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx

from app.config import get_settings
from app.services.download.http_client import _download_proxy
from app.services.download.types import DownloadCancelled

logger = logging.getLogger(__name__)

RESUME_META = ".resume.json"
ZIP_NAME = "_download.zip"
_CHUNK = 256 * 1024
_RETRYABLE_STATUS = {429, 502, 503, 504}
_MAX_RETRIES = 4
_cdn_sem: threading.Semaphore | None = None
_cdn_sem_size = 0


def _cdn_url_info(url: str) -> tuple[str, bool]:
    from urllib.parse import parse_qs, urlparse

    parsed = urlparse(url)
    return parsed.netloc, "sign" in parse_qs(parsed.query)


def _needs_browser_cdn(url: str) -> bool:
    host, signed = _cdn_url_info(url)
    return signed or host.endswith("wcdn.date")


class SpeedLimiter:
    """按 KB/s 限速，0 表示不限速。"""

    __slots__ = ("_bps", "_bytes", "_t0", "_lock")

    def __init__(self, kbps: int):
        self._bps = kbps * 1024 if kbps > 0 else 0
        self._bytes = 0
        self._t0 = time.monotonic()
        self._lock = threading.Lock()

    def wait(self, nbytes: int) -> None:
        if self._bps <= 0 or nbytes <= 0:
            return
        with self._lock:
            self._bytes += nbytes
            need = self._bytes / self._bps
            spent = time.monotonic() - self._t0
            delay = need - spent if need > spent else 0
        if delay > 0:
            time.sleep(delay)


def parse_total_bytes(content_range: str | None, content_length: str | None, partial: int, status: int) -> int | None:
    if content_range:
        m = re.match(r"bytes \d+-\d+/(\d+)", content_range)
        if m:
            return int(m.group(1))
    if content_length:
        size = int(content_length)
        if status == 206:
            return partial + size
        return size
    return None


def save_resume_meta(cache_dir: Path, data: dict) -> None:
    (cache_dir / RESUME_META).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load_resume_meta(cache_dir: Path) -> dict | None:
    path = cache_dir / RESUME_META
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def clear_resume_meta(cache_dir: Path) -> None:
    (cache_dir / RESUME_META).unlink(missing_ok=True)


def is_job_resumable(cache_dir: Path) -> bool:
    zip_path = cache_dir / ZIP_NAME
    return zip_path.is_file() and zip_path.stat().st_size > 0


def validate_resume_file_key(cache_dir: Path, file_key: str | None) -> bool:
    if not file_key:
        return True
    meta = load_resume_meta(cache_dir)
    if not meta or not meta.get("file_key"):
        return True
    return meta["file_key"] == file_key


def reset_partial_download(cache_dir: Path) -> None:
    (cache_dir / ZIP_NAME).unlink(missing_ok=True)
    clear_resume_meta(cache_dir)


def _cdn_semaphore() -> threading.Semaphore:
    global _cdn_sem, _cdn_sem_size
    size = max(1, get_settings().download_concurrency)
    if _cdn_sem is None or _cdn_sem_size != size:
        _cdn_sem = threading.Semaphore(size)
        _cdn_sem_size = size
    return _cdn_sem


def download_file_resumable(
    client: httpx.Client,
    url: str,
    referer: str | None,
    dest: Path,
    file_key: str | None,
    on_progress: Callable[[int, int | None], None] | None = None,
    speed_limit_kbps: int = 0,
    should_cancel: Callable[[], None] | None = None,
) -> int:
    """下载到 dest，支持断点续传。CDN 限并发 + 错开启动 + 503 重试。"""
    last_err: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            if should_cancel:
                should_cancel()
            if attempt == 0:
                time.sleep(random.uniform(0.3, 2.0))
            with _cdn_semaphore():
                if _needs_browser_cdn(url):
                    return _browser_download_resumable_once(
                        url, referer, dest, file_key, on_progress, speed_limit_kbps, should_cancel
                    )
                return _download_file_resumable_once(
                    client, url, referer, dest, file_key, on_progress, speed_limit_kbps, should_cancel
                )
        except DownloadCancelled:
            raise
        except httpx.HTTPStatusError as exc:
            last_err = exc
            code = exc.response.status_code
            if code not in _RETRYABLE_STATUS or attempt >= _MAX_RETRIES - 1:
                raise
            host, signed = _cdn_url_info(url)
            logger.warning(
                "cdn download HTTP %s attempt %s/%s host=%s signed=%s url=%s",
                code,
                attempt + 1,
                _MAX_RETRIES,
                host,
                signed,
                url[:120],
            )
        except httpx.TransportError as exc:
            last_err = exc
            if attempt >= _MAX_RETRIES - 1:
                raise
            logger.warning("cdn download transport error attempt %s/%s: %s", attempt + 1, _MAX_RETRIES, exc)
        except Exception as exc:
            if isinstance(exc, DownloadCancelled):
                raise
            resp = getattr(exc, "response", None)
            code = getattr(resp, "status_code", None)
            if code in _RETRYABLE_STATUS and attempt < _MAX_RETRIES - 1:
                last_err = exc
                host, signed = _cdn_url_info(url)
                logger.warning(
                    "cdn download HTTP %s attempt %s/%s host=%s signed=%s url=%s",
                    code,
                    attempt + 1,
                    _MAX_RETRIES,
                    host,
                    signed,
                    url[:120],
                )
            else:
                raise
        if attempt < _MAX_RETRIES - 1:
            time.sleep(1.5 * (attempt + 1))
    if last_err:
        raise last_err
    raise RuntimeError("download failed")


def _download_file_resumable_once(
    client: httpx.Client,
    url: str,
    referer: str | None,
    dest: Path,
    file_key: str | None,
    on_progress: Callable[[int, int | None], None] | None = None,
    speed_limit_kbps: int = 0,
    should_cancel: Callable[[], None] | None = None,
) -> int:
    """单次 CDN 下载（无重试）。"""
    limiter = SpeedLimiter(speed_limit_kbps)
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.stat().st_size if dest.is_file() else 0

    if partial > 0 and not validate_resume_file_key(dest.parent, file_key):
        logger.info("resume file_key mismatch, restart download")
        reset_partial_download(dest.parent)
        partial = 0

    headers: dict[str, str] = {"Referer": referer} if referer else {}
    headers["Accept-Encoding"] = "identity"
    if partial > 0:
        headers["Range"] = f"bytes={partial}-"

    with client.stream("GET", url, headers=headers, follow_redirects=True) as res:
        if partial > 0 and res.status_code in {416, 404}:
            reset_partial_download(dest.parent)
            return _download_file_resumable_once(
                client, url, referer, dest, file_key, on_progress, speed_limit_kbps, should_cancel
            )

        if partial > 0 and res.status_code == 200:
            logger.info("server ignored Range, restart download")
            reset_partial_download(dest.parent)
            partial = 0

        mode = "ab" if res.status_code == 206 and partial > 0 else "wb"
        if mode == "wb" and dest.is_file():
            dest.unlink()

        total = parse_total_bytes(
            res.headers.get("content-range"),
            res.headers.get("content-length"),
            partial,
            res.status_code,
        )
        res.raise_for_status()
        done = partial if mode == "ab" else 0

        with dest.open(mode) as f:
            for chunk in res.iter_bytes(chunk_size=_CHUNK):
                if should_cancel:
                    should_cancel()
                limiter.wait(len(chunk))
                f.write(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
                if done % (_CHUNK * 8) < _CHUNK:
                    save_resume_meta(
                        dest.parent,
                        {
                            "url": url,
                            "referer": referer,
                            "file_key": file_key,
                            "downloaded": done,
                            "total": total,
                        },
                    )

    save_resume_meta(
        dest.parent,
        {"url": url, "referer": referer, "file_key": file_key, "downloaded": done, "total": total or done},
    )
    return done


def _browser_download_resumable_once(
    url: str,
    referer: str | None,
    dest: Path,
    file_key: str | None,
    on_progress: Callable[[int, int | None], None] | None = None,
    speed_limit_kbps: int = 0,
    should_cancel: Callable[[], None] | None = None,
) -> int:
    """wcdn.date 签名链使用 Chrome 指纹下载，绕过 Cloudflare。"""
    from curl_cffi import requests as cf_requests

    limiter = SpeedLimiter(speed_limit_kbps)
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.stat().st_size if dest.is_file() else 0

    if partial > 0 and not validate_resume_file_key(dest.parent, file_key):
        logger.info("resume file_key mismatch, restart download")
        reset_partial_download(dest.parent)
        partial = 0

    headers: dict[str, str] = {"Referer": referer, "Accept-Encoding": "identity"} if referer else {"Accept-Encoding": "identity"}
    if partial > 0:
        headers["Range"] = f"bytes={partial}-"

    proxy = _download_proxy(get_settings())
    proxies = {"http": proxy, "https": proxy} if proxy else None
    res = cf_requests.get(
        url,
        headers=headers,
        impersonate="chrome",
        proxies=proxies,
        timeout=300,
        stream=True,
        allow_redirects=True,
    )

    if partial > 0 and res.status_code in {416, 404}:
        reset_partial_download(dest.parent)
        return _browser_download_resumable_once(
            url, referer, dest, file_key, on_progress, speed_limit_kbps, should_cancel
        )

    if partial > 0 and res.status_code == 200:
        logger.info("server ignored Range, restart download")
        reset_partial_download(dest.parent)
        partial = 0

    mode = "ab" if res.status_code == 206 and partial > 0 else "wb"
    if mode == "wb" and dest.is_file():
        dest.unlink()

    total = parse_total_bytes(
        res.headers.get("content-range"),
        res.headers.get("content-length"),
        partial,
        res.status_code,
    )
    if res.status_code >= 400:
        res.raise_for_status()

    done = partial if mode == "ab" else 0
    with dest.open(mode) as f:
        for chunk in res.iter_content(chunk_size=_CHUNK):
            if not chunk:
                continue
            if should_cancel:
                should_cancel()
            limiter.wait(len(chunk))
            f.write(chunk)
            done += len(chunk)
            if on_progress:
                on_progress(done, total)
            if done % (_CHUNK * 8) < _CHUNK:
                save_resume_meta(
                    dest.parent,
                    {
                        "url": url,
                        "referer": referer,
                        "file_key": file_key,
                        "downloaded": done,
                        "total": total,
                    },
                )

    save_resume_meta(
        dest.parent,
        {"url": url, "referer": referer, "file_key": file_key, "downloaded": done, "total": total or done},
    )
    return done


def extract_zip_to_dir(zip_path: Path, dest_dir: Path, *, overwrite: bool = True) -> tuple[int, int]:
    saved = skipped = 0
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            if name.endswith("/"):
                continue
            base = Path(name).name
            if not base or base.startswith("."):
                continue
            out = dest_dir / base
            if out.exists() and not overwrite:
                skipped += 1
                continue
            with zf.open(name) as src, out.open("wb") as dst:
                dst.write(src.read())
            saved += 1
    return saved, skipped


def try_extract_or_none(zip_path: Path, dest_dir: Path, *, overwrite: bool = True) -> tuple[int, int] | None:
    if not zip_path.is_file() or not zipfile.is_zipfile(zip_path):
        return None
    try:
        with zipfile.ZipFile(zip_path) as zf:
            if zf.testzip() is not None:
                return None
        return extract_zip_to_dir(zip_path, dest_dir, overwrite=overwrite)
    except (zipfile.BadZipFile, OSError):
        return None
