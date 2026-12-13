import unittest

import numpy as np

from src.models.audio_save import SaveCanceled
from src.models.load_feedback import loading_progress_text, run_loading


class StepLoading:
    def __init__(self, steps: int) -> None:
        self.steps = steps
        self.ticks = 0
        self.started = False
        self.canceled = False

    @property
    def done(self) -> bool:
        return self.ticks >= self.steps

    @property
    def fraction(self) -> float:
        return self.ticks / self.steps

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.canceled = True

    def result(self):
        return np.ones((3, 2), dtype=np.float32), 48000

    def tick(self, seconds: float) -> None:
        self.ticks += 1


class RunLoadingTests(unittest.TestCase):
    def test_reports_progress_and_returns_audio(self):
        loading = StepLoading(4)
        reported = []
        data = run_loading(loading, reported.append, loading.tick)
        self.assertTrue(loading.started)
        self.assertEqual(reported, [0.0, 0.25, 0.5, 0.75])
        self.assertEqual(data.shape, (3, 2))

    def test_cancel_stops_the_loading(self):
        loading = StepLoading(10)

        def report(fraction: float) -> None:
            if fraction >= 0.3:
                raise SaveCanceled()

        with self.assertRaises(SaveCanceled):
            run_loading(loading, report, loading.tick)
        self.assertTrue(loading.canceled)


class LoadingTextTests(unittest.TestCase):
    def test_progress_text_used_when_adding_audio(self):
        self.assertEqual(loading_progress_text(0.5), "Carregando: 50 por cento.")
        self.assertEqual(loading_progress_text(1.5), "Carregando: 100 por cento.")


if __name__ == "__main__":
    unittest.main()
