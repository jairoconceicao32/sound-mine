import math

import numpy as np

from src.models import audio_buffer
from src.models.audio_track import AudioTrack, concat, distinct_bytes
from src.models.effects import progress
from src.models.effects.contract import CHANNELS
from src.models.effects.engine import PEAK_LIMIT, SCAN_FRAMES
from src.models.effects.errors import INTERNAL_ERROR, EffectError
from src.translator.language import N_

SCALE = (25, 50, 75, 100, 125, 150, 175, 200)
ORIGINAL_LEVEL = 100
UP = "up"
DOWN = "down"
TRANSITION_SECONDS = 0.01
CLIP_LIMIT = PEAK_LIMIT
TOLERANCE = 1e-3
MAX_MESSAGE = N_("O volume máximo permitido foi atingido.")
MIN_MESSAGE = N_("O volume mínimo permitido foi atingido.")
DISTORTION_MESSAGE = N_("O volume não pode ser aumentado sem causar distorção.")


def _constant(value, length: int) -> np.ndarray:
    return np.broadcast_to(np.float32(value), (length,))


def as_levels(levels: "AudioTrack | np.ndarray") -> AudioTrack:
    if isinstance(levels, AudioTrack):
        return levels
    if isinstance(levels, np.ndarray) and levels.ndim == 1 and levels.dtype == np.float32:
        return AudioTrack.wrap(levels)
    raise EffectError(*INTERNAL_ERROR)


def original_levels(length: int) -> AudioTrack:
    return AudioTrack((_constant(ORIGINAL_LEVEL, length),), None)


def _is_constant(block: np.ndarray) -> bool:
    return block.strides == (0,)


def is_original(levels: object) -> bool:
    if isinstance(levels, np.ndarray):
        return (levels.ndim == 1 and _is_constant(levels)
                and (len(levels) == 0 or float(levels[0]) == ORIGINAL_LEVEL))
    return (isinstance(levels, AudioTrack) and levels.channels is None
            and all(_is_constant(block) and float(block[0]) == ORIGINAL_LEVEL for block in levels.blocks))


def level_bytes(levels: "AudioTrack | np.ndarray") -> int:
    if is_original(levels):
        return 0
    if isinstance(levels, AudioTrack):
        return distinct_bytes(levels)
    return audio_buffer.ram_bytes(levels)


def _last(levels: AudioTrack) -> np.float32:
    return levels.blocks[-1][-1] if len(levels) else np.float32(ORIGINAL_LEVEL)


def extend_levels(levels: "AudioTrack | np.ndarray", length: int) -> AudioTrack:
    levels = as_levels(levels)
    if length <= len(levels):
        return levels
    if is_original(levels):
        return original_levels(length)
    return concat(levels, AudioTrack((_constant(_last(levels), length - len(levels)),), None))


def _values(block: np.ndarray) -> np.ndarray:
    return block[:1] if _is_constant(block) else block


def _extreme(levels: AudioTrack, highest: bool) -> float:
    values = [float(block.max() if highest else block.min()) for block in map(_values, levels.blocks)]
    return max(values) if highest else min(values)


def target_level(current: "AudioTrack | np.ndarray", direction: str) -> int:
    current = as_levels(current)
    if direction == UP:
        highest = _extreme(current, True)
        above = [level for level in SCALE if level > highest + TOLERANCE]
        if not above:
            raise EffectError(MAX_MESSAGE)
        return above[0]
    lowest = _extreme(current, False)
    below = [level for level in SCALE if level < lowest - TOLERANCE]
    if not below:
        raise EffectError(MIN_MESSAGE)
    return below[-1]


def transition_frames(rate: int, length: int) -> int:
    return min(round(rate * TRANSITION_SECONDS), length // 2)


def new_levels(levels: "AudioTrack | np.ndarray", start: int, end: int, target: int, rate: int) -> AudioTrack:
    levels = as_levels(levels)
    size = transition_frames(rate, end - start)
    rising = size > 0 and start > 0
    falling = size > 0 and end < len(levels)
    pieces = []
    if rising:
        pieces.append(np.linspace(levels.scratch(start - 1, start)[0], target, size + 2, dtype=np.float32)[1:-1])
    pieces.append(_constant(target, end - start - size * rising - size * falling))
    if falling:
        pieces.append(np.linspace(target, levels.scratch(end, end + 1)[0], size + 2, dtype=np.float32)[1:-1])
    return levels.replace(start, end, AudioTrack(pieces, None))


def _all_finite(track: AudioTrack) -> bool:
    return all(bool(np.isfinite(block).all()) for block in map(_values, track.blocks))


def _valid_input(data: object, levels: object, rate: object, start: int, end: int, direction: str) -> bool:
    if not (isinstance(data, AudioTrack) and data.channels in (1, CHANNELS)):
        return False
    if not (isinstance(levels, AudioTrack) and levels.channels is None
            and len(levels) == len(data) and _all_finite(levels)):
        return False
    if len(levels) and (_extreme(levels, False) < SCALE[0] - TOLERANCE
                        or _extreme(levels, True) > SCALE[-1] + TOLERANCE):
        return False
    return (type(rate) is int and rate > 0 and 0 <= start < end <= len(data)
            and direction in (UP, DOWN))


def _track(data: object) -> object:
    if isinstance(data, np.ndarray) and data.dtype == np.float32 and data.ndim == 2:
        return AudioTrack.wrap(data)
    return data


def _levels_track(levels: object) -> object:
    if isinstance(levels, np.ndarray) and levels.dtype == np.float32 and levels.ndim == 1:
        return AudioTrack.wrap(levels)
    return levels


def _limits(*tracks: AudioTrack) -> list[int]:
    limits = {0}
    for track in tracks:
        offset = 0
        for block in track.blocks:
            offset += len(block)
            limits.add(offset)
    return sorted(limits)


def _changed(data: AudioTrack, levels: AudioTrack, updated: AudioTrack) -> AudioTrack:
    pieces = []
    limits = _limits(levels, updated)
    for start, stop in zip(limits, limits[1:]):
        (before,), (after,) = levels.slice(start, stop).blocks, updated.slice(start, stop).blocks
        if _is_constant(before) and _is_constant(after):
            pieces.append(data.slice(start, stop).scaled(float(after[0] / before[0])))
            continue
        for offset in range(start, stop, SCAN_FRAMES):
            end = min(offset + SCAN_FRAMES, stop)
            block = data.read(offset, end)
            block *= (after[offset - start:end - start] / before[offset - start:end - start])[:, np.newaxis]
            pieces.append(AudioTrack((block,), data.channels))
    return concat(*pieces)


def _verify(section: AudioTrack, direction: str) -> None:
    for start in range(0, len(section), SCAN_FRAMES):
        stop = min(start + SCAN_FRAMES, len(section))
        for piece, gain in section.parts(start, stop):
            highest = float(max(piece.max(), -piece.min()) * np.float32(gain))
            if not math.isfinite(highest):
                raise EffectError(*INTERNAL_ERROR)
            if direction == UP and highest > CLIP_LIMIT:
                raise EffectError(DISTORTION_MESSAGE)
        progress.report(stop / len(section))


def adjust(data: "AudioTrack | np.ndarray", levels: "AudioTrack | np.ndarray", rate: int, start: int, end: int,
           direction: str) -> tuple[AudioTrack, AudioTrack]:
    data, levels = _track(data), _levels_track(levels)
    if not _valid_input(data, levels, rate, start, end, direction):
        raise EffectError(*INTERNAL_ERROR)
    current = levels.slice(start, end)
    updated = new_levels(levels, start, end, target_level(current, direction), rate)
    section = _changed(data.slice(start, end), current, updated.slice(start, end))
    _verify(section, direction)
    return data.replace(start, end, section), updated
