import math
from collections.abc import Mapping

import numpy as np

from src.models import audio_buffer
from src.models.audio_track import AudioTrack
from src.models.effects import progress
from src.models.effects.contract import CHANNELS, SOURCE_SETTINGS, EffectParameter, EffectSpec
from src.models.settings import RANGES, Settings
from src.translator.language import N_

FAMILY = "eco"
DELAY = "echo_delay"
MIX = "echo_percent"
FEEDBACK = 0.5
SUPER_FEEDBACK = 0.7
SUPER_MIX_FACTOR = 1.5
SILENCE = 0.001
BLOCK_FRAMES = 1 << 18

_DEFAULTS = Settings()

PARAMETERS = (
    EffectParameter(DELAY, "Milissegundos para o eco", RANGES[DELAY].minimum, RANGES[DELAY].maximum,
                    _DEFAULTS.echo_delay, SOURCE_SETTINGS),
    EffectParameter(MIX, "Percentual do eco", RANGES[MIX].minimum, RANGES[MIX].maximum,
                    _DEFAULTS.echo_percent, SOURCE_SETTINGS),
)


def repetitions(mix: float, feedback: float) -> int:
    if mix <= SILENCE:
        return 0
    return math.floor(math.log(SILENCE / mix) / math.log(feedback)) + 1


def _echo(data: "AudioTrack | np.ndarray", rate: int, parameters: Mapping[str, int],
          mix_factor: float, feedback: float) -> AudioTrack:
    data = AudioTrack.wrap(data)
    delay = max(1, round(parameters[DELAY] * rate / 1000))
    mix = min(1.0, parameters[MIX] / 100 * mix_factor)
    count = repetitions(mix, feedback)
    gains = [np.float32(mix * feedback ** index) for index in range(count)]
    length = len(data)
    total = length + count * delay
    blocks = []
    work = np.empty((min(BLOCK_FRAMES, length), data.channels), dtype=np.float32)
    for start in range(0, total, BLOCK_FRAMES):
        stop = min(start + BLOCK_FRAMES, total)
        block = audio_buffer.empty((stop - start, data.channels))
        own = min(stop, length)
        if own > start:
            data.read_into(start, block[:own - start])
            block[own - start:] = 0
        else:
            block[...] = 0
        for index, gain in enumerate(gains):
            offset = (index + 1) * delay
            first, last = max(start, offset), min(stop, offset + length)
            if first < last:
                repeated = work[:last - first]
                data.read_into(first - offset, repeated)
                repeated *= gain
                block[first - start:last - start] += repeated
        blocks.append(block)
        progress.report(stop / total)
    return AudioTrack(blocks, data.channels)


def echo(data: np.ndarray, rate: int, parameters: Mapping[str, int]) -> np.ndarray:
    return _echo(data, rate, parameters, 1.0, FEEDBACK)


def super_echo(data: np.ndarray, rate: int, parameters: Mapping[str, int]) -> np.ndarray:
    return _echo(data, rate, parameters, SUPER_MIX_FACTOR, SUPER_FEEDBACK)


ECHO = EffectSpec(
    effect_id="eco",
    label=N_("Eco"),
    key="E",
    family=FAMILY,
    uses_selection=True,
    parameters=PARAMETERS,
    help_text="Acrescenta repetições do som, com o intervalo e o percentual definidos em Configurações, "
              "guia Efeitos de áudio.",
    process=echo,
    adds_tail=True,
    blocks=True,
)

SUPER_ECHO = EffectSpec(
    effect_id="super_eco",
    label=N_("Super eco"),
    key="S",
    family=FAMILY,
    uses_selection=True,
    parameters=PARAMETERS,
    help_text="Eco mais alto e mais longo, a partir dos mesmos valores das configurações.",
    process=super_echo,
    adds_tail=True,
    blocks=True,
)
