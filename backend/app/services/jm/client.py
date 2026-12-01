"""按 JM 号查询漫画标题、页数、封面和内页。

网页 https://18comic.vip/album/{id} 当前会被 Cloudflare 拦截，
这里走同一站点的数据接口，页面上仍按 18comic.vip 的 JM 号查询。
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass

import httpx
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.config import Settings, get_settings
from app.services.jm.scramble import descramble_bytes, segment_count

logger = logging.getLogger(__name__)

SITE_ORIGIN = "https://18comic.vip"
APP_VERSION = "2.1.14"
TOKEN_SECRET = "185Hcomic3PAPP7R"
SCRAMBLE_SECRET = "18comicAPPContent"
DEFAULT_SCRAMBLE_ID = 220980
_DOMAIN_LIST_SECRET = "diosfjckwpqpdfjkvnqQjsik"
_DOMAIN_LIST_URLS = (
    "https://rup4a04-c01.tos-ap-southeast-1.bytepluses.com/newsvr-2025.txt",
    "https://rup4a04-c02.tos-cn-hongkong.bytepluses.com/newsvr-2025.txt",
    "https://rup4a04-c03.tos-cn-beijing.bytepluses.com.cn/newsvr-2025.txt",
)
_DOMAIN_LIST_TTL_SECONDS = 6 * 60 * 60
_DOMAIN_LIST_RETRY_SECONDS = 10 * 60
FALLBACK_IMAGE_HOSTS = (
    "https://cdn-msp.jmapiproxy1.cc",
    "https://cdn-msp.jmapiproxy2.cc",
    "https://cdn-msp2.jmapiproxy2.cc",
)
_ID_RE = re.compile(r"^(?:jm)?(\d+)$", re.IGNORECASE)
_SCRAMBLE_RE = re.compile(r"var scramble_id = (\d+);")
_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 9; wv) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Version/4.0 Chrome/91.0.4472.114 Mobile Safari/537.36"
)

_lock = threading.Lock()
_cache: dict[str, JmAlbum] = {}
_api_domain: str | None = None
_image_host_cache: tuple[str, ...] | None = None
_dynamic_domains: tuple[str, ...] = ()
_dynamic_until = 0.0
_dynamic_lock = threading.Lock()


class JmLookupError(Exception):
    """查询失败。status_code 直接回给接口。"""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class JmChapter:
    """合集中的一话。"""

    id: str
    index: int
    name: str


@dataclass(frozen=True)
class JmAlbum:
    """一次查询的结果，图片地址由接口再代理。"""

    album_id: str
    title: str
    page_count: int
    tags: tuple[str, ...]
    chapters: tuple[JmChapter, ...]
    photo_id: str
    images: tuple[str, ...]
    scramble_id: int
    image_hosts: tuple[str, ...]
    cover_id: str

    @property
    def cover_path(self) -> str:
        return f"/api/jm/cover?id={self.album_id}"


def parse_series_chapters(series: object) -> tuple[JmChapter, ...]:
    """专辑接口 series 字段转成章节列表。单本的 series 为空。"""
    if not isinstance(series, list):
        return ()
    chapters: list[JmChapter] = []
    for item in series:
        if not isinstance(item, dict):
            continue
        chapter_id = str(item.get("id") or "").strip()
        if not chapter_id:
            continue
        index = int(item.get("sort") or len(chapters) + 1)
        name = str(item.get("name") or "").strip() or f"第{index}話"
        chapters.append(JmChapter(id=chapter_id, index=index, name=name))
    return tuple(chapters)


def tag_names(payload: dict) -> tuple[str, ...]:
    """专辑接口的 tags 可能是字符串列表，章节接口有时是空格分隔的字符串。"""
    raw = payload.get("tags") or []
    if isinstance(raw, str):
        raw = [part for part in raw.replace("，", " ").split() if part]
    names: list[str] = []
    for item in raw:
        name = str(item).strip()
        if name and name not in names:
            names.append(name)
    return tuple(names)


def chapter_image_count(raw_id: str, settings: Settings | None = None) -> int:
    """只取某一话的图片张数，供合集目录展示。"""
    photo_id = normalize_jm_id(raw_id)
    with _http_client(settings or get_settings()) as client:
        chapter = _api_json(client, "/chapter", {"id": photo_id})
    images = chapter.get("images") or []
    return len(images) if isinstance(images, list) else 0


def normalize_jm_id(raw: str) -> str:
    """去掉用户可能带上的 jm 前缀，只留数字号。"""
    matched = _ID_RE.fullmatch((raw or "").strip())
    if not matched:
        raise JmLookupError("JM 号应为数字，例如 621947", 400)
    return matched.group(1)


def lookup_album(raw_id: str, settings: Settings | None = None) -> JmAlbum:
    """查询漫画。同一进程内按 JM 号缓存，供封面和预览复用。"""
    album_id = normalize_jm_id(raw_id)
    with _lock:
        cached = _cache.get(album_id)
    if cached:
        return cached
    started = time.time()
    logger.info("jm lookup start, albumId=%s", album_id)
    try:
        album = _fetch_album(album_id, settings or get_settings())
    except JmLookupError:
        logger.warning(
            "jm lookup failed, albumId=%s, costMs=%s",
            album_id,
            int((time.time() - started) * 1000),
        )
        raise
    except Exception as exc:
        logger.error(
            "jm lookup error, albumId=%s, costMs=%s",
            album_id,
            int((time.time() - started) * 1000),
            exc_info=exc,
        )
        raise JmLookupError("查询失败，请检查网络或代理") from exc
    with _lock:
        _cache[album_id] = album
    logger.info(
        "jm lookup ok, albumId=%s, pageCount=%s, costMs=%s",
        album_id,
        album.page_count,
        int((time.time() - started) * 1000),
    )
    return album


def fetch_cover_bytes(raw_id: str, settings: Settings | None = None) -> tuple[bytes, str]:
    """拉取封面原图。封面不打乱。"""
    album = lookup_album(raw_id, settings)
    paths = (f"/media/albums/{album.cover_id}.jpg", f"/media/albums/{album.cover_id}_3x4.jpg")
    with _http_client(settings or get_settings()) as client:
        last: Exception | None = None
        for path in paths:
            try:
                return _download(client, album.image_hosts, path)
            except JmLookupError as exc:
                last = exc
        raise last or JmLookupError("封面获取失败")


def fetch_preview_bytes(
    raw_id: str,
    index: int,
    settings: Settings | None = None,
    client: httpx.Client | None = None,
) -> tuple[bytes, str]:
    """拉取一张预览并还原打乱的横条。传入 client 时复用同一条连接。"""
    album = lookup_album(raw_id, settings)
    if index < 0 or index >= len(album.images):
        raise JmLookupError("没有这张预览", 404)
    filename = album.images[index]
    stem, _, suffix = filename.rpartition(".")
    stem = stem or filename
    number = 0 if suffix.lower() == "gif" else segment_count(album.scramble_id, int(album.photo_id), stem)
    path = f"/media/photos/{album.photo_id}/{filename}"

    def load(active: httpx.Client) -> tuple[bytes, str]:
        data, media = _download(active, album.image_hosts, path)
        if number <= 0:
            return data, media
        return descramble_bytes(data, number), "image/jpeg"

    if client is not None:
        return load(client)
    with _http_client(settings or get_settings()) as owned:
        return load(owned)


def open_image_client(settings: Settings | None = None) -> httpx.Client:
    """整本下载共用的图片连接，连接池大小跟随 JM 并发。"""
    active = settings or get_settings()
    return _http_client(active, connections=max(1, active.download_jm_concurrency))


def _fetch_album(album_id: str, settings: Settings) -> JmAlbum:
    with _http_client(settings) as client:
        album = _api_json(client, "/album", {"id": album_id})
        title = str(album.get("name") or "").strip()
        if not title:
            raise JmLookupError("没有找到这个 JM 号", 404)
        series_id = str(album.get("series_id") or "0")
        cover_id = album_id
        detail = album
        # 传入的是章节号时，标题、封面和标签用所属本子
        if series_id not in {"0", "", album_id}:
            parent = _api_json(client, "/album", {"id": series_id})
            parent_title = str(parent.get("name") or "").strip()
            if parent_title:
                title = parent_title
                cover_id = series_id
                detail = parent
            photo_id = album_id
        else:
            series = album.get("series") or []
            photo_id = str(series[0].get("id")) if series and isinstance(series[0], dict) else album_id
        chapter = _api_json(client, "/chapter", {"id": photo_id})
        owns_series = series_id in {"0", "", album_id}
        chapters = parse_series_chapters(detail.get("series")) if owns_series else ()
        images = tuple(str(item) for item in (chapter.get("images") or []) if item)
        page_count = len(images)
        return JmAlbum(
            album_id=album_id,
            title=title,
            page_count=page_count,
            tags=tag_names(detail),
            chapters=chapters,
            photo_id=photo_id,
            images=images,
            scramble_id=_scramble_id(client, photo_id),
            image_hosts=_image_hosts(client),
            cover_id=cover_id,
        )


def _api_json(client: httpx.Client, path: str, params: dict[str, str]) -> dict:
    global _api_domain
    last_status = 0
    for domain in _domain_order():
        ts = str(int(time.time()))
        try:
            res = client.get(f"https://{domain}{path}", params=params, headers=_token_headers(ts, TOKEN_SECRET))
        except httpx.HTTPError as exc:
            logger.warning("jm api failed, domain=%s, path=%s, error=%s", domain, path, exc)
            continue
        last_status = res.status_code
        if res.status_code != 200:
            continue
        try:
            body = res.json()
            data = body.get("data")
            if body.get("code") != 200 or not isinstance(data, str):
                continue
            payload = json.loads(_decrypt(data, ts))
        except (json.JSONDecodeError, ValueError, KeyError) as exc:
            logger.warning("jm api decode failed, domain=%s, path=%s, error=%s", domain, path, exc)
            continue
        if isinstance(payload, dict):
            _api_domain = domain
            return payload
    if last_status == 404:
        raise JmLookupError("没有找到这个 JM 号", 404)
    raise JmLookupError("查询失败，请检查网络或代理")


def _scramble_id(client: httpx.Client, photo_id: str) -> int:
    ts = str(int(time.time()))
    params = {
        "id": photo_id,
        "mode": "vertical",
        "page": "0",
        "app_img_shunt": "1",
        "express": "off",
        "v": ts,
    }
    for domain in _domain_order():
        try:
            res = client.get(
                f"https://{domain}/chapter_view_template",
                params=params,
                headers=_token_headers(ts, SCRAMBLE_SECRET),
            )
        except httpx.HTTPError:
            continue
        matched = _SCRAMBLE_RE.search(res.text or "")
        if matched:
            return int(matched.group(1))
    return DEFAULT_SCRAMBLE_ID


def _image_hosts(client: httpx.Client) -> tuple[str, ...]:
    global _image_host_cache
    if _image_host_cache:
        return _image_host_cache
    hosts: list[str] = []
    try:
        setting = _api_json(client, "/setting", {})
        host = str(setting.get("img_host") or "").rstrip("/")
        if host:
            hosts.append(host)
    except JmLookupError as exc:
        logger.warning("jm image host unavailable, error=%s", exc.message)
    for host in FALLBACK_IMAGE_HOSTS:
        if host not in hosts:
            hosts.append(host)
    _image_host_cache = tuple(hosts)
    return _image_host_cache


def _download(client: httpx.Client, hosts: tuple[str, ...], path: str) -> tuple[bytes, str]:
    headers = {
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        "Referer": f"{SITE_ORIGIN}/",
        "User-Agent": _USER_AGENT,
    }
    for host in hosts:
        try:
            res = client.get(f"{host}{path}", headers=headers)
        except httpx.HTTPError:
            continue
        if res.status_code == 200 and res.content:
            media = (res.headers.get("content-type") or "image/jpeg").split(";")[0].strip()
            return res.content, media or "image/jpeg"
    raise JmLookupError("图片获取失败")


def _host_only(raw: str) -> str:
    """去掉协议和路径，只留主机名。"""
    text = (raw or "").strip()
    text = text.removeprefix("https://").removeprefix("http://")
    return text.split("/")[0].strip()


def _decode_domain_list(text: str) -> tuple[str, ...]:
    """解开 jmcomic 发布的加密域名清单，读取 Server 里的接口域名。"""
    payload = text.lstrip("\ufeff").strip()
    while payload and ord(payload[0]) > 127:
        payload = payload[1:]
    raw = base64.b64decode(payload)
    key = hashlib.md5(_DOMAIN_LIST_SECRET.encode()).hexdigest().encode()
    decryptor = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    plain = decryptor.update(raw) + decryptor.finalize()
    if not plain:
        raise ValueError("empty jm domain list")
    data = json.loads(plain[: -plain[-1]])
    hosts: list[str] = []
    for item in data.get("Server") or []:
        host = _host_only(str(item))
        if host and host not in hosts:
            hosts.append(host)
    return tuple(hosts)


def _fetch_dynamic_api_domains() -> tuple[str, ...]:
    """三份清单有一份解开即可。失败不抛出，调用方继续用已有域名。"""
    started = time.time()
    settings = get_settings()
    proxy = settings.download_proxy if settings.download_proxy_enabled and settings.download_proxy else None
    try:
        with httpx.Client(
            proxy=proxy,
            trust_env=proxy is None,
            timeout=httpx.Timeout(8.0, connect=5.0),
            follow_redirects=True,
        ) as client:
            for url in _DOMAIN_LIST_URLS:
                try:
                    res = client.get(url)
                except httpx.HTTPError as exc:
                    logger.warning("jm domain list failed, url=%s, error=%s", url, exc)
                    continue
                if res.status_code != 200 or not res.text:
                    continue
                try:
                    hosts = _decode_domain_list(res.text)
                except (ValueError, json.JSONDecodeError, KeyError) as exc:
                    logger.warning("jm domain list decode failed, url=%s, error=%s", url, exc)
                    continue
                if hosts:
                    logger.info(
                        "jm domain list loaded, count=%s, costMs=%s",
                        len(hosts),
                        int((time.time() - started) * 1000),
                    )
                    return hosts
    except Exception as exc:
        logger.warning("jm domain list unavailable, error=%s", exc)
    logger.warning("jm domain list empty, costMs=%s", int((time.time() - started) * 1000))
    return ()


def _dynamic_api_domains() -> tuple[str, ...]:
    """内存缓存动态域名。成功保留数小时，失败短时间后再试，并沿用上一次的结果。"""
    global _dynamic_domains, _dynamic_until
    now = time.time()
    with _dynamic_lock:
        if now < _dynamic_until:
            return _dynamic_domains
    hosts = _fetch_dynamic_api_domains()
    with _dynamic_lock:
        if hosts:
            _dynamic_domains = hosts
            _dynamic_until = time.time() + _DOMAIN_LIST_TTL_SECONDS
        else:
            _dynamic_until = time.time() + _DOMAIN_LIST_RETRY_SECONDS
        return _dynamic_domains


def _domain_order() -> list[str]:
    """上次连通的域名、配置域名、动态清单。不再使用写死的备用域名。"""
    configured = _host_only(get_settings().download_jm_api_domain)
    ordered: list[str] = []
    for item in (_api_domain, configured, *_dynamic_api_domains()):
        if item and item not in ordered:
            ordered.append(item)
    return ordered


def _token_headers(ts: str, secret: str) -> dict[str, str]:
    token = hashlib.md5(f"{ts}{secret}".encode()).hexdigest()
    return {
        "token": token,
        "tokenparam": f"{ts},{APP_VERSION}",
        "user-agent": _USER_AGENT,
        "accept": "*/*",
    }


def _decrypt(data: str, ts: str) -> str:
    """接口 data 是 AES-ECB，密钥为 md5(时间戳+密钥) 的十六进制字符串。"""
    raw = base64.b64decode(data)
    key = hashlib.md5(f"{ts}{TOKEN_SECRET}".encode()).hexdigest().encode()
    decryptor = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    plain = decryptor.update(raw) + decryptor.finalize()
    if not plain:
        raise ValueError("empty jm payload")
    return plain[: -plain[-1]].decode("utf-8")


def _http_client(settings: Settings, connections: int | None = None) -> httpx.Client:
    proxy = settings.download_proxy if settings.download_proxy_enabled and settings.download_proxy else None
    limits = (
        httpx.Limits(max_connections=connections, max_keepalive_connections=connections)
        if connections is not None
        else None
    )
    return httpx.Client(
        proxy=proxy,
        trust_env=proxy is None,
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
        limits=limits or httpx.Limits(),
    )
