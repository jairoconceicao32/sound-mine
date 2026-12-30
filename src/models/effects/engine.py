import logging
from collections.abc import Callable, Mapping
from types import MappingProxyType

import numpy as np

from src.models import audio_buffer
from src.models.audio_buffer import StorageError
from src.models.audio_track import NO_GAIN, AudioTrack, owner_of
from src.models.effects import progress
from src.models.effects.contract import CHANNELS, SOURCE_FIXED, EffectSpec
from src.models.effects.errors import INTERNAL_ERROR, EffectError
from src.models.selection import INCOMPLETE as SELECTION_INCOMPLETE, Selection

logger = logging.getLogger(__name__)

PEAK_LIMIT = 0.98
PEAK_TOLERANCE = 1e-6
MAX_TAIL_SECONDS = 120
SCAN_FRAMES = 1 << 18
PROCESS_SHARE = 0.7
PROTECT_START = 0.75
SCAN_SHARE = 0.2


def _is_audio(data: object) -> bool:
    return (isinstance(data, np.ndarray) and data.dtype == np.float32
            and data.ndim == 2 and data.shape[1] in (1, CHANNELS))


def selection(length: int, chosen: Selection) -> tuple[int, int]:
    if chosen.empty:
        return 0, length
    if chosen.incomplete:
        raise EffectError(*SELECTION_INCOMPLETE)
    start, end = chosen.frames
    if end > length:
        raise EffectError(*INTERNAL_ERROR)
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


def _blocks(data: "AudioTrack | np.ndarray"):
    if isinstance(data, AudioTrack):
        return data.chunks()
    return (data[start:start + SCAN_FRAMES] for start in range(0, len(data), SCAN_FRAMES))


def peak(data: "AudioTrack | np.ndarray") -> float:
    highest = 0.0
    for block in _blocks(data):
        if not block.size:
            continue
        value = float(np.abs(block).max())
        if value != value:
            return value
        highest = max(highest, value)
    return highest


def all_finite(data: "AudioTrack | np.ndarray") -> bool:
    return all(bool(np.isfinite(block).all()) for block in _blocks(data))


def _visiting(blocks: list[np.ndarray]):
    stored = None
    try:
        for index, block in enumerate(blocks):
            mapped = audio_buffer.mapped_file(block)
            owner = None if mapped is None else owner_of(mapped)
            if stored is not None and owner is not stored:
                audio_buffer.release(stored)
            stored = owner
            yield index, block
            progress.report((index + 1) / len(blocks))
    finally:
        if stored is not None:
            audio_buffer.release(stored)


def _protect_blocks(blocks: list[np.ndarray], original_peak: "float | Callable[[], float]") -> None:
    highest = 0.0
    with progress.stage(0.0, SCAN_SHARE):
        for _, block in _visiting(blocks):
            if block.size and not bool(np.isfinite(block).all()):
                raise EffectError(*INTERNAL_ERROR)
            highest = max(highest, peak(block))
    if highest > PEAK_LIMIT and highest > (original_peak() if callable(original_peak) else original_peak):
        gain = np.float32(PEAK_LIMIT / highest)
        scaled = 0.0
        with progress.stage(SCAN_SHARE, 1.0):
            for _, block in _visiting(blocks):
                block *= gain
                scaled = max(scaled, peak(block))
        if scaled > PEAK_LIMIT + PEAK_TOLERANCE:
            raise EffectError(*INTERNAL_ERROR)


def protect(region: np.ndarray, original_peak: "float | Callable[[], float]") -> np.ndarray:
    _protect_blocks([region], original_peak)
    return region


def _valid_result(result: object, effect: EffectSpec, length: int, rate: int, channels: int) -> bool:
    if isinstance(result, AudioTrack):
        if not effect.blocks or result.channels not in (1, CHANNELS):
            return False
    elif not _is_audio(result) or not all_finite(result):
        return False
    if result.shape[1] != channels and not (channels == 1 and result.shape[1] == CHANNELS):
        return False
    if not effect.adds_tail:
        return len(result) == length
    return length <= len(result) <= length + MAX_TAIL_SECONDS * rate


def _owned(result: np.ndarray, data: np.ndarray) -> bool:
    return (result.flags.writeable and result.flags.c_contiguous
            and not np.may_share_memory(result, data))


def _track(data: object) -> object:
    if _is_audio(data):
        return AudioTrack.wrap(data)
    return data


def _region(effect: EffectSpec, length: int, rate: int, parameters: Mapping[str, int]) -> tuple[int, int]:
    if effect.region is None:
        return 0, length
    try:
        region = effect.region(length, rate, parameters)
    except EffectError:
        raise
    except Exception:
        logger.exception("Falha ao calcular o trecho do efeito %s.", effect.effect_id)
        raise EffectError(*INTERNAL_ERROR) from None
    if (not isinstance(region, tuple) or len(region) != 2 or any(type(value) is not int for value in region)
            or not 0 <= region[0] < region[1] <= length):
        logger.warning("Trecho inválido do efeito %s.", effect.effect_id)
        raise EffectError(*INTERNAL_ERROR)
    return region


def _writable_blocks(result: "AudioTrack | np.ndarray", data: AudioTrack, chunk: object) -> list[np.ndarray]:
    if isinstance(result, np.ndarray):
        return [result if _owned(result, chunk) else audio_buffer.copy(result)]
    shared = data.owners()
    seen: set[int] = set()
    blocks = []
    for block, gain in zip(result.blocks, result.gains):
        address = block.__array_interface__["data"][0]
        writable = None
        if address not in seen and id(owner_of(block)) not in shared:
            writable = block.view()
            try:
                writable.flags.writeable = True
            except ValueError:
                writable = None
        if writable is None:
            writable = audio_buffer.copy(block)
        else:
            seen.add(address)
        if gain != NO_GAIN:
            writable *= np.float32(gain)
        blocks.append(writable)
    return blocks


def _mix_following(blocks: list[np.ndarray], data: AudioTrack, start: int, data_start: int, end: int) -> None:
    offset = 0
    for block in blocks:
        first, last = max(offset, start), min(offset + len(block), start + end - data_start)
        for piece in range(first, last, SCAN_FRAMES):
            stop = min(piece + SCAN_FRAMES, last)
            block[piece - offset:stop - offset] += data.scratch(data_start + piece - start, data_start + stop - start)
        offset += len(block)


def _chunk(data: AudioTrack, start: int, end: int) -> np.ndarray:
    pieces = list(data.chunks(start, end))
    chunk = pieces[0] if len(pieces) == 1 else data.read(start, end)
    chunk = chunk.view()
    chunk.flags.writeable = False
    return chunk


def run(effect: EffectSpec, data: "AudioTrack | np.ndarray", rate: int, start: int, end: int,
        values: Mapping[str, object]) -> AudioTrack:
    return apply(effect, data, rate, start, end, values)[0]


def apply(effect: EffectSpec, data: "AudioTrack | np.ndarray", rate: int, start: int, end: int,
          values: Mapping[str, object]) -> tuple[AudioTrack, int]:
    data = _track(data)
    if (not isinstance(data, AudioTrack) or data.channels not in (1, CHANNELS)
            or type(rate) is not int or rate <= 0 or not 0 <= start < end <= len(data)):
        raise EffectError(*INTERNAL_ERROR)
    parameters = validate_parameters(effect, values)
    progress.report(0.0)
    offset, stop = _region(effect, end - start, rate, parameters)
    region_start, region_end = start + offset, start + stop
    audio_buffer.expect((region_end - region_start, data.channels))
    chunk = data.slice(region_start, region_end) if effect.blocks else _chunk(data, region_start, region_end)
    try:
        with progress.stage(0.05, PROCESS_SHARE):
            result = effect.process(chunk, rate, parameters)
    except (EffectError, StorageError, progress.Canceled):
        raise
    except Exception:
        logger.exception("Falha no processamento do efeito %s.", effect.effect_id)
        raise EffectError(*INTERNAL_ERROR) from None
    if not _valid_result(result, effect, len(chunk), rate, data.channels):
        logger.warning("Resultado inválido do efeito %s.", effect.effect_id)
        raise EffectError(*INTERNAL_ERROR)
    progress.report(PROCESS_SHARE)
    tail = len(result) - len(chunk)
    effect_end = end + tail
    channels = result.shape[1]
    blocks = _writable_blocks(result, data, chunk)
    del result
    overlap_end = min(region_end + tail, len(data))
    _mix_following(blocks, data, len(chunk), region_end, overlap_end)
    progress.report(PROTECT_START)
    with progress.stage(PROTECT_START, 1.0):
        _protect_blocks(blocks, lambda: peak(data))
    changed = AudioTrack((piece for block in blocks for piece in AudioTrack.wrap(block).blocks), channels)
    candidate = data.replace(region_start, overlap_end, changed)
    progress.report(1.0)
    return candidate, effect_end
