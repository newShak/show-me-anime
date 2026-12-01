"""禁漫图片分条还原。封面不打乱，内页按本子号和文件名决定条数。"""

import hashlib
import io

from PIL import Image

# 站点按本子号切换切割规则的分界
SCRAMBLE_268850 = 268850
SCRAMBLE_421926 = 421926


def segment_count(scramble_id: int, photo_id: int, filename: str) -> int:
    """计算一张内页要还原的横条数。filename 不含后缀。"""
    if photo_id < scramble_id:
        return 0
    if photo_id < SCRAMBLE_268850:
        return 10
    modulus = 10 if photo_id < SCRAMBLE_421926 else 8
    digest = hashlib.md5(f"{photo_id}{filename}".encode()).hexdigest()
    return (ord(digest[-1]) % modulus) * 2 + 2


def descramble_image(src: Image.Image, num: int) -> Image.Image:
    """把自上而下被倒置的横条放回原位。num 为 0 时原图返回。"""
    if num <= 0:
        return src
    image = src.convert("RGB")
    width, height = image.size
    over = height % num
    restored = Image.new("RGB", (width, height))
    for index in range(num):
        block = height // num
        src_y = height - block * (index + 1) - over
        dest_y = block * index
        # 第一条带上除不尽的余数，其余条整体下移
        if index == 0:
            block += over
        else:
            dest_y += over
        restored.paste(image.crop((0, src_y, width, src_y + block)), (0, dest_y))
    return restored


def descramble_bytes(data: bytes, num: int) -> bytes:
    """还原后输出 JPEG，供页面直接展示。"""
    with Image.open(io.BytesIO(data)) as src:
        if getattr(src, "is_animated", False) or num <= 0:
            return data
        restored = descramble_image(src, num)
    buf = io.BytesIO()
    restored.save(buf, format="JPEG", quality=85)
    return buf.getvalue()
