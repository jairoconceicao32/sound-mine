from collections.abc import Mapping

import numpy as np

from src.models import audio_buffer
from src.models.audio_track import BLOCK_FRAMES, AudioTrack
from src.models.effects import progress
from src.models.effects.contract import SOURCE_ASKED, EffectParameter, EffectSpec
from src.models.effects.errors import EffectError
from src.translator.language import N_

DURATION = "duracao"
DURATION_MIN = 1
DURATION_MAX = 60
DURATION_DEFAULT = 5
TOO_LONG = (N_("A duração informada é maior que o trecho disponível."), N_("Informe uma duração menor."))

DURATION_PARAMETER = EffectParameter(
    name=DURATION,
    label=N_("Duração em segundos"),
    minimum=DURATION_MIN,
    maximum=DURATION_MAX,
    default=DURATION_DEFAULT,
    source=SOURCE_ASKED,
)


def _faded(data: "AudioTrack | np.ndarray", first: int, curve: np.ndarray) -> AudioTrack:
    data = AudioTrack.wrap(data)
    length, last = len(data), first + len(curve)
    blocks = []
    for start in range(0, length, BLOCK_FRAMES):
        stop = min(start + BLOCK_FRAMES, length)
        block = audio_buffer.empty((stop - start, data.channels))
        data.read_into(start, block)
        begin, end = max(start, first), min(stop, last)
        if begin < end:
            block[begin - start:end - start] *= curve[begin - first:end - first, np.newaxis]
        blocks.append(block)
        progress.report(stop / length)
    return AudioTrack(blocks, data.channels)


def _frames(length: int, rate: int, parameters: Mapping[str, int]) -> int:
    frames = parameters[DURATION] * rate
    if frames > length:
        raise EffectError(*TOO_LONG)
    return frames


def fade_in_region(length: int, rate: int, parameters: Mapping[str, int]) -> tuple[int, int]:
    return 0, _frames(length, rate, parameters)


def fade_out_region(length: int, rate: int, parameters: Mapping[str, int]) -> tuple[int, int]:
    return length - _frames(length, rate, parameters), length


def fade_in(data: "AudioTrack | np.ndarray", rate: int, parameters: Mapping[str, int]) -> AudioTrack:
    frames = _frames(len(data), rate, parameters)
    return _faded(data, 0, np.linspace(0.0, 1.0, frames, dtype=np.float32))


def fade_out(data: "AudioTrack | np.ndarray", rate: int, parameters: Mapping[str, int]) -> AudioTrack:
    frames = _frames(len(data), rate, parameters)
    return _faded(data, len(data) - frames, np.linspace(1.0, 0.0, frames, dtype=np.float32))


FADE_IN = EffectSpec(
    effect_id="fade_in",
    label=N_("Fade in"),
    key="I",
    family=None,
    uses_selection=True,
    parameters=(DURATION_PARAMETER,),
    help_text="Aumenta gradativamente o volume a partir do silêncio, no início do áudio ou do trecho selecionado.",
    process=fade_in,
    region=fade_in_region,
    blocks=True,
)

FADE_OUT = EffectSpec(
    effect_id="fade_out",
    label=N_("Fade out"),
    key="O",
    family=None,
    uses_selection=True,
    parameters=(DURATION_PARAMETER,),
    help_text="Reduz gradativamente o volume até o silêncio, no final do áudio ou do trecho selecionado.",
    process=fade_out,
    region=fade_out_region,
    blocks=True,
)
