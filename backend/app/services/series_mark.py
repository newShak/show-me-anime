"""目录的系列标记：规则建议、人工确认写入，以及下载路径推荐。"""

import difflib
import html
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
_COVER_LIMIT = 6

_OPEN_BRACKETS = "[【(（"
_CLOSE_BRACKETS = "]】)）"
_NOISE_RE = re.compile(
    r"(汉化|漢化|翻訳|翻譯|翻译|中譯|中译|無修正|无修正|全彩|DL版|扫图|掃圖|中國語|中国語|中文|英訳|個人漢化|个人汉化)",
    re.IGNORECASE,
)
_EVENT_RE = re.compile(r"^(?:C\d+|COMITIA\d*|FF\d+)$", re.IGNORECASE)
_CHAPTER_UNITS = "话話章卷集回部篇花"
_DIGITS = r"\d+(?:\.\d+)?"
_NUMBER = rf"(?:{_DIGITS}|[一二三四五六七八九十百千零〇两]+)"
_RANGE_SEP = "[-–—~〜至]"
_RANGE = rf"(?:\s*{_RANGE_SEP}\s*{_DIGITS})?"
_RANGE_CORE = rf"{_DIGITS}\s*{_RANGE_SEP}\s*{_DIGITS}"
_BOUNDARY = r"[\s_\-–—~〜·.．:：/／|｜、,，。!?;；・\[\]【】()（）「」『』]"
_CHAPTER_CORE = (
    r"(?:"
    rf"第\s*{_NUMBER}\s*{_RANGE}\s*[{_CHAPTER_UNITS}]?"
    rf"|(?:ch|ep|vol|chapter|episode)\.?\s*{_DIGITS}{_RANGE}"
    rf"|{_DIGITS}{_RANGE}\s*[{_CHAPTER_UNITS}]"
    rf"|{_RANGE_CORE}"
    rf"|{_DIGITS}"
    r"|[上中下]巻?"
    r"|\(\d+\)|（\d+）"
    r")"
)
_CHAPTER_ONLY = re.compile(rf"^{_CHAPTER_CORE}$", re.IGNORECASE)
_CHAPTER_SUFFIX = re.compile(rf"(?:[\s_\-·.．・]+){_CHAPTER_CORE}$", re.IGNORECASE)
_CHAPTER_ATTACHED = re.compile(
    rf"(?:第\s*{_NUMBER}\s*{_RANGE}\s*[{_CHAPTER_UNITS}]?"
    rf"|(?:ch|ep|vol|chapter|episode)\.?\s*{_DIGITS}{_RANGE}"
    rf"|{_DIGITS}{_RANGE}\s*[{_CHAPTER_UNITS}]"
    rf"|{_RANGE_CORE}"
    r"|[上中下]巻"
    r"|\(\d+\)|（\d+）)$",
    re.IGNORECASE,
)
_CHAPTER_PREFIX = re.compile(
    rf"^(?:第\s*{_NUMBER}\s*{_RANGE}\s*[{_CHAPTER_UNITS}]"
    rf"|(?:ch|ep|vol|chapter|episode)\.?\s*{_DIGITS}{_RANGE}"
    rf"|{_DIGITS}{_RANGE}\s*[{_CHAPTER_UNITS}]"
    r"|[上中下]巻)"
    rf"(?=$|{_BOUNDARY})",
    re.IGNORECASE,
)
# 删除显式章节号（含范围、卷），但不删除单独出现的纯数字，
# 避免把作品名里的普通数字一起删掉。
_CHAPTER_MARK = re.compile(
    rf"(?:第\s*{_NUMBER}\s*{_RANGE}\s*[{_CHAPTER_UNITS}]?"
    rf"|(?:ch|ep|vol|chapter|episode)\.?\s*{_DIGITS}{_RANGE}"
    rf"|{_DIGITS}{_RANGE}\s*[{_CHAPTER_UNITS}]"
    rf"|{_RANGE_CORE}"
    r"|[上中下]巻)",
    re.IGNORECASE,
)
_VOLUME_MARK = re.compile(
    rf"(?:^|(?<={_BOUNDARY}))[上中下]巻?(?=$|{_BOUNDARY})"
)
_BARE_NUMBER_ONLY = re.compile(rf"^\s*[\(（]?{_DIGITS}[\)）]?\s*$")
_IDENTITY_NOISE = re.compile(
    r"[\s_\-–—·.．!！?？~～'\"“”‘’「」『』|｜/／:：,，、。♡♥&＆]+"
)
_LEADING_NOISE = re.compile(r"^[\s_\-–—~〜·.．:：/／|｜、,，]+")
_EDGE = " -–—~〜·.．・:：/／|｜、,，"
_COLLECTION_RE = re.compile(r"(?:系列合集|系列|合集|シリーズ|collection|コレクション)", re.IGNORECASE)
_TRAILING_COLLECTION_RE = re.compile(
    r"(?:系列合集|系列|合集|シリーズ|collection|コレクション|總集篇|総集編|总集篇|番外編|番外)\s*$",
    re.IGNORECASE,
)
_DIGIT_RE = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class SeriesCover:
    """建议清单里展示的一话封面。"""

    node_id: int
    name: str
    cover_rel_path: str | None


@dataclass(frozen=True)
class SeriesCandidate:
    """一条待确认的系列目录。"""

    node_id: int
    name: str
    display_name: str | None
    path: str
    chapter_count: int
    chapter_names: tuple[str, ...]
    covers: tuple[SeriesCover, ...]


@dataclass(frozen=True)
class SeriesPathMatch:
    """下载标题可能落入的已标系列目录。"""

    node_id: int
    name: str
    display_name: str | None
    path: str


def _prepare(name: str) -> str:
    text = unicodedata.normalize("NFKC", html.unescape(name or ""))
    parts: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        char = text[index]
        if char not in _OPEN_BRACKETS:
            parts.append(char)
            index += 1
            continue
        depth = 1
        cursor = index + 1
        while cursor < size and depth:
            if text[cursor] in _OPEN_BRACKETS:
                depth += 1
            elif text[cursor] in _CLOSE_BRACKETS:
                depth -= 1
            cursor += 1
        if depth:
            # 名字可能被截断在括号里，后面的内容都不可信。
            parts.append(" ")
            break
        group = text[index:cursor]
        inner = text[index + 1 : cursor - 1].strip()
        if not inner or _NOISE_RE.search(inner) or _EVENT_RE.match(inner):
            parts.append(" ")
        else:
            parts.append(group)
        index = cursor
    return re.sub(r"\s+", " ", "".join(parts)).strip().strip(_EDGE)


def _strip_brackets(text: str) -> str:
    """去掉所有括号段（含嵌套、截断括号），常用于只看章节号和作品名。"""
    parts: list[str] = []
    depth = 0
    for char in text:
        if char in _OPEN_BRACKETS:
            depth += 1
            parts.append(" ")
        elif char in _CLOSE_BRACKETS:
            if depth:
                depth -= 1
            parts.append(" ")
        elif depth == 0:
            parts.append(char)
    return _squash("".join(parts))


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def strip_chapter_suffix(text: str) -> str:
    """去掉末尾的章节标记。整段就是章节号时返回空字符串。"""
    current = _squash(text)
    while current:
        if _CHAPTER_ONLY.match(current):
            return ""
        attached = _CHAPTER_ATTACHED.search(current)
        if attached and attached.start() > 0:
            current = _squash(current[: attached.start()])
            continue
        suffix = _CHAPTER_SUFFIX.search(current)
        if suffix:
            current = _squash(current[: suffix.start()])
            continue
        break
    return current


def normalize_identity(text: str) -> str:
    """比较用的作品名：全角转半角，去掉空白和标点。"""
    folded = unicodedata.normalize("NFKC", text or "").lower()
    return _IDENTITY_NOISE.sub("", folded)


def work_stem(name: str) -> str:
    """去掉噪声括号和章节号后的作品名。太短则视为没有作品名。"""
    text = _prepare(name)
    prefix = _CHAPTER_PREFIX.match(text)
    if prefix:
        text = _LEADING_NOISE.sub("", _squash(text[prefix.end() :]))
    stem = normalize_identity(strip_chapter_suffix(text))
    if len(stem) < 2:
        return ""
    return stem


def _matches_parent(remainder: str, parent_stem: str) -> bool:
    """章节号之外的内容是否还是父目录那个作品。"""
    if not parent_stem:
        return False
    rest = normalize_identity(remainder)
    if not rest:
        return False
    if rest == parent_stem:
        return True
    if len(parent_stem) >= 2 and parent_stem in rest:
        return True
    if len(rest) >= 2 and rest in parent_stem:
        return True
    return False


def _identity_stem(name: str) -> str:
    """比较用的父目录作品名：先去掉作者/汉化组等括号段。"""
    text = _prepare(name)
    bare = _strip_brackets(text)
    return normalize_identity(bare or text)


def _strip_chapter_marks(text: str) -> str:
    """去掉名字里的显式章节号，返回剩下的作品名部分。"""
    current = _CHAPTER_MARK.sub(" ", text)
    current = _VOLUME_MARK.sub(" ", current)
    return _squash(current).strip(_EDGE)


def is_chapter_like(child_name: str, parent_name: str) -> bool:
    """子目录名是章节号，或是父目录名再加章节号。

    真实库里的章节目录通常是「第1話-作者-作品名」这种前缀式，也有
    「作品名 第8话」「作品名-03」「歌い手のバラッド 上巻」这类后缀式。
    前缀式章节号已经足够明确，不再要求父目录名对得上；后缀式仍要求
    章节号之外还能认出父目录的作品名，避免把作者目录里的不同作品当成系列。
    """
    text = _prepare(child_name)
    if not text:
        return False
    bare = _strip_brackets(text)
    if _CHAPTER_ONLY.match(text):
        return True
    # 「[作品名] 第1话」「[作者] 第2话」去掉括号后是明确的章节号；
    # 但「[作者][作品名]01」这种作品编号不能当成纯章节号。
    if _CHAPTER_ONLY.match(bare) and not _BARE_NUMBER_ONLY.match(bare):
        return True
    if _CHAPTER_PREFIX.match(text) or _CHAPTER_PREFIX.match(bare):
        return True
    parent_stem = _identity_stem(parent_name)
    if not parent_stem:
        return False
    # 非前缀式章节号（「作品名 第8话」「作品名-03」「…-1-4｜…」「… 上巻」）
    # 必须还能从括号外的文字里认出父目录的作品名；父目录只有作者名时，
    # 子目录里只在作者括号中出现的父目录名不能算命中。
    if _CHAPTER_MARK.search(text) or _VOLUME_MARK.search(text):
        # 章节号可能写在括号里（如「(異世快楽天-Vol.20)」），先按原名校验，
        # 但比对父目录时仍只看括号外的作品名，避免把作者名当成命中。
        remainder = _strip_brackets(_strip_chapter_marks(text))
        if _matches_parent(remainder, parent_stem):
            return True
    rest = strip_chapter_suffix(bare)
    if rest == bare:
        return False
    return _matches_parent(rest, parent_stem)


def _bracket_contents(name: str) -> list[str]:
    """依次取出名字里的括号内容（含嵌套）。"""
    text = unicodedata.normalize("NFKC", html.unescape(name or ""))
    contents: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        char = text[index]
        if char not in _OPEN_BRACKETS:
            index += 1
            continue
        depth = 1
        cursor = index + 1
        while cursor < size and depth:
            if text[cursor] in _OPEN_BRACKETS:
                depth += 1
            elif text[cursor] in _CLOSE_BRACKETS:
                depth -= 1
            cursor += 1
        inner = text[index + 1 : cursor - 1].strip() if depth == 0 else text[index + 1 :].strip()
        if inner:
            contents.append(inner)
        index = cursor
    return contents


def _parent_work_keys(parent_name: str) -> list[str]:
    """父目录可能对应的作品名（去掉作者括号、合集后缀和末尾范围）。"""
    bare = _strip_brackets(_prepare(parent_name))
    keys: list[str] = []
    for part in re.split(r"[|｜+＋]", bare):
        part = part.strip(_EDGE)
        part = strip_chapter_suffix(part)
        part = _TRAILING_COLLECTION_RE.sub("", part)
        part = part.strip(_EDGE)
        key = normalize_identity(part)
        if len(key) >= 2:
            keys.append(key)
        without_digits = _DIGIT_RE.sub("", key)
        if len(without_digits) >= 4 and without_digits != key:
            keys.append(without_digits)
    return list(dict.fromkeys(keys))


def _child_work_key(child_name: str) -> str:
    """子目录去掉括号和显式章节号后的作品名。"""
    bare = _strip_brackets(_prepare(child_name))
    bare = _strip_chapter_marks(bare)
    return normalize_identity(bare.strip(_EDGE))


def _common_prefix_len(values: list[str]) -> int:
    if not values:
        return 0
    first = min(values, key=len)
    if not first:
        return 0
    for index, char in enumerate(first):
        if any(value[index] != char for value in values):
            return index
    return len(first)


def _parent_matches_key(key: str, parent_keys: list[str]) -> bool:
    """子目录作品名是否就是父目录作品，或是父目录作品加了章节号/副标题。"""
    if not key or key.isdigit():
        return False
    digits = _DIGIT_RE.sub("", key)
    candidates = [(key, digits)]
    for parent in parent_keys:
        parent_digits = _DIGIT_RE.sub("", parent)
        for original, digits in candidates:
            if len(parent) >= 2 and (
                parent in original
                or parent_digits in digits
                or (len(original) >= 4 and original in parent)
                or (len(digits) >= 4 and digits in parent_digits)
            ):
                return True
            # 大小写、汉字写法或个别假名不同（如 大人しい/おとなしい）。
            if len(parent) >= 6 and len(original) >= 6:
                matcher = difflib.SequenceMatcher(None, parent, original)
                if matcher.ratio() >= 0.9:
                    return True
                longest = matcher.find_longest_match(0, len(parent), 0, len(original))
                if longest.size >= 8 and longest.size * 2 >= min(len(parent), len(original)):
                    return True
    return False


def _series_evidence(
    albums: list[Node], parent_name: str
) -> tuple[list[Node], bool, bool]:
    """返回 (能对上父作品/同名前缀的子节点, 是否有强证据, 父目录是否像作者名)。"""
    parent_keys = _parent_work_keys(parent_name)
    keys = [_child_work_key(album.name) for album in albums]
    base = [
        album
        for album, key in zip(albums, keys)
        if _parent_matches_key(key, parent_keys)
    ]
    prefix_len = _common_prefix_len([key for key in keys if key])
    shared_prefix = prefix_len >= 3
    strong = shared_prefix or (len(base) * 2 >= len(albums) and len(base) >= 1)
    fallback = base
    if shared_prefix and len(base) * 2 < len(albums):
        # 作者目录下的同一作品（水蓮の宿/夏のヤリなおし 这种）没有章节号，
        # 但子目录共享同一个作品名前缀。
        fallback = albums

    tokens = list(parent_keys)
    for content in _bracket_contents(parent_name):
        token = normalize_identity(content)
        if len(token) >= 2:
            tokens.append(token)
    hits = 0
    for album in albums:
        contents = [normalize_identity(item) for item in _bracket_contents(album.name)]
        contents = [item for item in contents if item]
        if any(
            len(token) >= 2 and (token in item or item in token)
            for token in tokens
            for item in contents
        ):
            hits += 1
    author_like = hits * 2 >= len(albums) and hits >= 1
    return fallback, strong, author_like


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
    fallback, strong, author_like = _series_evidence(albums, parent_name)
    if len(matched) < 2 or len(matched) * 2 < len(albums):
        matched = fallback
    if len(matched) < 2 or len(matched) * 2 < len(albums):
        return []
    # 作者目录里把不同作品顺序编号成「第1話-」时，作者名会出现在每个
    # 子目录的括号里；除非子目录确实是同一作品，否则不要把它当系列。
    if author_like and not strong and not _COLLECTION_RE.search(_prepare(parent_name)):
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
        ordered = sorted(matched, key=lambda child: natural_sort_key(child.name))
        names = tuple(child.name for child in ordered)
        covers = tuple(
            SeriesCover(child.id, child.name, child.cover_rel_path)
            for child in ordered[:_COVER_LIMIT]
        )
        items.append(
            SeriesCandidate(
                node_id=node.id,
                name=node.name,
                display_name=node.display_name,
                path=node.path,
                chapter_count=len(names),
                chapter_names=names[:_NAME_LIMIT],
                covers=covers,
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
            matches.append(
                SeriesPathMatch(
                    node_id=node.id,
                    name=node.name,
                    display_name=node.display_name,
                    path=node.path,
                )
            )
    matches.sort(key=lambda item: natural_sort_key(item.path))
    logger.info("series path recommend titles=%s matches=%s", len(titles), len(matches))
    return matches
