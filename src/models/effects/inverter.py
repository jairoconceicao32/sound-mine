from collections.abc import Mapping

import numpy as np

from src.models import audio_buffer
from src.models.effects.contract import EffectSpec
from src.translator.language import N_


def inverter(data: np.ndarray, rate: int, parameters: Mapping[str, int]) -> np.ndarray:
    return audio_buffer.copy(data[::-1])

INVERTER = EffectSpec(
    effect_id = "inverter",
    label = N_("Inverter o áudio"),
    key = "t",
    family = None,
    uses_selection = True,
    parameters=(),
    help_text ="Toca o áudio de trás para frente",
    process=inverter
)