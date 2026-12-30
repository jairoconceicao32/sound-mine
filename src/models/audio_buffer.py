import contextlib
import contextvars
import ctypes
import errno
import logging
import math
import mmap
import msvcrt
import shutil
import tempfile
from collections.abc import Callable, Iterator

import numpy as np

from src.models.errors import SoundMineError
from src.translator.language import N_

logger = logging.getLogger(__name__)

SAMPLE_BYTES = 4
DISK_RESERVE_BYTES = 2 * 1024 * 1024 * 1024
COPY_FRAMES = 1 << 18
FLUSH_BYTES = 32 * 1024 * 1024
ARENA_BYTES = 16 * 1024 * 1024
DISK_FULL = (N_("Não há espaço livre suficiente no disco para este áudio."),
             N_("Libere espaço no disco do Windows e tente novamente."))
STORE_FAILED = (N_("Não foi possível usar a pasta temporária do Windows."),
                N_("Verifique se a pasta temporária existe e permite gravação."))

Shape = tuple[int, ...]
Allocator = Callable[[Shape, bool], np.ndarray]

_allocator: contextvars.ContextVar[Allocator | None] = contextvars.ContextVar("audio_allocator", default=None)


class StorageError(SoundMineError):
    pass


def on_disk(array: np.ndarray) -> bool:
    current = array
    while current is not None:
        if isinstance(current, (np.memmap, mmap.mmap)):
            return True
        current = getattr(current, "base", None)
    return False


def ram_bytes(array: np.ndarray) -> int:
    return 0 if on_disk(array) else array.nbytes


def _bytes(shape: Shape) -> int:
    return math.prod(shape) * SAMPLE_BYTES


def disk_array(shape: Shape) -> np.ndarray:
    size = _bytes(shape)
    if size == 0:
        return np.zeros(shape, dtype=np.float32)
    folder = tempfile.gettempdir()
    try:
        free = shutil.disk_usage(folder).free
    except OSError as error:
        logger.warning("Falha ao consultar o espaço da pasta temporária (errno %s).", error.errno)
        raise StorageError(*STORE_FAILED) from None
    if free < size + DISK_RESERVE_BYTES:
        raise StorageError(*DISK_FULL)
    file = None
    try:
        file = tempfile.TemporaryFile(dir=folder)
        file.truncate(size)
        mapped = np.memmap(file, dtype=np.float32, mode="w+", shape=shape)
        mapped.storage_file = file
        return mapped
    except OSError as error:
        if file is not None:
            file.close()
        if error.errno == errno.ENOSPC:
            raise StorageError(*DISK_FULL) from None
        logger.warning("Falha ao criar a cópia temporária do áudio (errno %s).", error.errno)
        raise StorageError(*STORE_FAILED) from None


class DiskArena:
    def __init__(self) -> None:
        self._storage: np.ndarray | None = None
        self._used = 0

    def take(self, shape: Shape) -> np.ndarray:
        size = _bytes(shape)
        if size == 0 or size > ARENA_BYTES:
            return disk_array(shape)
        if self._storage is None or self._used + size > ARENA_BYTES:
            if self._storage is not None:
                release(self._storage)
            self._storage = disk_array((ARENA_BYTES // SAMPLE_BYTES,))
            self._used = 0
        start = self._used // SAMPLE_BYTES
        self._used += size
        return self._storage[start:start + size // SAMPLE_BYTES].reshape(shape)

    def finish(self) -> None:
        storage, self._storage = self._storage, None
        if storage is not None:
            release(storage)


class Allocation:
    def __init__(self, held_bytes: int, limit_bytes: int, disk_allowed: bool,
                 room: Callable[[], int | None] | None = None, refusal: tuple[str, str] | None = None,
                 reclaim: Callable[[int], int] | None = None) -> None:
        self.used = held_bytes
        self._limit = limit_bytes
        self._disk_allowed = disk_allowed
        self._room = room
        self._refusal = None if disk_allowed else refusal
        self._reclaim = reclaim
        self._arena = DiskArena()

    def _system_fits(self, size: int) -> bool:
        if self._room is None:
            return True
        room = self._room()
        return room is None or size <= room

    def _make_room(self, size: int) -> None:
        missing = self.used + size - self._limit
        if self._refusal is None or missing <= 0:
            return
        freed = 0 if self._reclaim is None else self._reclaim(missing)
        self.used -= freed
        if freed < missing:
            raise StorageError(*self._refusal)

    def expect(self, shape: Shape) -> None:
        self._make_room(_bytes(shape))

    def __call__(self, shape: Shape, zero: bool) -> np.ndarray:
        size = _bytes(shape)
        self._make_room(size)
        if not self._disk_allowed or (self.used + size <= self._limit and self._system_fits(size)):
            self.used += size
            return np.zeros(shape, dtype=np.float32) if zero else np.empty(shape, dtype=np.float32)
        return self._arena.take(shape)

    def finish(self) -> None:
        self._arena.finish()


@contextlib.contextmanager
def allocating(allocator: Allocator) -> Iterator[None]:
    token = _allocator.set(allocator)
    try:
        yield
    finally:
        _allocator.reset(token)
        finish = getattr(allocator, "finish", None)
        if finish is not None:
            try:
                finish()
            except Exception:
                logger.exception("Falha ao concluir a gravação das cópias temporárias do áudio.")


def expect(shape: Shape) -> None:
    check = getattr(_allocator.get(), "expect", None)
    if check is not None:
        check(tuple(shape))


def empty(shape: Shape) -> np.ndarray:
    allocator = _allocator.get()
    if allocator is None:
        return np.empty(shape, dtype=np.float32)
    return allocator(tuple(shape), False)


def zeros(shape: Shape) -> np.ndarray:
    allocator = _allocator.get()
    if allocator is None:
        return np.zeros(shape, dtype=np.float32)
    return allocator(tuple(shape), True)


def copy(array: np.ndarray) -> np.ndarray:
    result = empty(array.shape)
    if not on_disk(result) and not on_disk(array):
        result[...] = array
        return result
    for start in range(0, len(array), COPY_FRAMES):
        result[start:start + COPY_FRAMES] = array[start:start + COPY_FRAMES]
    return result


def _flush_view() -> Callable[[int, int], int] | None:
    try:
        function = ctypes.WinDLL("kernel32", use_last_error=True).FlushViewOfFile
    except (AttributeError, OSError):
        return None
    function.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    function.restype = ctypes.c_int
    return function


def _storage_file(array: np.ndarray):
    current = array
    while isinstance(current, np.ndarray):
        file = getattr(current, "storage_file", None)
        if file is not None:
            return file
        current = current.base
    return None


def _wait_written(mapped: np.memmap) -> None:
    file = _storage_file(mapped)
    if file is None or file.closed:
        return
    try:
        handle = msvcrt.get_osfhandle(file.fileno())
        flush_buffers = ctypes.WinDLL("kernel32", use_last_error=True).FlushFileBuffers
    except (AttributeError, OSError):
        return
    flush_buffers.argtypes = [ctypes.c_void_p]
    flush_buffers.restype = ctypes.c_int
    if not flush_buffers(handle):
        logger.warning("Falha ao concluir a gravação da cópia temporária do áudio (erro %s).",
                       ctypes.get_last_error())


def _flush_map(mapped: np.memmap, report: Callable[[float], None] | None) -> None:
    flush_view = _flush_view()
    if flush_view is None or mapped.size == 0:
        mapped.flush()
        return
    address, size = mapped.ctypes.data, mapped.nbytes
    for offset in range(0, size, FLUSH_BYTES):
        if not flush_view(address + offset, min(FLUSH_BYTES, size - offset)):
            logger.warning("Falha ao gravar a cópia temporária do áudio (erro %s).", ctypes.get_last_error())
            mapped.flush()
            return
        if report is not None:
            report(min(offset + FLUSH_BYTES, size) / size)
    _wait_written(mapped)


def _unlock() -> Callable[[int, int], int] | None:
    try:
        function = ctypes.WinDLL("kernel32", use_last_error=True).VirtualUnlock
    except (AttributeError, OSError):
        return None
    function.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    function.restype = ctypes.c_int
    return function


def release(array: np.ndarray) -> None:
    mapped = mapped_file(array)
    if mapped is None or mapped.size == 0:
        return
    _flush_map(mapped, None)
    unlock = _unlock()
    if unlock is not None:
        unlock(mapped.ctypes.data, mapped.nbytes)


def mapped_file(array: np.ndarray) -> np.memmap | None:
    current = array
    while current is not None:
        if isinstance(current, np.memmap):
            return current
        current = getattr(current, "base", None)
    return None


def flush(array: np.ndarray, report: Callable[[float], None] | None = None) -> None:
    mapped = mapped_file(array)
    if mapped is not None:
        _flush_map(mapped, report)
