from collections.abc import Callable, Iterable, Iterator
from itertools import repeat

import numpy as np

from src.models import audio_buffer

BLOCK_FRAMES = 1 << 18
COPY_SHARE = 0.7
NO_GAIN = 1.0
CHANNELS = 2


class TrackError(ValueError):
    pass


def _frozen(block: np.ndarray) -> np.ndarray:
    view = block.view()
    view.flags.writeable = False
    return view


def _frame_shape(channels: int | None) -> tuple[int, ...]:
    return () if channels is None else (channels,)


def _channels_of(data: np.ndarray) -> int | None:
    if data.ndim == 1:
        return None
    if data.ndim == 2:
        return data.shape[1]
    raise TrackError("áudio inválido")


def _scaled(block: np.ndarray, gain: float) -> np.ndarray:
    return block if gain == NO_GAIN else block * np.float32(gain)


class AudioTrack:
    def __init__(self, blocks: Iterable[np.ndarray] = (), channels: int | None = CHANNELS,
                 gains: Iterable[float] | None = None) -> None:
        frame = _frame_shape(channels)
        kept = []
        kept_gains = []
        parts = zip(blocks, repeat(NO_GAIN)) if gains is None else zip(blocks, gains, strict=True)
        for block, gain in parts:
            if block.dtype != np.float32 or block.shape[1:] != frame:
                raise TrackError("bloco de áudio inválido")
            if len(block):
                kept.append(_frozen(block))
                kept_gains.append(gain)
        self.channels = channels
        self.blocks: tuple[np.ndarray, ...] = tuple(kept)
        self.gains: tuple[float, ...] = tuple(kept_gains)
        self._starts = np.zeros(len(kept) + 1, dtype=np.int64)
        if kept:
            np.cumsum([len(block) for block in kept], out=self._starts[1:])

    @classmethod
    def from_array(cls, data: np.ndarray, block_frames: int = BLOCK_FRAMES) -> "AudioTrack":
        return cls((np.array(data[start:start + block_frames], dtype=np.float32)
                    for start in range(0, len(data), block_frames)), _channels_of(data))

    @classmethod
    def wrap(cls, data: np.ndarray, block_frames: int = BLOCK_FRAMES) -> "AudioTrack":
        if isinstance(data, AudioTrack):
            return data
        if data.dtype != np.float32:
            raise TrackError("áudio inválido")
        return cls((data[start:start + block_frames] for start in range(0, len(data), block_frames)),
                   _channels_of(data))

    def __len__(self) -> int:
        return int(self._starts[-1])

    @property
    def shape(self) -> tuple[int, ...]:
        return (len(self), *_frame_shape(self.channels))

    @property
    def ndim(self) -> int:
        return 1 + len(_frame_shape(self.channels))

    dtype = np.dtype(np.float32)

    @property
    def nbytes(self) -> int:
        return len(self) * (self.channels or 1) * self.dtype.itemsize

    def __array__(self, dtype=None, copy=None) -> np.ndarray:
        data = self.read(0, len(self))
        return data if dtype is None else data.astype(dtype, copy=False)

    def __getitem__(self, key) -> np.ndarray:
        if isinstance(key, slice) and key.step in (None, 1):
            start, end, _ = key.indices(len(self))
            return self.read(start, max(start, end))
        return self.read(0, len(self))[key]

    def _check(self, start: int, end: int) -> None:
        if not 0 <= start <= end <= len(self):
            raise TrackError("trecho fora do áudio")

    @classmethod
    def from_parts(cls, parts: Iterable[tuple[np.ndarray, float]], channels: int | None) -> "AudioTrack":
        parts = tuple(parts)
        return cls((block for block, _ in parts), channels, (gain for _, gain in parts))

    def parts(self, start: int, end: int) -> Iterator[tuple[np.ndarray, float]]:
        self._check(start, end)
        if start == end:
            return
        index = int(np.searchsorted(self._starts, start, side="right")) - 1
        while index < len(self.blocks) and self._starts[index] < end:
            block_start = int(self._starts[index])
            block = self.blocks[index]
            yield block[max(start - block_start, 0):min(end - block_start, len(block))], self.gains[index]
            index += 1

    def slice(self, start: int, end: int) -> "AudioTrack":
        return AudioTrack.from_parts(self.parts(start, end), self.channels)

    def scaled(self, gain: float) -> "AudioTrack":
        combined = (before * gain for before in self.gains)
        return AudioTrack(self.blocks, self.channels,
                          (NO_GAIN if np.float32(value) == NO_GAIN else value for value in combined))

    def read(self, start: int, end: int) -> np.ndarray:
        self._check(start, end)
        result = audio_buffer.empty((end - start, *_frame_shape(self.channels)))
        self.read_into(start, result)
        return result

    def scratch(self, start: int, end: int) -> np.ndarray:
        self._check(start, end)
        result = np.empty((end - start, *_frame_shape(self.channels)), dtype=np.float32)
        self.read_into(start, result)
        return result

    def read_into(self, start: int, out: np.ndarray) -> int:
        end = min(len(self), start + len(out))
        if start >= end:
            return 0
        offset = 0
        for piece, gain in self.parts(start, end):
            target = out[offset:offset + len(piece)]
            target[...] = piece
            if gain != NO_GAIN:
                target *= np.float32(gain)
            offset += len(piece)
        return offset

    def chunks(self, start: int = 0, end: int | None = None) -> Iterator[np.ndarray]:
        end = len(self) if end is None else end
        for piece, gain in self.parts(start, end):
            yield _scaled(piece, gain)

    def with_channels(self, channels: int) -> "AudioTrack":
        if channels == self.channels:
            return self
        if self.channels != 1 or channels is None:
            raise TrackError("só áudio mono pode ganhar canais")
        return AudioTrack((np.broadcast_to(block, (len(block), channels)) for block in self.blocks), channels,
                          self.gains)

    def remove(self, start: int, end: int) -> "AudioTrack":
        self._check(start, end)
        return concat(self.slice(0, start), self.slice(end, len(self)))

    def insert(self, position: int, other: "AudioTrack") -> "AudioTrack":
        self._check(position, position)
        return concat(self.slice(0, position), other, self.slice(position, len(self)))

    def replace(self, start: int, end: int, other: "AudioTrack") -> "AudioTrack":
        self._check(start, end)
        return concat(self.slice(0, start), other, self.slice(end, len(self)))

    def owners(self) -> set[int]:
        return {id(_owner(block)) for block in self.blocks}


def _owner(block: np.ndarray) -> np.ndarray:
    current = block
    while isinstance(current.base, np.ndarray):
        current = current.base
    return current


def owner_of(block: np.ndarray) -> np.ndarray:
    return _owner(block)


def _joined(tracks: Iterable[AudioTrack], channels: int | None) -> AudioTrack:
    return AudioTrack.from_parts((part for track in tracks for part in zip(track.blocks, track.gains)), channels)


def concat(*tracks: AudioTrack) -> AudioTrack:
    if tracks and all(track.channels is None for track in tracks):
        return _joined(tracks, None)
    if any(track.channels is None for track in tracks):
        raise TrackError("áudio e níveis não podem ser juntados")
    channels = max((track.channels for track in tracks), default=CHANNELS)
    return _joined([track.with_channels(channels) for track in tracks], channels)


def distinct_bytes(*items: "AudioTrack | np.ndarray | None") -> int:
    seen: dict[int, int] = {}
    for item in items:
        if item is None:
            continue
        blocks = item.blocks if isinstance(item, AudioTrack) else (item,)
        for block in blocks:
            if block.ndim == 0 or block.size == 0 or 0 in block.strides[:1]:
                continue
            owner = _owner(block)
            if id(owner) not in seen:
                seen[id(owner)] = 0 if audio_buffer.on_disk(owner) else owner.nbytes
    return sum(seen.values())


def on_disk(item: "AudioTrack | np.ndarray") -> bool:
    if isinstance(item, AudioTrack):
        return bool(item.blocks) and all(audio_buffer.on_disk(block) for block in item.blocks)
    return audio_buffer.on_disk(item)


def flush(track: AudioTrack, report: Callable[[float], None] | None = None) -> None:
    owners: dict[int, np.ndarray] = {}
    for block in track.blocks:
        owner = _owner(block)
        if audio_buffer.on_disk(owner):
            owners.setdefault(id(owner), owner)
    total = sum(owner.nbytes for owner in owners.values())
    done = 0
    for owner in owners.values():
        part = None if report is None else (lambda fraction, before=done, size=owner.nbytes:
                                            report((before + fraction * size) / total))
        audio_buffer.flush(owner, part)
        done += owner.nbytes


def spilled(track: AudioTrack, kept: AudioTrack | None = None,
            report: Callable[[float], None] | None = None) -> AudioTrack:
    known = set() if kept is None else kept.owners()
    moving = [block for block in track.blocks
              if id(_owner(block)) not in known and not audio_buffer.on_disk(block)]
    if not moving:
        return track
    arena = audio_buffer.DiskArena()
    replaced: dict[int, np.ndarray] = {}
    offset = 0
    total = sum(len(block) for block in moving)
    for block in moving:
        target = arena.take(block.shape)
        target[...] = block
        replaced[id(block)] = target
        offset += len(block)
        if report is not None:
            report(COPY_SHARE * offset / total)
    flush(AudioTrack(replaced.values(), track.channels),
          None if report is None else lambda fraction: report(COPY_SHARE + (1 - COPY_SHARE) * fraction))
    return AudioTrack((replaced.get(id(block), block) for block in track.blocks), track.channels, track.gains)
