import math
from collections.abc import Mapping

import numpy as np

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


def _echo(data: np.ndarray, rate: int, parameters: Mapping[str, int],
          mix_factor: float, feedback: float) -> np.ndarray:
    delay = max(1, round(parameters[DELAY] * rate / 1000))
    mix = min(1.0, parameters[MIX] / 100 * mix_factor)
    count = repetitions(mix, feedback)
    result = np.zeros((len(data) + count * delay, data.shape[1]), dtype=np.float32)
    result[:len(data)] = data
    for index in range(count):
        offset = (index + 1) * delay
        gain = np.float32(mix * feedback ** index)
        for start in range(0, len(data), BLOCK_FRAMES):
            stop = min(start + BLOCK_FRAMES, len(data))
            result[offset + start:offset + stop] += data[start:stop] * gain
        progress.report((index + 1) / count)
    return result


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
)
