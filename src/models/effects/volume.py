import numpy as np

from src.models.effects.contract import CHANNELS
from src.models.effects.engine import PEAK_LIMIT, SCAN_FRAMES, all_finite, peak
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


def original_levels(length: int) -> np.ndarray:
    return np.broadcast_to(np.float32(ORIGINAL_LEVEL), (length,))


def is_original(levels: object) -> bool:
    return (isinstance(levels, np.ndarray) and levels.ndim == 1 and levels.strides == (0,)
            and (len(levels) == 0 or float(levels[0]) == ORIGINAL_LEVEL))


def level_bytes(levels: np.ndarray) -> int:
    return 0 if is_original(levels) else levels.nbytes


def extend_levels(levels: np.ndarray, length: int) -> np.ndarray:
    if length <= len(levels):
        return levels
    if is_original(levels):
        return original_levels(length)
    last = levels[-1] if len(levels) else ORIGINAL_LEVEL
    return np.concatenate((levels, np.full(length - len(levels), last, dtype=np.float32)))


def target_level(current: np.ndarray, direction: str) -> int:
    if direction == UP:
        highest = float(current.max())
        above = [level for level in SCALE if level > highest + TOLERANCE]
        if not above:
            raise EffectError(MAX_MESSAGE)
        return above[0]
    lowest = float(current.min())
    below = [level for level in SCALE if level < lowest - TOLERANCE]
    if not below:
        raise EffectError(MIN_MESSAGE)
    return below[-1]


def transition_frames(rate: int, length: int) -> int:
    return min(round(rate * TRANSITION_SECONDS), length // 2)


def new_levels(levels: np.ndarray, start: int, end: int, target: int, rate: int) -> np.ndarray:
    updated = levels.copy()
    section = updated[start:end]
    section[:] = target
    size = transition_frames(rate, end - start)
    if size > 0 and start > 0:
        section[:size] = np.linspace(levels[start - 1], target, size + 2, dtype=np.float32)[1:-1]
    if size > 0 and end < len(levels):
        section[-size:] = np.linspace(target, levels[end], size + 2, dtype=np.float32)[1:-1]
    return updated


def _valid_input(data: object, levels: object, rate: object, start: int, end: int, direction: str) -> bool:
    if not (isinstance(data, np.ndarray) and data.dtype == np.float32
            and data.ndim == 2 and data.shape[1] in (1, CHANNELS)):
        return False
    if not (isinstance(levels, np.ndarray) and levels.dtype == np.float32
            and levels.shape == (len(data),) and all_finite(levels)):
        return False
    if len(levels) and (levels.min() < SCALE[0] - TOLERANCE or levels.max() > SCALE[-1] + TOLERANCE):
        return False
    return (type(rate) is int and rate > 0 and 0 <= start < end <= len(data)
            and direction in (UP, DOWN))


def adjust(data: np.ndarray, levels: np.ndarray, rate: int, start: int, end: int,
           direction: str) -> tuple[np.ndarray, np.ndarray]:
    if not _valid_input(data, levels, rate, start, end, direction):
        raise EffectError(*INTERNAL_ERROR)
    target = target_level(levels[start:end], direction)
    updated = new_levels(levels, start, end, target, rate)
    candidate = data.copy()
    section = candidate[start:end]
    for offset in range(0, end - start, SCAN_FRAMES):
        stop = min(offset + SCAN_FRAMES, end - start)
        ratio = updated[start + offset:start + stop] / levels[start + offset:start + stop]
        section[offset:stop] *= ratio[:, np.newaxis]
    if not all_finite(section):
        raise EffectError(*INTERNAL_ERROR)
    if direction == UP and peak(section) > CLIP_LIMIT:
        raise EffectError(DISTORTION_MESSAGE)
    return candidate, updated
