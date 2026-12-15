"""目录的系列标记：规则建议、人工确认写入，以及下载路径推荐。"""

import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.constants import ALBUM, BOTH, CONTAINER, SERIES_MARK_NOT, SERIES_MARK_SERIES
from app.db.models import Node
from app.utils.natural_sort import natural_sort_key

logger = logging.getLogger(__name__)

FOLDER_TYPES = (CONTAINER, BOTH)
CHAPTER_TYPES = (ALBUM, BOTH)
_NAME_LIMIT = 12

_BRACKET_RE = re.compile(r"[\[【\(（]([^\]】\)）]*)[\]】\)）]")
_NOISE_RE = re.compile(
    r"(汉化|翻訳|翻譯|翻译|無修正|无修正|全彩|DL版|扫图|掃圖|中國語|中国語|中文|英訳|個人漢化|个人汉化)",
    re.IGNORECASE,
)
_EVENT_RE = re.compile(r"^(?:C\d+|COMITIA\d*|FF\d+)$", re.IGNORECASE)
_CHAPTER_CORE = (
    r"(?:"
    r"第\s*\d+\s*[话話章卷集回部篇]?"
    r"|第\s*[一二三四五六七八九十百千零〇两]+\s*[话話章卷集回部篇]?"
    r"|(?:ch|ep|vol|chapter|episode)\.?\s*\d+"
    r"|\d+\s*[话話章卷集回部篇]"
    r"|\d+"
    r"|[上中下]"
    r"|\(\d+\)|（\d+）"
    r")"
)
_CHAPTER_ONLY = re.compile(rf"^{_CHAPTER_CORE}$", re.IGNORECASE)
_CHAPTER_SUFFIX = re.compile(rf"(?:[\s_\-·.．]+){_CHAPTER_CORE}$", re.IGNORECASE)
_CHAPTER_ATTACHED = re.compile(
    r"(?:第\s*\d+\s*[话話章卷集回部篇]?"
    r"|第\s*[一二三四五六七八九十百千零〇两]+\s*[话話章卷集回部篇]?"
    r"|(?:ch|ep|vol|chapter|episode)\.?\s*\d+"
    r"|\d+\s*[话話章卷集回部篇]"
    r"|\(\d+\)|（\d+）)$",
    re.IGNORECASE,
)
_IDENTITY_NOISE = re.compile(r"[\s_\-·.．!！?？~～'\"“”‘’]+")


@dataclass(frozen=True)
class SeriesCandidate:
    """一条待确认的系列目录。"""

    node_id: int
    name: str
    path: str
    chapter_count: int
    chapter_names: tuple[str, ...]


@dataclass(frozen=True)
class SeriesPathMatch:
    """下载标题可能落入的已标系列目录。"""

    node_id: int
    name: str
    path: str


def _prepare(name: str) -> str:
    text = unicodedata.normalize("NFKC", name or "")

    def repl(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if not inner or _NOISE_RE.search(inner) or _EVENT_RE.match(inner):
            return " "
        return match.group(0)

    text = _BRACKET_RE.sub(repl, text)
    return re.sub(r"\s+", " ", text).strip()


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def strip_chapter_suffix(text: str) -> str:
    """去掉末尾的章节标记。整段就是章节号时返回空字符串。"""
    current = _squash(text)
    while current:
        if _CHAPTER_ONLY.match(current):
            return ""
        suffix = _CHAPTER_SUFFIX.search(current)
        if suffix:
            current = _squash(current[: suffix.start()])
            continue
        attached = _CHAPTER_ATTACHED.search(current)
        if attached and attached.start() > 0:
            current = _squash(current[: attached.start()])
            continue
        break
    return current


def normalize_identity(text: str) -> str:
    """比较用的作品名：全角转半角，去掉空白和标点。"""
    folded = unicodedata.normalize("NFKC", text or "").lower()
    return _IDENTITY_NOISE.sub("", folded)


def work_stem(name: str) -> str:
    """去掉噪声括号和章节号后的作品名。太短则视为没有作品名。"""
    stem = normalize_identity(strip_chapter_suffix(_prepare(name)))
    if len(stem) < 2:
        return ""
    return stem


def is_chapter_like(child_name: str, parent_name: str) -> bool:
    """子目录名是章节号，或是父目录名再加章节后缀。"""
    text = _prepare(child_name)
    if _CHAPTER_ONLY.match(text):
        return True
    rest = strip_chapter_suffix(text)
    if rest == text:
        return False
    parent_stem = normalize_identity(_prepare(parent_name))
    if not parent_stem:
        return False
    return normalize_identity(rest) == parent_stem


def _children_by_parent(nodes: list[Node]) -> dict[int | None, list[Node]]:
    grouped: dict[int | None, list[Node]] = defaultdict(list)
    for node in nodes:
        grouped[node.parent_id].append(node)
    return grouped


def _chapter_albums(children: list[Node], parent_name: str) -> list[Node]:
    albums = [child for child in children if child.node_type in CHAPTER_TYPES]
    if len(albums) < 2 or len(albums) * 2 <= len(children):
        return []
    matched = [child for child in albums if is_chapter_like(child.name, parent_name)]
    if len(matched) < 2 or len(matched) * 2 < len(albums):
        return []
    return matched


def suggest_series(db: Session) -> list[SeriesCandidate]:
    """只检查还没打标的文件夹。已标系列或不是系列的目录不再出现。"""
    nodes = db.query(Node).all()
    grouped = _children_by_parent(nodes)
    items: list[SeriesCandidate] = []
    for node in nodes:
        if node.series_mark is not None or node.node_type not in FOLDER_TYPES:
            continue
        matched = _chapter_albums(grouped.get(node.id, []), node.name)
        if not matched:
            continue
        names = tuple(sorted((child.name for child in matched), key=natural_sort_key))
        items.append(
            SeriesCandidate(
                node_id=node.id,
                name=node.name,
                path=node.path,
                chapter_count=len(names),
                chapter_names=names[:_NAME_LIMIT],
            )
        )
    items.sort(key=lambda item: natural_sort_key(item.path))
    logger.info("series suggest candidates=%s", len(items))
    return items


def apply_series_marks(db: Session, ids: list[int], mark: str | None) -> tuple[int, int]:
    """把文件夹标成系列、不是系列，或清回未标。相册和缺失 id 计入跳过。"""
    if mark not in (None, SERIES_MARK_SERIES, SERIES_MARK_NOT):
        raise ValueError("mark 无效")
    updated = skipped = 0
    seen: set[int] = set()
    for node_id in ids:
        if node_id in seen:
            continue
        seen.add(node_id)
        node = db.get(Node, node_id)
        if node is None or node.node_type not in FOLDER_TYPES:
            skipped += 1
            continue
        node.series_mark = mark
        updated += 1
    db.commit()
    logger.info(
        "series mark apply updated=%s skipped=%s mark=%s result=%s",
        updated,
        skipped,
        mark or "clear",
        "SUCCESS",
    )
    return updated, skipped


def mark_series_children(db: Session, parent_id: int | None, mark: str) -> int:
    """给某个目录的直接子文件夹打标。相册子节点不动。"""
    if mark not in (SERIES_MARK_SERIES, SERIES_MARK_NOT):
        raise ValueError("mark 无效")
    if parent_id is not None and db.get(Node, parent_id) is None:
        raise LookupError("目录不存在")
    query = db.query(Node).filter(Node.node_type.in_(FOLDER_TYPES))
    if parent_id is None:
        query = query.filter(Node.parent_id.is_(None))
    else:
        query = query.filter(Node.parent_id == parent_id)
    rows = query.all()
    for row in rows:
        row.series_mark = mark
    db.commit()
    logger.info(
        "series mark children parent_id=%s updated=%s mark=%s result=%s",
        parent_id,
        len(rows),
        mark,
        "SUCCESS",
    )
    return len(rows)


def _common_stem(names: list[str]) -> str:
    stems = [work_stem(name) for name in names]
    nonempty = [stem for stem in stems if stem]
    if not nonempty or len(set(nonempty)) != 1:
        return ""
    return nonempty[0]


def recommend_series_paths(db: Session, titles: list[str]) -> list[SeriesPathMatch]:
    """已标为系列的目录里，找出和全部标题都能对上的那些。"""
    stems = [work_stem(title) for title in titles]
    stems = [stem for stem in stems if stem]
    if not stems:
        logger.info("series path recommend titles=%s matches=%s", len(titles), 0)
        return []
    nodes = db.query(Node).all()
    grouped = _children_by_parent(nodes)
    matches: list[SeriesPathMatch] = []
    for node in nodes:
        if node.series_mark != SERIES_MARK_SERIES or node.node_type not in FOLDER_TYPES:
            continue
        folder_stem = work_stem(node.name)
        children = grouped.get(node.id, [])
        chapter_names = [child.name for child in children if child.node_type in CHAPTER_TYPES]
        common = _common_stem(chapter_names)
        same_folder = bool(folder_stem) and all(stem == folder_stem for stem in stems)
        same_chapters = bool(common) and all(stem == common for stem in stems)
        if same_folder or same_chapters:
            matches.append(SeriesPathMatch(node_id=node.id, name=node.name, path=node.path))
    matches.sort(key=lambda item: natural_sort_key(item.path))
    logger.info("series path recommend titles=%s matches=%s", len(titles), len(matches))
    return matches
