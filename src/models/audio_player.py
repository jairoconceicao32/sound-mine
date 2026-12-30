import contextlib
import contextvars
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from src.models import audio_buffer
from src.models.audio_buffer import Allocation, StorageError
from src.models.audio_edit import INTERNAL_ERROR, EditError
from src.models.audio_output import OutputStatus
from src.models.audio_save import Progress, save_audio
from src.models.audio_track import BLOCK_FRAMES, AudioTrack, distinct_bytes, flush, on_disk, spilled
from src.models.effects import progress
from src.models.effects.regions import EffectRegion, Regions, follow
from src.models.effects.volume import extend_levels, is_original, level_bytes, original_levels
from src.models.errors import MEMORY_HINT, SoundMineError, memory_hint
from src.models.memory_budget import memory_limit_bytes, system_room_bytes
from src.models.selection import MarkEvent, Selection
from src.translator.language import N_

logger = logging.getLogger(__name__)

CHANNELS = 2
VOLUME_MIN = 0
VOLUME_MAX = 100
VOLUME_STEP = 10
BYTES_PER_SAMPLE = 4
FLUSH_SHARE = 0.3
EDIT_SHARE = 0.9
EDIT_FLUSH_SHARE = 0.95
DECODE_TIME_LIMIT_SECONDS = 60
DECODE_TIME_LIMIT_MAX_SECONDS = 600
DECODE_TIME_SHARE = 0.1
ACCEPTED_FORMATS = {
    ".wav": "wav",
    ".mp3": "mp3",
    ".ogg": "ogg",
    ".m4a": "m4a",
}
CORRUPTED_MESSAGE = N_("O arquivo está corrompido ou não é um áudio válido.")
NO_OUTPUT_MESSAGE = N_("Nenhuma saída de som disponível.")
NO_OUTPUT_HINT = N_("Conecte ou ative um dispositivo de som e tente novamente.")
PLAYBACK_MESSAGE = N_("O som não pôde ser iniciado.")
PLAYBACK_HINT = N_("Verifique se o dispositivo de som está conectado e ativado.")
MEMORY_MESSAGE = N_("O arquivo é grande demais para o limite de memória configurado.")
EDIT_MEMORY_MESSAGE = N_("O resultado ficaria grande demais para o limite de memória.")
SUBSTITUTION_NONE = "none"
SUBSTITUTION_READY = "ready"
SUBSTITUTION_NOT_LAST = "not_last"
SUBSTITUTION_NO_DATA = "no_data"
SUBSTITUTION_PARTIAL = "partial"
REPEATED = "repeated"
REPEATED_PARTS = "repeated_parts"
REPEATED_SAVED = "repeated_saved"


class AudioLoadError(SoundMineError):
    pass


@dataclass(frozen=True, eq=False)
class PreparedEdit:
    source: AudioTrack
    data: AudioTrack
    cursor: int


class PlaybackError(SoundMineError):
    pass


class LoadCanceled(Exception):
    pass


def load_audio(path: Path, memory_mb: int = 0, rate: int | None = None,
               time_limit: float | None = None,
               large_file_editing: bool = True) -> tuple[AudioTrack, int]:
    return AudioLoading(path, memory_mb, rate, time_limit, large_file_editing).run()


def _checked_extension(path: Path) -> str:
    extension = path.suffix.lower()
    if extension not in ACCEPTED_FORMATS:
        raise AudioLoadError(N_("O formato do arquivo não é aceito."), N_("Use arquivos MP3, M4A, WAV ou OGG."))
    if not path.is_file():
        raise AudioLoadError(N_("O arquivo não foi encontrado."), N_("Ele pode ter sido movido, renomeado ou apagado."))
    if path.stat().st_size == 0:
        raise AudioLoadError(CORRUPTED_MESSAGE)
    return extension


EMPTY_AUDIO = AudioTrack()


def _audio_library():
    try:
        import av
    except Exception:
        logger.exception("Biblioteca de leitura de áudio indisponível.")
        raise AudioLoadError(N_("A leitura de arquivos de áudio não está disponível."),
                             N_("Instale as dependências com: python -m pip install -r requirements.txt")) from None
    return av


@contextlib.contextmanager
def _reading_errors(extension: str, hint: str):
    try:
        yield
    except AudioLoadError as error:
        if error.reason == MEMORY_MESSAGE:
            raise AudioLoadError(error.reason, hint) from None
        raise
    except LoadCanceled:
        raise
    except PermissionError as error:
        logger.warning("Sem permissão para ler o arquivo de áudio (extensão %s, errno %s).",
                       extension, error.errno)
        raise AudioLoadError(
            N_("O arquivo está em uso por outro programa ou sem permissão de leitura."),
            N_("Feche o programa que está usando o arquivo e tente novamente."),
        ) from None
    except Exception as error:
        logger.warning("Falha ao ler o arquivo de áudio (%s).", type(error).__name__, exc_info=True)
        raise AudioLoadError(CORRUPTED_MESSAGE) from None


def decode_time_limit(frames: float | None, rate: int) -> float:
    expected = 0.0 if frames is None else frames / rate * DECODE_TIME_SHARE
    return min(max(expected, DECODE_TIME_LIMIT_SECONDS), DECODE_TIME_LIMIT_MAX_SECONDS)


class AudioLoading:
    def __init__(self, path: Path, memory_mb: int = 0, rate: int | None = None,
                 time_limit: float | None = None, large_file_editing: bool = True) -> None:
        self._extension = _checked_extension(path)
        self._memory_hint = memory_hint(memory_mb, large_file_editing)
        self._av = _audio_library()
        self._limit = memory_limit_bytes(memory_mb, large_file_editing)
        self._cancel = threading.Event()
        self._done = threading.Event()
        self._listeners_lock = threading.Lock()
        self._listeners: list[Callable[[AudioLoadError | None], None]] = []
        self._thread: threading.Thread | None = None
        self._result: tuple[np.ndarray, int] | None = None
        self._error: AudioLoadError | None = None
        self._canceled = False
        self._samples: _Samples | None = None
        with _reading_errors(self._extension, self._memory_hint):
            container = self._av.open(str(path), mode="r")
            try:
                self._stream, self.rate, self.estimated_frames, self.channels = _prepare(
                    container, ACCEPTED_FORMATS[self._extension], self._limit, rate, self._av)
            except BaseException:
                container.close()
                raise
        self._container = container
        self._time_limit = decode_time_limit(self.estimated_frames, self.rate) if time_limit is None else time_limit

    @property
    def done(self) -> bool:
        return self._done.is_set()

    @property
    def progressive(self) -> bool:
        return self.estimated_frames is not None

    @property
    def fraction(self) -> float | None:
        if not self.estimated_frames:
            return None
        samples = self._samples
        frames = 0 if samples is None else samples.frames
        return min(frames / self.estimated_frames, 1.0)

    def available(self) -> "AudioTrack | _Samples":
        result = self._result
        if result is not None:
            return result[0]
        samples = self._samples
        return EMPTY_AUDIO if samples is None else samples

    def run(self) -> tuple[np.ndarray, int]:
        try:
            with _reading_errors(self._extension, self._memory_hint):
                self._samples = _Samples(self.channels)
                data = _decode(self._container, self._stream, self.rate, self._samples,
                               self._limit, self._time_limit, self._av, self._cancel, self.channels)
        finally:
            self._container.close()
        return data, int(self.rate)

    def start(self) -> None:
        if self._thread is not None:
            return
        context = contextvars.copy_context()
        self._thread = threading.Thread(target=context.run, args=(self._background,),
                                        name="sound-mine-load", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()
        if self._thread is None and not self._done.is_set():
            self._container.close()
            self._canceled = True
            self._done.set()

    def when_done(self, listener: Callable[[AudioLoadError | None], None]) -> None:
        with self._listeners_lock:
            if not self._done.is_set():
                self._listeners.append(listener)
                return
        if not self._canceled:
            listener(self._error)

    def result(self) -> tuple[np.ndarray, int]:
        if self._thread is None and not self._done.is_set():
            self.start()
        self._done.wait()
        if self._error is not None:
            raise self._error
        if self._result is None:
            raise LoadCanceled()
        return self._result

    def _background(self) -> None:
        try:
            self._result = self.run()
        except LoadCanceled:
            self._canceled = True
        except AudioLoadError as error:
            self._error = error
        except BaseException:
            logger.exception("Falha inesperada ao carregar o arquivo de áudio.")
            self._error = AudioLoadError(CORRUPTED_MESSAGE)
        with self._listeners_lock:
            self._done.set()
            listeners, self._listeners = self._listeners, []
        if not self._canceled:
            for listener in listeners:
                listener(self._error)


class _Samples:
    def __init__(self, channels: int = CHANNELS, block_frames: int = BLOCK_FRAMES) -> None:
        self.frames = 0
        self.channels = channels
        self._block_frames = block_frames
        self._lock = threading.Lock()
        self._blocks: list[np.ndarray] = []
        self._current = np.empty((block_frames, channels), dtype=np.float32)
        self._filled = 0

    def add(self, block: np.ndarray) -> None:
        offset = 0
        while offset < len(block):
            count = min(len(block) - offset, self._block_frames - self._filled)
            self._current[self._filled:self._filled + count] = block[offset:offset + count]
            offset += count
            with self._lock:
                self._filled += count
                self.frames += count
                if self._filled == self._block_frames:
                    self._blocks.append(self._current)
                    self._current = np.empty((self._block_frames, self.channels), dtype=np.float32)
                    self._filled = 0

    def __len__(self) -> int:
        return self.frames

    def read_into(self, start: int, out: np.ndarray) -> int:
        with self._lock:
            end = min(self.frames, start + len(out))
            if start >= end:
                return 0
            first, last = start // self._block_frames, (end - 1) // self._block_frames
            pieces = [self._blocks[index] if index < len(self._blocks) else self._current
                      for index in range(first, last + 1)]
        offset = start - first * self._block_frames
        done = 0
        for piece in pieces:
            count = min(self._block_frames - offset, end - start - done)
            out[done:done + count] = piece[offset:offset + count]
            done += count
            offset = 0
        return done

    def result(self) -> AudioTrack | None:
        with self._lock:
            if self.frames == 0:
                return None
            self._current = np.array(self._current[:self._filled])
            return AudioTrack((*self._blocks, self._current), self.channels)


def _frame_samples(frame) -> np.ndarray:
    return np.frombuffer(frame.planes[0], dtype=np.float32, count=frame.samples * CHANNELS).reshape(-1, CHANNELS)


def _prepare(container, expected_format: str, limit: int, target_rate: int | None,
             av) -> tuple[object, int, float | None, int]:
    if expected_format not in container.format.name.split(","):
        raise AudioLoadError(N_("O conteúdo do arquivo não corresponde à extensão."),
                             N_("Ele pode ter sido renomeado com outra extensão."))
    if not container.streams.audio:
        raise AudioLoadError(N_("O arquivo não contém áudio."))

    stream = container.streams.audio[0]
    source_rate = stream.codec_context.sample_rate
    if not source_rate or source_rate <= 0:
        raise AudioLoadError(CORRUPTED_MESSAGE)
    rate = target_rate or source_rate
    channels = 1 if stream.codec_context.layout.nb_channels == 1 else CHANNELS

    estimated_frames = None
    if container.duration and container.duration > 0:
        estimated_frames = container.duration / av.time_base * rate
        if estimated_frames * channels * BYTES_PER_SAMPLE > limit:
            raise AudioLoadError(MEMORY_MESSAGE, MEMORY_HINT)
    return stream, rate, estimated_frames, channels


def _decode(container, stream, rate: int, samples: _Samples, limit: int,
            time_limit: float, av, cancel: threading.Event, channels: int = CHANNELS) -> AudioTrack:
    resampler = av.AudioResampler(format="flt", layout="stereo", rate=rate)
    deadline = time.monotonic() + time_limit
    total_bytes = 0

    def collect(frames) -> None:
        nonlocal total_bytes
        for frame in frames:
            block = _frame_samples(frame)[:, :channels]
            if total_bytes + block.nbytes > limit:
                raise AudioLoadError(MEMORY_MESSAGE, MEMORY_HINT)
            samples.add(block)
            total_bytes += block.nbytes
        if time.monotonic() > deadline:
            raise AudioLoadError(N_("A leitura do arquivo demorou demais e foi cancelada."),
                                 N_("O arquivo pode estar danificado."))

    for frame in container.decode(stream):
        if cancel.is_set():
            raise LoadCanceled()
        collect(resampler.resample(frame))
    collect(resampler.resample(None))

    data = samples.result()
    if data is None or len(data) == 0:
        raise AudioLoadError(CORRUPTED_MESSAGE)
    return data


def _fitted_levels(levels: AudioTrack | None, length: int) -> AudioTrack:
    if levels is None or is_original(levels):
        return original_levels(length)
    if len(levels) >= length:
        return levels.slice(0, length)
    return extend_levels(levels, length)


def _part(report: Callable[[float], None] | None, start: float, end: float) -> Callable[[float], None] | None:
    if report is None:
        return None
    return lambda fraction: report(start + (end - start) * fraction)


def _levels_track(levels: object, length: int) -> AudioTrack:
    if isinstance(levels, np.ndarray) and levels.ndim == 1 and levels.dtype == np.float32:
        levels = AudioTrack.wrap(levels)
    if not isinstance(levels, AudioTrack) or levels.channels is not None or len(levels) != length:
        raise EditError(*INTERNAL_ERROR)
    return levels



class AudioPlayer:
    def __init__(self, path: Path, memory_mb: int, outputs, large_file_editing: bool = False) -> None:
        self.path = path
        self.file_name = path.name
        self.volume = VOLUME_MAX
        self._memory_mb = memory_mb
        self._large_file_editing = large_file_editing
        self._automatic_memory_limit = memory_limit_bytes(memory_mb, large_file_editing)
        self._lock = threading.Lock()
        self._frame = 0
        self._selection = Selection()
        self._playing = False
        self._outputs = outputs
        self._preview: AudioTrack | None = None
        self._editor_frame = 0
        self._buffer: np.ndarray | None = None
        self._loading: AudioLoading | None = AudioLoading(path, memory_mb, outputs.rate(), large_file_editing=large_file_editing)
        self._rate = self._loading.rate
        self._data = EMPTY_AUDIO
        self._saved: AudioTrack | None = self._data
        self._restore_levels: AudioTrack | None = None
        self._load_watchers: list[Callable[[AudioLoadError | None], None]] = []
        self._levels = original_levels(0)
        self._saved_levels = self._levels
        self._regions: Regions = ()
        self._saved_regions = self._regions
        self._next_mark = 0
        self._last_region: EffectRegion | None = None
        self._saved_last_region: EffectRegion | None = None
        self._before_effect: tuple[AudioTrack, np.ndarray, Regions] | None = None
        if not outputs.register(self):
            outputs.unregister(self)
            self._loading.cancel()
            raise AudioLoadError(NO_OUTPUT_MESSAGE, NO_OUTPUT_HINT)
        self._loading.start()

    @property
    def loading(self) -> bool:
        return self._loading is not None

    def watch_loads(self, listener: Callable[[AudioLoadError | None], None]) -> None:
        self._load_watchers.append(listener)
        self.when_loaded(listener)

    def when_loaded(self, listener: Callable[[AudioLoadError | None], None]) -> None:
        loading = self._loading
        if loading is None:
            listener(None)
            return
        loading.when_done(listener)

    def wait_loaded(self) -> None:
        loading = self._loading
        if loading is None:
            return
        data, _ = loading.result()
        data = AudioTrack.wrap(data)
        levels = _fitted_levels(self._restore_levels, len(data))
        with self._lock:
            if self._loading is not loading:
                return
            self._restore_levels = None
            self._data = data
            self._saved = data
            self._levels = levels
            self._saved_levels = levels
            self._loading = None
            self._frame = min(self._frame, len(data))
            self._selection = self._selection.clamped(len(data))

    @property
    def rate(self) -> int:
        return self._rate

    @property
    def data(self) -> AudioTrack:
        self.wait_loaded()
        with self._lock:
            return self._data

    @property
    def cursor_frame(self) -> int:
        with self._lock:
            return self._editor_frame if self._preview is not None else self._frame

    @property
    def selection(self) -> Selection:
        with self._lock:
            return self._selection

    def _audio(self) -> "AudioTrack | _Samples | np.ndarray":
        if self._preview is not None:
            return self._preview
        loading = self._loading
        if loading is not None:
            return loading.available()
        return self._data

    def _length(self) -> int:
        audio = self._audio()
        loading = self._loading
        if self._preview is not None or loading is None or loading.done or loading.estimated_frames is None:
            return len(audio)
        return max(len(audio), round(loading.estimated_frames))

    def _complete(self) -> bool:
        loading = self._loading
        return self._preview is not None or loading is None or loading.done

    def _before_data(self) -> AudioTrack | None:
        return None if self._before_effect is None else self._before_effect[0]

    def _releasable(self) -> bool:
        return self._large_file_editing and self._saved is not None and distinct_bytes(self._saved) > 0

    def _memory_in_use(self, extra: "AudioTrack | np.ndarray | None" = None) -> int:
        saved = None if self._releasable() else self._saved
        return distinct_bytes(saved, self._data, self._before_data(), extra)

    def _saved_bytes(self) -> int:
        return 0 if self._releasable() else distinct_bytes(self._saved)

    def _fit(self, result: AudioTrack, levels: AudioTrack, previous: AudioTrack, saved: AudioTrack | None,
             report: Callable[[float], None] | None = None) -> tuple[AudioTrack, AudioTrack | None, int]:
        limit = self._memory_limit()
        extra = level_bytes(levels)
        used = distinct_bytes(saved, result) + extra
        if used <= limit:
            return result, saved, used
        if not self._large_file_editing:
            raise EditError(EDIT_MEMORY_MESSAGE, memory_hint(self._memory_mb, self._large_file_editing))
        if saved is not None and distinct_bytes(result) + extra < used:
            saved = None
            used = distinct_bytes(result) + extra
        try:
            for attempt, kept in enumerate((previous, None)):
                if used <= limit:
                    break
                result = spilled(result, kept, _part(report, attempt / 2, (attempt + 1) / 2))
                used = distinct_bytes(saved, result) + extra
        except StorageError as error:
            raise EditError(error.reason, error.hint) from None
        if used > limit:
            raise EditError(EDIT_MEMORY_MESSAGE, memory_hint(self._memory_mb, self._large_file_editing))
        return result, saved, used

    def _fitted(self, result: AudioTrack, levels: AudioTrack, previous: AudioTrack) -> tuple[AudioTrack, int]:
        result, self._saved, used = self._fit(result, levels, previous, self._saved)
        return result, used

    def prepare_effect(self, candidate: "AudioTrack | np.ndarray", levels: "AudioTrack | np.ndarray",
                       report: Callable[[float], None] | None = None) -> AudioTrack:
        self.wait_loaded()
        candidate = AudioTrack.wrap(candidate)
        levels = _levels_track(levels, len(candidate))
        with self._lock:
            saved, previous = self._saved, self._data
        flush(candidate, _part(report, 0.0, FLUSH_SHARE))
        candidate, _, _ = self._fit(candidate, levels, previous, saved, _part(report, FLUSH_SHARE, 1.0))
        if report is not None:
            report(1.0)
        return candidate

    def _windows_crowded(self) -> bool:
        if not self._large_file_editing:
            return False
        room = system_room_bytes()
        return room is not None and room < 0

    def _allocation(self, held: int, reclaim: Callable[[int], int] | None = None) -> Allocation:
        refusal = (EDIT_MEMORY_MESSAGE, memory_hint(self._memory_mb, self._large_file_editing))
        return Allocation(held, self._memory_limit(), self._large_file_editing, system_room_bytes, refusal, reclaim)

    def _release_before_effect(self, missing: int, extra: AudioTrack | None = None) -> int:
        kept = self._before_effect
        if kept is None:
            return 0
        used = self._memory_in_use(extra)
        self._before_effect = None
        freed = used - self._memory_in_use(extra)
        if freed < missing:
            self._before_effect = kept
            return 0
        return freed

    def _reclaim(self, missing: int) -> int:
        with self._lock:
            return self._release_before_effect(missing)

    def allocation(self, replacing: bool = False):
        with self._lock:
            held = self._memory_in_use()
        return audio_buffer.allocating(self._allocation(held, None if replacing else self._reclaim))

    def _memory_limit(self) -> int:
        if self._memory_mb > 0:
            return memory_limit_bytes(self._memory_mb)
        return self._automatic_memory_limit

    @property
    def previewing(self) -> bool:
        with self._lock:
            return self._preview is not None

    def start_preview(self, candidate: "AudioTrack | np.ndarray", start: int, end: int,
                      replacing: bool = False) -> None:
        self.wait_loaded()
        candidate = AudioTrack.wrap(candidate)
        with self._lock:
            if self._preview is not None or not 0 <= start < end <= len(candidate):
                raise EditError(*INTERNAL_ERROR)
            missing = self._memory_in_use(candidate) - self._memory_limit()
            if missing > 0 and (replacing or not self._release_before_effect(missing, candidate)):
                raise EditError(EDIT_MEMORY_MESSAGE, memory_hint(self._memory_mb, self._large_file_editing))
            self._playing = False
            self._editor_frame = self._frame
            self._frame = 0
            self._preview = candidate.slice(start, end)

    def stop_preview(self) -> None:
        with self._lock:
            if self._preview is None:
                return
            self._playing = False
            self._preview = None
            self._frame = self._editor_frame

    @property
    def duration(self) -> float:
        with self._lock:
            return self._length() / self._rate

    @property
    def has_changes(self) -> bool:
        with self._lock:
            return self._saved is None or self._data is not self._saved

    def mark(self, frame: int | None = None) -> tuple[Selection, MarkEvent]:
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            position = self._frame if frame is None else max(0, min(frame, len(self._audio())))
            self._selection, event = self._selection.press(position)
            return self._selection, event

    def cancel_selection(self) -> MarkEvent:
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            self._selection, event = self._selection.cancel()
            return event

    def edit(self, operation: Callable[[np.ndarray, int, Selection], tuple[np.ndarray, int]],
             levels_operation: Callable[[np.ndarray, int, Selection], np.ndarray] | None = None) -> None:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            self._playing = False
            allocation = self._allocation(self._saved_bytes())
            try:
                with audio_buffer.allocating(allocation):
                    data, cursor = operation(self._data, self._frame, self._selection)
                    if levels_operation is None:
                        levels, regions = self._levels, self._regions
                    else:
                        levels = levels_operation(self._levels, self._frame, self._selection)
                        regions = follow(self._regions, len(self._data),
                                         lambda track: levels_operation(track, self._frame, self._selection))
            except StorageError as error:
                raise EditError(error.reason, error.hint) from None
            self._replace_audio(AudioTrack.wrap(data), _levels_track(levels, len(data)), regions, cursor)

    def _replace_audio(self, data: AudioTrack, levels: AudioTrack, regions: Regions, cursor: int) -> None:
        self._data, _ = self._fitted(data, levels, self._data)
        self._levels = levels
        self._regions = regions
        self._frame = cursor
        self._selection = Selection()
        self._last_region = None
        self._before_effect = None

    def prepare_edit(self, operation: Callable[[AudioTrack, int, Selection], tuple[AudioTrack, int]],
                     report: Callable[[float], None] | None = None) -> PreparedEdit:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            self._playing = False
            source, frame, selection = self._data, self._frame, self._selection
            levels, saved = self._levels, self._saved
            allocation = self._allocation(self._saved_bytes())
        try:
            with progress.reporting(_part(report, 0.0, EDIT_SHARE)), audio_buffer.allocating(allocation):
                data, cursor = operation(source, frame, selection)
        except StorageError as error:
            raise EditError(error.reason, error.hint) from None
        data = AudioTrack.wrap(data)
        levels = _levels_track(levels, len(data))
        flush(data, _part(report, EDIT_SHARE, EDIT_FLUSH_SHARE))
        data, _, _ = self._fit(data, levels, source, saved, _part(report, EDIT_FLUSH_SHARE, 1.0))
        if report is not None:
            report(1.0)
        return PreparedEdit(source, data, cursor)

    def apply_edit(self, prepared: PreparedEdit) -> None:
        with self._lock:
            if self._preview is not None or self._data is not prepared.source:
                raise EditError(*INTERNAL_ERROR)
            self._playing = False
            self._replace_audio(prepared.data, self._levels, self._regions, prepared.cursor)

    def apply_effect(self, candidate: "AudioTrack | np.ndarray", levels: "AudioTrack | np.ndarray | None" = None,
                     family: str | None = None, effect_id: str | None = None,
                     replacing: bool = False, region: tuple[int, int] | None = None) -> None:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None or (family is None) != (effect_id is None):
                raise EditError(*INTERNAL_ERROR)
            if replacing and (family is None or self._last_of(family) is None or self._before_effect is None):
                raise EditError(*INTERNAL_ERROR)
            start, end = (0, len(candidate)) if region is None else region
            if family is not None and not 0 <= start < end <= len(candidate):
                raise EditError(*INTERNAL_ERROR)
            levels = _levels_track(self._levels if levels is None else levels, len(candidate))
            candidate = AudioTrack.wrap(candidate)
            flush(candidate)
            candidate, used = self._fitted(candidate, levels, self._data)
            limit = self._memory_limit()
            crowded = self._windows_crowded()
            before = self._before_effect if replacing else None
            regions = before[2] if replacing else self._regions
            if family is not None and not replacing and not crowded:
                kept = distinct_bytes(self._saved, candidate, self._data) + level_bytes(levels) + level_bytes(self._levels)
                if kept <= limit:
                    before = (self._data, self._levels, self._regions)
            if crowded and self._saved is not None and distinct_bytes(self._saved, candidate) > distinct_bytes(candidate):
                self._saved = None
            self._playing = False
            self._data = candidate
            self._levels = levels
            self._frame = min(self._frame, len(candidate))
            self._selection = Selection()
            self._last_region = None
            if family is not None:
                self._next_mark += 1
                self._last_region = EffectRegion(self._next_mark, family, effect_id, start, end)
                regions = (*regions, self._last_region)
            self._regions = regions
            self._before_effect = before

    @property
    def levels(self) -> AudioTrack:
        self.wait_loaded()
        with self._lock:
            return self._levels

    @property
    def effect_regions(self) -> Regions:
        with self._lock:
            return self._regions

    def _last_of(self, family: str) -> EffectRegion | None:
        last = self._last_region
        return last if last is not None and last.family == family else None

    def _is_saved(self, region: EffectRegion) -> bool:
        return any(saved.mark == region.mark for saved in self._saved_regions)

    def effect_conflict(self, family: str, effect_id: str, start: int, end: int) -> tuple[str, str | None]:
        self.wait_loaded()
        with self._lock:
            found = [region for region in self._regions
                     if region.family == family and region.overlaps(start, end)]
            if not found:
                return SUBSTITUTION_NONE, None
            same = [region for region in found if region.effect_id == effect_id]
            if same:
                return self._repetition(same, start, end), effect_id
            last = self._last_of(family)
            earlier = next((region for region in found if region != last), None)
            if earlier is not None:
                return SUBSTITUTION_NOT_LAST, earlier.effect_id
            if self._before_effect is None:
                return SUBSTITUTION_NO_DATA, last.effect_id
            if not last.inside(start, end):
                return SUBSTITUTION_PARTIAL, last.effect_id
            return SUBSTITUTION_READY, last.effect_id

    def _repetition(self, same: list[EffectRegion], start: int, end: int) -> str:
        if any(self._is_saved(region) for region in same):
            return REPEATED_SAVED
        whole = start == 0 and end == len(self._data)
        if not whole or any(region.covers(start, end) for region in same):
            return REPEATED
        first = same[0]
        if any((saved.family, saved.effect_id) == (first.family, first.effect_id)
               for saved in self._saved_regions):
            return REPEATED_SAVED
        return REPEATED_PARTS

    def before_effect(self, family: str) -> tuple[np.ndarray, np.ndarray]:
        self.wait_loaded()
        with self._lock:
            if self._last_of(family) is None or self._before_effect is None:
                raise EditError(*INTERNAL_ERROR)
            data, levels, _ = self._before_effect
            return data, levels

    def compatible_loading(self, path: Path) -> AudioLoading:
        return AudioLoading(path, self._memory_mb, self._rate, large_file_editing=self._large_file_editing)

    def load_compatible(self, path: Path) -> np.ndarray:
        data, _ = load_audio(path, self._memory_mb, self._rate, large_file_editing=self._large_file_editing)
        return data

    def save(self, path: Path, file_format: str, channel: str, sample_rate: int,
             progress: Progress = None) -> int:
        self.wait_loaded()
        with self._lock:
            self._playing = False
            data, rate, levels = self._data, self._rate, self._levels
            regions, last_region = self._regions, self._last_region
        saved_rate = save_audio(data, rate, path, file_format, channel, sample_rate, progress)
        with self._lock:
            self._saved = data
            self._saved_levels = levels
            self._saved_regions = regions
            self._saved_last_region = last_region
            if self._before_effect is not None and on_disk(self._before_effect[0]):
                self._before_effect = None
            self.path = path
            self.file_name = path.name
        return saved_rate

    def undo(self) -> None:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            saved = self._saved
        if saved is None:
            self._reload_saved()
            return
        with self._lock:
            self._playing = False
            self._data = saved
            self._levels = self._saved_levels
            self._regions = self._saved_regions
            self._last_region = self._saved_last_region
            self._before_effect = None
            self._frame = min(self._frame, len(self._data))
            self._selection = Selection()

    def _reload_saved(self) -> None:
        try:
            loading = AudioLoading(self.path, self._memory_mb, self._rate,
                                   large_file_editing=self._large_file_editing)
        except AudioLoadError as error:
            raise EditError(error.reason, error.hint) from None
        with self._lock:
            self._playing = False
            self._data = EMPTY_AUDIO
            self._levels = original_levels(0)
            self._restore_levels = self._saved_levels
            self._regions = self._saved_regions
            self._last_region = self._saved_last_region
            self._before_effect = None
            self._selection = Selection()
            self._loading = loading
        for watcher in self._load_watchers:
            loading.when_done(watcher)
        loading.start()

    @property
    def playing(self) -> bool:
        with self._lock:
            return self._playing

    @property
    def has_output(self) -> bool:
        return self._outputs.has_output(self)

    @property
    def waiting(self) -> bool:
        return self.playing and not self.has_output

    def position(self) -> float:
        with self._lock:
            return self._frame / self._rate

    def play(self) -> None:
        loading = self._loading
        if loading is not None and not loading.progressive:
            self.wait_loaded()
        with self._lock:
            if self._playing:
                return
            if self._frame >= self._length():
                self._frame = 0
            self._playing = True
        if self._outputs.ensure(self) is OutputStatus.FAILED:
            with self._lock:
                self._playing = False
            raise PlaybackError(PLAYBACK_MESSAGE, PLAYBACK_HINT)

    def pause(self) -> None:
        with self._lock:
            self._playing = False

    def toggle(self) -> bool:
        if self.playing:
            self.pause()
        else:
            self.play()
        return self.playing

    def seek(self, seconds: float) -> float:
        with self._lock:
            target = max(0, min(self._length(), round(seconds * self._rate)))
            self._frame = target
            return target / self._rate

    def change_volume(self, delta: int) -> int:
        self.volume = max(VOLUME_MIN, min(VOLUME_MAX, self.volume + delta))
        return self.volume

    def close(self) -> None:
        self.pause()
        loading = self._loading
        if loading is not None:
            loading.cancel()
        self._outputs.unregister(self)

    def prepare_output(self, device) -> int:
        return self._rate

    def audio_callback(self, outdata, frames, time_info, status) -> None:
        with self._lock:
            if not self._playing:
                outdata.fill(0)
                return
            complete = self._complete()
            audio = self._audio()
            if isinstance(audio, np.ndarray):
                chunk = audio[self._frame:self._frame + frames]
            else:
                buffer = self._play_buffer(frames, audio.channels)
                count = audio.read_into(self._frame, buffer)
                chunk = buffer[:count]
            if len(chunk) < frames and not complete:
                chunk = chunk[:0]
            self._frame += len(chunk)
            if self._frame >= len(audio) and complete:
                self._playing = False
            gain = self.volume / VOLUME_MAX
            outdata[:len(chunk)] = chunk * gain
        outdata[len(chunk):] = 0

    def _play_buffer(self, frames: int, channels: int) -> np.ndarray:
        buffer = self._buffer
        if buffer is None or buffer.shape[0] < frames or buffer.shape[1] != channels:
            buffer = np.empty((frames, channels), dtype=np.float32)
            self._buffer = buffer
        return buffer[:frames]
