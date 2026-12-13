from collections.abc import Mapping

import numpy as np

from src.models import audio_buffer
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


def _curve(data: np.ndarray, rate: int, parameters: Mapping[str, int], rising: bool) -> np.ndarray:
    frames = _frames(len(data), rate, parameters)
    start, end = (0.0, 1.0) if rising else (1.0, 0.0)
    return np.linspace(start, end, frames, dtype=np.float32)


def _frames(length: int, rate: int, parameters: Mapping[str, int]) -> int:
    frames = parameters[DURATION] * rate
    if frames > length:
        raise EffectError(*TOO_LONG)
    return frames


def fade_in_region(length: int, rate: int, parameters: Mapping[str, int]) -> tuple[int, int]:
    return 0, _frames(length, rate, parameters)


def fade_out_region(length: int, rate: int, parameters: Mapping[str, int]) -> tuple[int, int]:
    return length - _frames(length, rate, parameters), length


def fade_in(data: np.ndarray, rate: int, parameters: Mapping[str, int]) -> np.ndarray:
    curve = _curve(data, rate, parameters, rising=True)
    result = audio_buffer.copy(data)
    result[:len(curve)] *= curve[:, np.newaxis]
    return result


def fade_out(data: np.ndarray, rate: int, parameters: Mapping[str, int]) -> np.ndarray:
    curve = _curve(data, rate, parameters, rising=False)
    result = audio_buffer.copy(data)
    result[len(result) - len(curve):] *= curve[:, np.newaxis]
    return result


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
)
