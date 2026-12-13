import time
from collections.abc import Callable

import numpy as np

from src.models.audio_player import AudioLoading
from src.models.save_feedback import percent
from src.translator.language import N_, formatted

LOADING_TEXT = N_("Carregando o arquivo.")
POLL_SECONDS = 0.1


def loading_progress_text(fraction: float) -> str:
    return formatted("Carregando: {porcentagem} por cento.", porcentagem=percent(fraction))


def run_loading(loading: AudioLoading, report: Callable[[float], None],
                wait: Callable[[float], None] = time.sleep) -> np.ndarray:
    loading.start()
    try:
        while not loading.done:
            report(loading.fraction or 0.0)
            wait(POLL_SECONDS)
    except BaseException:
        loading.cancel()
        raise
    data, _ = loading.result()
    return data
