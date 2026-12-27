from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

import numpy as np

from src.models.audio_track import AudioTrack

OUTSIDE = np.float32(100)
INSIDE = np.float32(0)


@dataclass(frozen=True)
class EffectRegion:
    mark: int
    family: str
    effect_id: str
    start: int
    end: int

    def overlaps(self, start: int, end: int) -> bool:
        return self.start < end and start < self.end

    def covers(self, start: int, end: int) -> bool:
        return self.start <= start and end <= self.end

    def inside(self, start: int, end: int) -> bool:
        return start <= self.start and self.end <= end


Regions = tuple[EffectRegion, ...]


def _constant(value: np.float32, length: int) -> np.ndarray:
    return np.broadcast_to(value, (length,))


def _marked(region: EffectRegion, length: int) -> AudioTrack:
    return AudioTrack((_constant(OUTSIDE, region.start),
                       _constant(INSIDE, region.end - region.start),
                       _constant(OUTSIDE, length - region.end)), None)


def _block_runs(block: np.ndarray) -> Iterable[tuple[int, int]]:
    if block.strides == (0,):
        return [(0, len(block))] if block[0] == INSIDE else []
    inside = np.concatenate(([False], block == INSIDE, [False]))
    edges = np.flatnonzero(inside[1:] != inside[:-1])
    return [(int(start), int(end)) for start, end in zip(edges[::2], edges[1::2])]


def _runs(track: AudioTrack) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    offset = 0
    for block in track.blocks:
        for start, end in _block_runs(block):
            start, end = start + offset, end + offset
            if found and found[-1][1] == start:
                found[-1] = (found[-1][0], end)
            else:
                found.append((start, end))
        offset += len(block)
    return found


def follow(regions: Regions, length: int, operation: Callable[[AudioTrack], object]) -> Regions:
    return tuple(replace(region, start=start, end=end)
                 for region in regions
                 for start, end in _runs(AudioTrack.wrap(operation(_marked(region, length)))))
