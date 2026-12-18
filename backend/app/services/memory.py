"""把已释放的大块内存交还操作系统。

封面解码和压缩包读页会申请几十 MB 的连续内存。请求结束后 Python 对象已经销毁，
但 glibc 默认把这些空闲页留在进程堆里，面板上的占用就停在峰值。这里在大块分配
已经 free 之后调用 malloc_trim，让堆顶的空闲页退回系统。非 Linux 上是空操作。
"""

import ctypes
import gc
import logging
import sys

logger = logging.getLogger(__name__)

_trim = None
_loaded = False
_warned = False


def _load_trim():
    global _trim, _loaded
    if _loaded:
        return _trim
    _loaded = True
    if sys.platform != "linux":
        return None
    try:
        libc = ctypes.CDLL("libc.so.6")
        libc.malloc_trim.argtypes = [ctypes.c_size_t]
        libc.malloc_trim.restype = ctypes.c_int
        _trim = libc.malloc_trim
    except (OSError, AttributeError):
        logger.warning("malloc_trim unavailable")
    return _trim


def release_heap() -> None:
    """回收已无引用的对象，并把堆顶空闲页还给操作系统。"""
    global _warned
    gc.collect()
    trim = _load_trim()
    if trim is None:
        return
    try:
        trim(0)
    except Exception:
        if not _warned:
            _warned = True
            logger.warning("malloc_trim failed", exc_info=True)
