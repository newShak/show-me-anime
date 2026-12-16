"""节点展示名称。空值表示跟随文件夹名。"""

DISPLAY_NAME_MAX = 200


def normalize_display_name(raw: str | None, folder_name: str) -> str | None:
    """空白或与文件夹名相同则不保存。过长则拒绝。"""
    if raw is None:
        return None
    cleaned = raw.replace("\r", " ").replace("\n", " ").strip()
    if not cleaned or cleaned == folder_name:
        return None
    if len(cleaned) > DISPLAY_NAME_MAX:
        raise ValueError("display name too long")
    return cleaned


def shown_name(name: str, display_name: str | None) -> str:
    custom = (display_name or "").strip()
    return custom or name
