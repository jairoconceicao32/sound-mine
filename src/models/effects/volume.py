import numpy as np

from src.models import audio_buffer
from src.models.audio_track import AudioTrack, concat, distinct_bytes
from src.models.effects import progress
from src.models.effects.contract import CHANNELS
from src.models.effects.engine import PEAK_LIMIT, SCAN_FRAMES, all_finite
from src.models.effects.errors import INTERNAL_ERROR, EffectError
from src.translator.language import N_

SCALE = (25, 50, 75, 100, 125, 150, 175, 200)
ORIGINAL_LEVEL = 100
UP = "up"
DOWN = "down"
TRANSITION_SECONDS = 0.01
CLIP_LIMIT = PEAK_LIMIT
TOLERANCE = 1e-3
CHECK_SHARE = 0.2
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


def _ratio(levels: AudioTrack, updated: AudioTrack, start: int, stop: int) -> np.ndarray:
    return updated.scratch(start, stop) / levels.scratch(start, stop)


def _raised_peak(data: AudioTrack, ratio: np.ndarray, start: int, stop: int) -> float:
    if ratio.min() == ratio.max():
        highest = max(max(piece.max(), -piece.min()) for piece in data.chunks(start, stop))
        return float(highest * ratio[0])
    block = data.scratch(start, stop)
    block *= ratio[:, np.newaxis]
    return float(max(block.max(), -block.min()))


def _check_distortion(data: AudioTrack, levels: AudioTrack, updated: AudioTrack, start: int, end: int) -> None:
    for offset in range(start, end, SCAN_FRAMES):
        stop = min(offset + SCAN_FRAMES, end)
        highest = _raised_peak(data, _ratio(levels, updated, offset, stop), offset, stop)
        if not np.isfinite(highest):
            raise EffectError(*INTERNAL_ERROR)
        if highest > CLIP_LIMIT:
            raise EffectError(DISTORTION_MESSAGE)
        progress.report((stop - start) / (end - start))


def adjust(data: "AudioTrack | np.ndarray", levels: "AudioTrack | np.ndarray", rate: int, start: int, end: int,
           direction: str) -> tuple[AudioTrack, AudioTrack]:
    data, levels = _track(data), _levels_track(levels)
    if not _valid_input(data, levels, rate, start, end, direction):
        raise EffectError(*INTERNAL_ERROR)
    target = target_level(levels.slice(start, end), direction)
    updated = new_levels(levels, start, end, target, rate)
    checked = 0.0
    if direction == UP:
        checked = CHECK_SHARE
        with progress.stage(0.0, checked):
            _check_distortion(data, levels, updated, start, end)
    blocks = []
    with progress.stage(checked, 1.0):
        for offset in range(start, end, SCAN_FRAMES):
            stop = min(offset + SCAN_FRAMES, end)
            block = data.read(offset, stop)
            block *= _ratio(levels, updated, offset, stop)[:, np.newaxis]
            blocks.append(block)
            progress.report((stop - start) / (end - start))
    section = AudioTrack(blocks, data.channels)
    if not all_finite(section):
        raise EffectError(*INTERNAL_ERROR)
    return data.replace(start, end, section), updated
