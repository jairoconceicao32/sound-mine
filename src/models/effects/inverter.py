from collections.abc import Mapping

import numpy as np

from src.models import audio_buffer
from src.models.audio_track import BLOCK_FRAMES, AudioTrack
from src.models.effects import progress
from src.models.effects.contract import EffectSpec
from src.translator.language import N_


def inverter(data: "AudioTrack | np.ndarray", rate: int, parameters: Mapping[str, int]) -> AudioTrack:
    data = AudioTrack.wrap(data)
    length = len(data)
    blocks = []
    for end in range(length, 0, -BLOCK_FRAMES):
        start = max(0, end - BLOCK_FRAMES)
        block = audio_buffer.empty((end - start, data.channels))
        block[...] = data.scratch(start, end)[::-1]
        blocks.append(block)
        progress.report((length - start) / length)
    return AudioTrack(blocks, data.channels)


INVERTER = EffectSpec(
    effect_id = "inverter",
    label = N_("Inverter o áudio"),
    key = "t",
    family = None,
    uses_selection = True,
    parameters=(),
    help_text ="Toca o áudio de trás para frente",
    process=inverter,
    blocks=True,
)