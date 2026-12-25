from collections.abc import Mapping
from fractions import Fraction

import numpy as np

from src.models import audio_buffer
from src.models.audio_track import AudioTrack
from src.models.effects import progress
from src.models.effects.contract import SOURCE_ASKED, EffectParameter, EffectSpec
from src.models.effects.errors import INTERNAL_ERROR, EffectError
from src.translator.language import N_

BASS_FAMILY = "graves"
TREBLE_FAMILY = "agudos"
GAIN = "ganho_db"
GAIN_MIN = -20
GAIN_MAX = 20
GAIN_DEFAULT = 0
GAIN_STEP = 1
GAIN_BIG_STEP = 5
BASS_FREQUENCY = 100
TREBLE_FREQUENCY = 3000
EDGE_SECONDS = 0.015
BLOCK_FRAMES = 1 << 16
NO_CHANGE = (N_("Com 0 dB o áudio não é alterado."), N_("Escolha um valor diferente de zero."))

GAIN_PARAMETER = EffectParameter(
    name=GAIN,
    label=N_("Ajuste em decibéis"),
    minimum=GAIN_MIN,
    maximum=GAIN_MAX,
    default=GAIN_DEFAULT,
    source=SOURCE_ASKED,
    slider=True,
    suffix=" dB",
    step=GAIN_STEP,
    big_step=GAIN_BIG_STEP,
)


def _layout(channels: int) -> str:
    return "mono" if channels == 1 else "stereo"


def _graph(kind: str, gain: int, frequency: int, rate: int, channels: int):
    import av.filter

    graph = av.filter.Graph()
    source = graph.add_abuffer(format="flt", sample_rate=rate, layout=_layout(channels),
                               time_base=Fraction(1, rate))
    shelf = graph.add(kind, f"g={gain}:f={frequency}")
    sink = graph.add("abuffersink")
    source.link_to(shelf)
    shelf.link_to(sink)
    graph.configure()
    return graph


def _frame(samples: np.ndarray, rate: int, channels: int, position: int):
    import av

    frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(samples).reshape(1, -1), format="flt",
                                       layout=_layout(channels))
    frame.sample_rate = rate
    frame.pts = position
    frame.time_base = Fraction(1, rate)
    return frame


def _samples(frame, channels: int) -> np.ndarray:
    data = frame.to_ndarray()
    if frame.format.is_planar:
        return data.T
    return data.reshape(-1, channels)


class _Writer:
    def __init__(self, length: int, channels: int) -> None:
        self.length = length
        self.channels = channels
        self.written = 0
        self.blocks: list[np.ndarray] = []
        self._block: np.ndarray | None = None
        self._filled = 0

    def write(self, samples: np.ndarray) -> None:
        if self.written + len(samples) > self.length:
            raise EffectError(*INTERNAL_ERROR)
        offset = 0
        while offset < len(samples):
            if self._block is None:
                self._block = audio_buffer.empty((min(BLOCK_FRAMES, self.length - self.written), self.channels))
                self._filled = 0
            count = min(len(samples) - offset, len(self._block) - self._filled)
            self._block[self._filled:self._filled + count] = samples[offset:offset + count]
            self._filled += count
            self.written += count
            offset += count
            if self._filled == len(self._block):
                self.blocks.append(self._block)
                self._block = None


def _drain(graph, writer: _Writer) -> None:
    import av

    while True:
        try:
            frame = graph.pull()
        except (av.error.BlockingIOError, av.error.EOFError):
            return
        writer.write(_samples(frame, writer.channels))


def _crossfade(blocks: list[np.ndarray], data: AudioTrack, edge: int) -> None:
    if edge <= 0:
        return
    rising = np.linspace(0.0, 1.0, edge, dtype=np.float32)[:, np.newaxis]
    length = len(data)
    for start, ramp in ((0, rising), (length - edge, rising[::-1])):
        offset = 0
        for block in blocks:
            first, last = max(start, offset), min(start + edge, offset + len(block))
            if first < last:
                dry = data.scratch(first, last)
                piece = block[first - offset:last - offset]
                weight = ramp[first - start:last - start]
                piece[...] = dry + (piece - dry) * weight
            offset += len(block)


def _shelf(data: "AudioTrack | np.ndarray", rate: int, parameters: Mapping[str, int],
           kind: str, frequency: int) -> AudioTrack:
    gain = parameters[GAIN]
    if gain == 0:
        raise EffectError(*NO_CHANGE)
    data = AudioTrack.wrap(data)
    channels = data.channels or 1
    length = len(data)
    graph = _graph(kind, gain, frequency, rate, channels)
    writer = _Writer(length, channels)
    for start in range(0, length, BLOCK_FRAMES):
        stop = min(start + BLOCK_FRAMES, length)
        graph.push(_frame(data.scratch(start, stop), rate, channels, start))
        _drain(graph, writer)
        progress.report(stop / length)
    graph.push(None)
    _drain(graph, writer)
    if writer.written != length:
        raise EffectError(*INTERNAL_ERROR)
    _crossfade(writer.blocks, data, min(round(EDGE_SECONDS * rate), length // 2))
    return AudioTrack(writer.blocks, data.channels)


def bass(data: np.ndarray, rate: int, parameters: Mapping[str, int]) -> AudioTrack:
    return _shelf(data, rate, parameters, "bass", BASS_FREQUENCY)


def treble(data: np.ndarray, rate: int, parameters: Mapping[str, int]) -> AudioTrack:
    return _shelf(data, rate, parameters, "treble", TREBLE_FREQUENCY)


BASS = EffectSpec(
    effect_id="graves",
    label=N_("Graves"),
    key="G",
    family=BASS_FAMILY,
    uses_selection=True,
    parameters=(GAIN_PARAMETER,),
    help_text="Aumenta ou reduz os sons graves, de -20 a +20 dB, no áudio inteiro ou no trecho selecionado.",
    process=bass,
    blocks=True,
)

TREBLE = EffectSpec(
    effect_id="agudos",
    label=N_("Agudos"),
    key="H",
    family=TREBLE_FAMILY,
    uses_selection=True,
    parameters=(GAIN_PARAMETER,),
    help_text="Aumenta ou reduz os sons agudos, de -20 a +20 dB, no áudio inteiro ou no trecho selecionado.",
    process=treble,
    blocks=True,
)
