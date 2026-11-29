import logging
from collections.abc import Mapping
from types import MappingProxyType

import numpy as np

from src.models.effects import progress
from src.models.effects.contract import CHANNELS, SOURCE_FIXED, EffectSpec
from src.models.effects.errors import INTERNAL_ERROR, EffectError

logger = logging.getLogger(__name__)

PEAK_LIMIT = 0.98
PEAK_TOLERANCE = 1e-6
MAX_TAIL_SECONDS = 120
SCAN_FRAMES = 1 << 18


def _is_audio(data: object) -> bool:
    return (isinstance(data, np.ndarray) and data.dtype == np.float32
            and data.ndim == 2 and data.shape[1] in (1, CHANNELS))


def selection(length: int, cursor: int, marked: int | None) -> tuple[int, int]:
    if not 0 <= cursor <= length or (marked is not None and not 0 <= marked <= length):
        raise EffectError(*INTERNAL_ERROR)
    if marked is None or marked == cursor:
        return 0, length
    start, end = sorted((cursor, marked))
    return start, end


def validate_parameters(effect: EffectSpec, values: Mapping[str, object]) -> Mapping[str, int]:
    known = {parameter.name for parameter in effect.parameters}
    unknown = set(values) - known
    if unknown:
        logger.warning("Parâmetros desconhecidos no efeito %s: %s.", effect.effect_id, ", ".join(sorted(unknown)))
        raise EffectError(*INTERNAL_ERROR)
    validated = {}
    for parameter in effect.parameters:
        if parameter.source == SOURCE_FIXED:
            validated[parameter.name] = parameter.default
            continue
        value = values.get(parameter.name)
        if not parameter.accepts(value):
            logger.warning("Parâmetro inválido no efeito %s: %s.", effect.effect_id, parameter.name)
            raise EffectError(*INTERNAL_ERROR)
        validated[parameter.name] = value
    return MappingProxyType(validated)


def peak(data: np.ndarray) -> float:
    highest = 0.0
    for start in range(0, len(data), SCAN_FRAMES):
        block = data[start:start + SCAN_FRAMES]
        if not block.size:
            continue
        value = float(np.abs(block).max())
        if value != value:
            return value
        highest = max(highest, value)
    return highest


def all_finite(data: np.ndarray) -> bool:
    return all(bool(np.isfinite(data[start:start + SCAN_FRAMES]).all())
               for start in range(0, len(data), SCAN_FRAMES))


def protect(candidate: np.ndarray, original_peak: float) -> np.ndarray:
    if not all_finite(candidate):
        raise EffectError(*INTERNAL_ERROR)
    current = peak(candidate)
    if current > PEAK_LIMIT and current > original_peak:
        candidate *= np.float32(PEAK_LIMIT / current)
        if peak(candidate) > PEAK_LIMIT + PEAK_TOLERANCE:
            raise EffectError(*INTERNAL_ERROR)
    return candidate


def _valid_result(result: object, effect: EffectSpec, length: int, rate: int, channels: int) -> bool:
    if not _is_audio(result) or not all_finite(result):
        return False
    if result.shape[1] != channels and not (channels == 1 and result.shape[1] == CHANNELS):
        return False
    if not effect.adds_tail:
        return len(result) == length
    return length <= len(result) <= length + MAX_TAIL_SECONDS * rate


def _owned(result: np.ndarray, data: np.ndarray) -> bool:
    return (result.flags.writeable and result.flags.c_contiguous
            and not np.may_share_memory(result, data))


def run(effect: EffectSpec, data: np.ndarray, rate: int, start: int, end: int,
        values: Mapping[str, object]) -> np.ndarray:
    return apply(effect, data, rate, start, end, values)[0]


def apply(effect: EffectSpec, data: np.ndarray, rate: int, start: int, end: int,
          values: Mapping[str, object]) -> tuple[np.ndarray, int]:
    if not _is_audio(data) or type(rate) is not int or rate <= 0 or not 0 <= start < end <= len(data):
        raise EffectError(*INTERNAL_ERROR)
    parameters = validate_parameters(effect, values)
    progress.report(0.0)
    chunk = data[start:end].view()
    chunk.flags.writeable = False
    try:
        with progress.stage(0.05, 0.9):
            result = effect.process(chunk, rate, parameters)
    except (EffectError, progress.Canceled):
        raise
    except Exception:
        logger.exception("Falha no processamento do efeito %s.", effect.effect_id)
        raise EffectError(*INTERNAL_ERROR) from None
    if not _valid_result(result, effect, len(chunk), rate, data.shape[1]):
        logger.warning("Resultado inválido do efeito %s.", effect.effect_id)
        raise EffectError(*INTERNAL_ERROR)
    progress.report(0.9)
    tail = len(result) - len(chunk)
    effect_end = end + tail
    if start == 0 and end == len(data) and _owned(result, data):
        candidate = result
    else:
        candidate = np.zeros((max(len(data), effect_end), result.shape[1]), dtype=np.float32)
        candidate[:len(data)] = data
        candidate[start:end] = result[:len(chunk)]
        if tail:
            candidate[end:effect_end] += result[len(chunk):]
    progress.report(0.95)
    protected = protect(candidate, peak(data))
    progress.report(1.0)
    return protected, effect_end
