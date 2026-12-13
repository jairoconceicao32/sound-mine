import ctypes
import math


DEFAULT_MEMORY_MB = 1024
MEGABYTE = 1024 * 1024
SYSTEM_CEILING = 0.5


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_uint32),
        ("load", ctypes.c_uint32),
        ("total_physical", ctypes.c_uint64),
        ("available_physical", ctypes.c_uint64),
        ("total_commit", ctypes.c_uint64),
        ("available_commit", ctypes.c_uint64),
        ("total_virtual", ctypes.c_uint64),
        ("available_virtual", ctypes.c_uint64),
        ("available_extended_virtual", ctypes.c_uint64),
    ]


def _memory_status() -> _MemoryStatus | None:
    try:
        query = ctypes.WinDLL("kernel32", use_last_error=True).GlobalMemoryStatusEx
        query.argtypes = [ctypes.POINTER(_MemoryStatus)]
        query.restype = ctypes.c_int
        status = _MemoryStatus()
        status.length = ctypes.sizeof(status)
        if not query(ctypes.byref(status)):
            return None
        return status
    except (AttributeError, OSError):
        return None


def available_memory_bytes() -> int | None:
    status = _memory_status()
    if status is None:
        return None
    return min(status.available_physical, status.available_commit, status.available_virtual)


def system_room_bytes() -> int | None:
    status = _memory_status()
    if status is None or status.total_physical == 0:
        return None
    kept = math.ceil(status.total_physical * (1 - SYSTEM_CEILING))
    return min(status.available_physical, status.available_commit, status.available_virtual) - kept


def memory_limit_bytes(memory_mb: int, large_file_editing: bool = True) -> int:
    if memory_mb > 0:
        return memory_mb * MEGABYTE
    if not large_file_editing:
        return DEFAULT_MEMORY_MB * MEGABYTE
    available = available_memory_bytes()
    if available is None:
        return DEFAULT_MEMORY_MB * MEGABYTE
    return available // 2
