import contextlib
import contextvars
import logging
import math
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from src.models.audio_edit import INTERNAL_ERROR, EditError
from src.models.audio_output import OutputStatus
from src.models.audio_save import Progress, save_audio
from src.models.effects.volume import level_bytes, original_levels
from src.models.errors import MEMORY_HINT, SoundMineError, memory_hint
from src.models.memory_budget import memory_limit_bytes
from src.translator.language import N_

logger = logging.getLogger(__name__)

CHANNELS = 2
VOLUME_MIN = 0
VOLUME_MAX = 100
VOLUME_STEP = 10
BYTES_PER_SAMPLE = 4
DECODE_TIME_LIMIT_SECONDS = 60
CAPACITY_MARGIN_SECONDS = 0.1
GROWTH_FACTOR = 1.5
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


class AudioLoadError(SoundMineError):
    pass


class PlaybackError(SoundMineError):
    pass


class LoadCanceled(Exception):
    pass


def load_audio(path: Path, memory_mb: int = 0, rate: int | None = None,
               time_limit: float = DECODE_TIME_LIMIT_SECONDS) -> tuple[np.ndarray, int]:
    return AudioLoading(path, memory_mb, rate, time_limit).run()


def _checked_extension(path: Path) -> str:
    extension = path.suffix.lower()
    if extension not in ACCEPTED_FORMATS:
        raise AudioLoadError(N_("O formato do arquivo não é aceito."), N_("Use arquivos MP3, M4A, WAV ou OGG."))
    if not path.is_file():
        raise AudioLoadError(N_("O arquivo não foi encontrado."), N_("Ele pode ter sido movido, renomeado ou apagado."))
    if path.stat().st_size == 0:
        raise AudioLoadError(CORRUPTED_MESSAGE)
    return extension


EMPTY_AUDIO = np.zeros((0, CHANNELS), dtype=np.float32)


def _audio_library():
    try:
        import av
    except Exception:
        logger.exception("Biblioteca de leitura de áudio indisponível.")
        raise AudioLoadError(N_("A leitura de arquivos de áudio não está disponível."),
                             N_("Instale as dependências com: python -m pip install -r requirements.txt")) from None
    return av


@contextlib.contextmanager
def _reading_errors(extension: str, memory_mb: int):
    try:
        yield
    except AudioLoadError as error:
        if error.reason == MEMORY_MESSAGE:
            raise AudioLoadError(error.reason, memory_hint(memory_mb)) from None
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


class AudioLoading:
    def __init__(self, path: Path, memory_mb: int = 0, rate: int | None = None,
                 time_limit: float = DECODE_TIME_LIMIT_SECONDS) -> None:
        self._extension = _checked_extension(path)
        self._memory_mb = memory_mb
        self._av = _audio_library()
        self._limit = memory_limit_bytes(memory_mb)
        self._time_limit = time_limit
        self._cancel = threading.Event()
        self._done = threading.Event()
        self._listeners_lock = threading.Lock()
        self._listeners: list[Callable[[AudioLoadError | None], None]] = []
        self._thread: threading.Thread | None = None
        self._result: tuple[np.ndarray, int] | None = None
        self._error: AudioLoadError | None = None
        self._canceled = False
        self._samples: _Samples | None = None
        with _reading_errors(self._extension, self._memory_mb):
            container = self._av.open(str(path), mode="r")
            try:
                self._stream, self.rate, self.estimated_frames, self.channels = _prepare(
                    container, ACCEPTED_FORMATS[self._extension], self._limit, rate, self._av)
            except BaseException:
                container.close()
                raise
        self._container = container

    @property
    def done(self) -> bool:
        return self._done.is_set()

    @property
    def progressive(self) -> bool:
        return self.estimated_frames is not None

    def available(self) -> np.ndarray:
        result = self._result
        if result is not None:
            return result[0]
        samples = self._samples
        return EMPTY_AUDIO if samples is None else samples.view()

    def run(self) -> tuple[np.ndarray, int]:
        try:
            with _reading_errors(self._extension, self._memory_mb):
                self._samples = _Samples(self.estimated_frames, self.rate, self._limit, self.channels)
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


def _resized(data: np.ndarray, frames: int) -> np.ndarray:
    try:
        data.resize((frames, data.shape[1]))
        return data
    except ValueError:
        resized = np.empty((frames, data.shape[1]), dtype=np.float32)
        kept = min(frames, len(data))
        resized[:kept] = data[:kept]
        return resized


class _Samples:
    def __init__(self, estimated_frames: float | None, rate: int, limit: int, channels: int = CHANNELS) -> None:
        self.frames = 0
        self._lock = threading.Lock()
        self._limit_frames = limit // (channels * BYTES_PER_SAMPLE)
        self._blocks: list[np.ndarray] | None = None
        self._data: np.ndarray | None = None
        if estimated_frames is None:
            self._blocks = []
            return
        margin = math.ceil(rate * CAPACITY_MARGIN_SECONDS)
        capacity = min(math.ceil(estimated_frames) + margin, self._limit_frames)
        self._data = np.empty((capacity, channels), dtype=np.float32)

    def add(self, block: np.ndarray) -> None:
        end = self.frames + len(block)
        if self._blocks is not None:
            self._blocks.append(block.copy())
            self.frames = end
            return
        if end > len(self._data):
            with self._lock:
                self._grow(end)
        self._data[self.frames:end] = block
        with self._lock:
            self.frames = end

    def view(self) -> np.ndarray:
        with self._lock:
            if self._data is None:
                return EMPTY_AUDIO
            return self._data[:self.frames]

    def _grow(self, needed: int) -> None:
        capacity = max(needed, min(math.ceil(len(self._data) * GROWTH_FACTOR), self._limit_frames))
        data, self._data = self._data, None
        self._data = _resized(data, capacity)

    def result(self) -> np.ndarray | None:
        if self._blocks is not None:
            blocks, self._blocks = self._blocks, []
            return np.concatenate(blocks) if blocks else None
        if self.frames == 0:
            return None
        with self._lock:
            data, self._data = self._data, None
            self._data = _resized(data, self.frames)
            return self._data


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
            time_limit: float, av, cancel: threading.Event, channels: int = CHANNELS) -> np.ndarray:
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
    return np.ascontiguousarray(data, dtype=np.float32)


class AudioPlayer:
    def __init__(self, path: Path, memory_mb: int, outputs) -> None:
        self.path = path
        self.file_name = path.name
        self.volume = VOLUME_MAX
        self._memory_mb = memory_mb
        self._automatic_memory_limit = memory_limit_bytes(memory_mb)
        self._lock = threading.Lock()
        self._frame = 0
        self._marked: int | None = None
        self._playing = False
        self._outputs = outputs
        self._preview: np.ndarray | None = None
        self._editor_frame = 0
        self._loading: AudioLoading | None = AudioLoading(path, memory_mb, outputs.rate())
        self._rate = self._loading.rate
        self._data = np.zeros((0, CHANNELS), dtype=np.float32)
        self._saved = self._data
        self._levels = original_levels(0)
        self._saved_levels = self._levels
        self._effects: dict[str, str] = {}
        self._saved_effects = self._effects
        self._last_family: str | None = None
        self._saved_last_family: str | None = None
        self._before_effect: tuple[np.ndarray, np.ndarray, dict[str, str]] | None = None
        if not outputs.register(self):
            outputs.unregister(self)
            self._loading.cancel()
            raise AudioLoadError(NO_OUTPUT_MESSAGE, NO_OUTPUT_HINT)
        self._loading.start()

    @property
    def loading(self) -> bool:
        return self._loading is not None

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
        levels = original_levels(len(data))
        with self._lock:
            if self._loading is not loading:
                return
            self._data = data
            self._saved = data
            self._levels = levels
            self._saved_levels = levels
            self._loading = None
            self._frame = min(self._frame, len(data))
            if self._marked is not None:
                self._marked = min(self._marked, len(data))

    @property
    def rate(self) -> int:
        return self._rate

    @property
    def data(self) -> np.ndarray:
        self.wait_loaded()
        with self._lock:
            return self._data

    @property
    def cursor_frame(self) -> int:
        with self._lock:
            return self._editor_frame if self._preview is not None else self._frame

    @property
    def marked_frame(self) -> int | None:
        with self._lock:
            return self._marked

    def _audio(self) -> np.ndarray:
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

    def _memory_in_use(self, extra: np.ndarray) -> int:
        used = self._saved.nbytes + extra.nbytes
        if not np.may_share_memory(self._data, self._saved):
            used += self._data.nbytes
        return used

    def _memory_limit(self) -> int:
        if self._memory_mb > 0:
            return memory_limit_bytes(self._memory_mb)
        return self._automatic_memory_limit

    @property
    def previewing(self) -> bool:
        with self._lock:
            return self._preview is not None

    def start_preview(self, candidate: np.ndarray, start: int, end: int) -> None:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None or not 0 <= start < end <= len(candidate):
                raise EditError(*INTERNAL_ERROR)
            if self._memory_in_use(candidate) > self._memory_limit():
                raise EditError(EDIT_MEMORY_MESSAGE, memory_hint(self._memory_mb))
            self._playing = False
            self._editor_frame = self._frame
            self._frame = 0
            self._preview = candidate[start:end]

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
            return self._data is not self._saved

    @property
    def marked(self) -> float | None:
        with self._lock:
            return None if self._marked is None else self._marked / self._rate

    def mark(self) -> float:
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            self._marked = self._frame
            return self._frame / self._rate

    def edit(self, operation: Callable[[np.ndarray, int, int | None], tuple[np.ndarray, int]],
             levels_operation: Callable[[np.ndarray, int, int | None], np.ndarray] | None = None) -> None:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            self._playing = False
            data, cursor = operation(self._data, self._frame, self._marked)
            if levels_operation is None:
                levels = self._levels
            else:
                levels = levels_operation(self._levels, self._frame, self._marked)
            if not isinstance(levels, np.ndarray) or levels.shape != (len(data),):
                raise EditError(*INTERNAL_ERROR)
            used = self._saved.nbytes + level_bytes(levels)
            if not np.may_share_memory(data, self._saved):
                used += data.nbytes
            if used > self._memory_limit():
                raise EditError(EDIT_MEMORY_MESSAGE, memory_hint(self._memory_mb))
            self._data = data
            self._levels = levels
            self._frame = cursor
            self._marked = None
            self._last_family = None
            self._before_effect = None

    def apply_effect(self, candidate: np.ndarray, levels: np.ndarray | None = None,
                     family: str | None = None, effect_id: str | None = None,
                     replacing: bool = False) -> None:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None or (family is None) != (effect_id is None):
                raise EditError(*INTERNAL_ERROR)
            if replacing and (family is None or self._last_family != family or self._before_effect is None):
                raise EditError(*INTERNAL_ERROR)
            levels = self._levels if levels is None else levels
            if not isinstance(levels, np.ndarray) or levels.shape != (len(candidate),):
                raise EditError(*INTERNAL_ERROR)
            used = self._saved.nbytes + level_bytes(levels)
            if not np.may_share_memory(candidate, self._saved):
                used += candidate.nbytes
            limit = self._memory_limit()
            if used > limit:
                raise EditError(EDIT_MEMORY_MESSAGE, memory_hint(self._memory_mb))
            before = self._before_effect if replacing else None
            if family is not None and not replacing:
                kept = self._data.nbytes + level_bytes(self._levels)
                if used + kept <= limit:
                    before = (self._data, self._levels, dict(self._effects))
            self._playing = False
            self._data = candidate
            self._levels = levels
            self._frame = min(self._frame, len(candidate))
            self._marked = None
            if family is not None:
                self._effects = {**self._effects, family: effect_id}
            self._last_family = family
            self._before_effect = before

    @property
    def levels(self) -> np.ndarray:
        self.wait_loaded()
        with self._lock:
            return self._levels

    @property
    def effects(self) -> dict[str, str]:
        with self._lock:
            return dict(self._effects)

    def substitution(self, family: str) -> str:
        with self._lock:
            if family not in self._effects:
                return SUBSTITUTION_NONE
            if self._last_family != family:
                return SUBSTITUTION_NOT_LAST
            if self._before_effect is None:
                return SUBSTITUTION_NO_DATA
            return SUBSTITUTION_READY

    def before_effect(self, family: str) -> tuple[np.ndarray, np.ndarray]:
        self.wait_loaded()
        with self._lock:
            if self._last_family != family or self._before_effect is None:
                raise EditError(*INTERNAL_ERROR)
            data, levels, _ = self._before_effect
            return data, levels

    def load_compatible(self, path: Path) -> np.ndarray:
        data, _ = load_audio(path, self._memory_mb, self._rate)
        return data

    def save(self, path: Path, file_format: str, channel: str, sample_rate: int,
             progress: Progress = None) -> int:
        self.wait_loaded()
        with self._lock:
            self._playing = False
            data, rate, levels = self._data, self._rate, self._levels
            effects, last_family = self._effects, self._last_family
        saved_rate = save_audio(data, rate, path, file_format, channel, sample_rate, progress)
        with self._lock:
            self._saved = data
            self._saved_levels = levels
            self._saved_effects = effects
            self._saved_last_family = last_family
            self.path = path
            self.file_name = path.name
        return saved_rate

    def undo(self) -> None:
        self.wait_loaded()
        with self._lock:
            if self._preview is not None:
                raise EditError(*INTERNAL_ERROR)
            self._playing = False
            self._data = self._saved
            self._levels = self._saved_levels
            self._effects = self._saved_effects
            self._last_family = self._saved_last_family
            self._before_effect = None
            self._frame = min(self._frame, len(self._data))
            self._marked = None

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
            audio = self._audio()
            chunk = audio[self._frame:self._frame + frames]
            if len(chunk) < frames and not self._complete():
                chunk = chunk[:0]
            self._frame += len(chunk)
            if self._frame >= len(audio) and self._complete():
                self._playing = False
            gain = self.volume / VOLUME_MAX
        outdata[:len(chunk)] = chunk * gain
        outdata[len(chunk):] = 0
