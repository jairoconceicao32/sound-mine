import logging
import os
import tempfile
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import numpy as np

from src.models.errors import SoundMineError
from src.translator.language import N_

logger = logging.getLogger(__name__)

SAVE_FORMATS = ("mp3", "m4a", "wav", "ogg")
MONO = "Mono"
BIT_RATE = 192000
BLOCK_SECONDS = 1
MAX_RATES = {"mp3": 48000}
PERMISSION_MESSAGE = N_("Sem permissão para gravar nessa pasta, ou o arquivo está em uso.")
PERMISSION_HINT = N_("Escolha outra pasta, como Documentos, ou feche o programa que está usando o arquivo.")
SAVE_FAILED_MESSAGE = N_("Não foi possível salvar o arquivo.")
NOTHING_TO_SAVE = N_("Não há áudio para salvar.")
SAVE_FAILED_HINT = N_("Verifique se há espaço livre no disco ou escolha outra pasta.")
CODECS = {
    "mp3": ("mp3", "libmp3lame", 1152),
    "m4a": ("ipod", "aac", 1024),
}


class AudioSaveError(SoundMineError):
    pass


class SaveCanceled(Exception):
    pass


def output_rate(file_format: str, requested_rate: int) -> int:
    return min(requested_rate, MAX_RATES.get(file_format, requested_rate))


def converted_blocks(data: np.ndarray, rate: int, target_rate: int, mono: bool) -> Iterator[np.ndarray]:
    import av
    layout = "mono" if mono else "stereo"
    channels = 1 if mono else 2
    resampler = av.AudioResampler(format="flt", layout=layout, rate=target_rate)
    step = rate * BLOCK_SECONDS
    for start in range(0, len(data), step):
        chunk = np.ascontiguousarray(data[start:start + step], dtype=np.float32)
        if chunk.shape[1] == 1:
            chunk = np.repeat(chunk, 2, axis=1)
        frame = av.AudioFrame.from_ndarray(chunk.reshape(1, -1), format="flt", layout="stereo")
        frame.sample_rate = rate
        for out in resampler.resample(frame):
            yield np.clip(out.to_ndarray().reshape(-1, channels), -1.0, 1.0)
    for out in resampler.resample(None):
        yield np.clip(out.to_ndarray().reshape(-1, channels), -1.0, 1.0)


def rechunked(blocks: Iterable[np.ndarray], size: int) -> Iterator[np.ndarray]:
    pending: np.ndarray | None = None
    for block in blocks:
        pending = block if pending is None or len(pending) == 0 else np.concatenate((pending, block))
        usable = len(pending) - len(pending) % size
        for start in range(0, usable, size):
            yield pending[start:start + size]
        pending = pending[usable:]
    if pending is not None and len(pending):
        yield pending


def expected_frames(length: int, rate: int, target_rate: int) -> int:
    return max(1, round(length * target_rate / rate))


Progress = Callable[[float], None] | None


def save_audio(data: np.ndarray, rate: int, path: Path, file_format: str,
               channel: str, sample_rate: int, progress: Progress = None) -> int:
    if file_format not in SAVE_FORMATS:
        raise AudioSaveError(N_("O formato de gravação configurado não é válido."),
                             N_("Escolha um formato em Configurações, guia Geral."))
    if path.suffix.lower() != f".{file_format}":
        raise AudioSaveError(
            N_("O arquivo será salvo no formato {formato}, definido nas configurações."),
            N_("Use a extensão {extensão}."),
            {"formato": file_format.upper(), "extensão": f".{file_format}"},
        )
    if len(data) == 0:
        raise AudioSaveError(NOTHING_TO_SAVE)
    target_rate = output_rate(file_format, sample_rate)
    mono = channel == MONO

    folder = path.parent
    if not folder.is_dir():
        raise AudioSaveError(N_("A pasta escolhida não existe."), N_("Escolha outra pasta."))
    try:
        handle, temporary = tempfile.mkstemp(prefix=".sound_mine_", suffix=path.suffix, dir=folder)
    except PermissionError:
        raise AudioSaveError(PERMISSION_MESSAGE, PERMISSION_HINT) from None
    except OSError as error:
        logger.error("Falha ao criar o arquivo temporário de gravação (%s, errno %s).",
                     type(error).__name__, error.errno)
        raise AudioSaveError(SAVE_FAILED_MESSAGE, SAVE_FAILED_HINT) from None
    os.close(handle)
    temporary = Path(temporary)
    try:
        blocks = converted_blocks(data, rate, target_rate, mono)
        expected = expected_frames(len(data), rate, target_rate)
        if file_format in CODECS:
            written = _encode(blocks, expected, target_rate, temporary, file_format, mono, progress)
        else:
            written = _write_soundfile(blocks, expected, target_rate, temporary, file_format, mono, progress)
        if written == 0:
            raise AudioSaveError(NOTHING_TO_SAVE)
        if progress is not None:
            progress(1.0)
        os.replace(temporary, path)
    except (AudioSaveError, SaveCanceled):
        temporary.unlink(missing_ok=True)
        raise
    except PermissionError:
        temporary.unlink(missing_ok=True)
        raise AudioSaveError(PERMISSION_MESSAGE, PERMISSION_HINT) from None
    except Exception:
        logger.exception("Falha ao salvar o arquivo de áudio (formato %s).", file_format)
        temporary.unlink(missing_ok=True)
        raise AudioSaveError(SAVE_FAILED_MESSAGE, SAVE_FAILED_HINT) from None
    return target_rate


def _encode(blocks: Iterable[np.ndarray], expected: int, rate: int, path: Path, file_format: str,
            mono: bool, progress: Progress = None) -> int:
    import av
    container_format, codec, frame_size = CODECS[file_format]
    layout = "mono" if mono else "stereo"
    written = 0
    with av.open(str(path), mode="w", format=container_format) as container:
        stream = container.add_stream(codec, rate=rate, layout=layout)
        stream.bit_rate = BIT_RATE
        for chunk in rechunked(blocks, frame_size):
            frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(chunk.T), format="fltp", layout=layout)
            frame.sample_rate = rate
            frame.pts = written
            for packet in stream.encode(frame):
                container.mux(packet)
            written += len(chunk)
            _report(progress, written, expected)
        for packet in stream.encode(None):
            container.mux(packet)
    return written


def _write_soundfile(blocks: Iterable[np.ndarray], expected: int, rate: int, path: Path, file_format: str,
                     mono: bool, progress: Progress = None) -> int:
    import soundfile
    options = {"format": "WAV", "subtype": "PCM_16"}
    if file_format == "ogg":
        options = {"format": "OGG", "subtype": "VORBIS"}
    written = 0
    with soundfile.SoundFile(str(path), "w", rate, 1 if mono else 2, **options) as file:
        for chunk in rechunked(blocks, rate * BLOCK_SECONDS):
            file.write(chunk)
            written += len(chunk)
            _report(progress, written, expected)
    return written


def _report(progress: Progress, done: int, total: int) -> None:
    if progress is not None:
        progress(min(done, total) / total)
