import threading
import unittest
from unittest import mock

from src.view.speaker import SapiWorker, Speaker


class FakeOutput:
    def __init__(self, name: str, fail_silence: bool = False) -> None:
        self.name = name
        self.fail_silence = fail_silence
        self.calls = []

    def speak(self, text, interrupt=False):
        self.calls.append(("speak", text, interrupt))

    def silence(self):
        self.calls.append(("silence",))
        if self.fail_silence:
            raise RuntimeError("falha")


class FakeSapi(FakeOutput):
    pass


class FakeAuto:
    def __init__(self, current) -> None:
        self.current = current

    def get_first_available_output(self):
        return self.current


class FakeWorker(FakeOutput):
    def __init__(self) -> None:
        super().__init__("worker")


def make_speaker(current, workers=None) -> tuple[Speaker, FakeAuto]:
    auto = FakeAuto(current)
    created = workers if workers is not None else []

    def factory():
        worker = FakeWorker()
        created.append(worker)
        return worker

    with mock.patch("accessible_output2.outputs.auto.Auto", return_value=auto), \
            mock.patch("accessible_output2.outputs.sapi5.SAPI5", FakeSapi):
        speaker = Speaker(worker_factory=factory)
    return speaker, auto


class SpeakerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.nvda = FakeOutput("NVDA")
        self.sapi = FakeSapi("SAPI5")
        self.workers = []

    def test_screen_reader_speaks_directly_without_worker(self):
        speaker, _ = make_speaker(self.nvda, self.workers)
        speaker.speak("Abrir arquivo")
        self.assertEqual(self.nvda.calls, [("speak", "Abrir arquivo", True)])
        self.assertEqual(self.workers, [])

    def test_screen_reader_active(self):
        for output, expected in ((self.nvda, True), (self.sapi, False), (None, False)):
            with self.subTest(saida=output):
                speaker, _ = make_speaker(output, self.workers)
                self.assertIs(speaker.screen_reader_active, expected)

    def test_screen_reader_query_failure_is_logged(self):
        speaker, auto = make_speaker(self.nvda, self.workers)
        auto.get_first_available_output = mock.Mock(side_effect=OSError)
        with self.assertLogs("src.view.speaker", "WARNING"):
            self.assertFalse(speaker.screen_reader_active)

    def test_windows_voice_goes_through_one_worker(self):
        speaker, _ = make_speaker(self.sapi, self.workers)
        speaker.speak("um")
        speaker.speak("dois", interrupt=False)
        self.assertEqual(len(self.workers), 1)
        self.assertEqual(self.workers[0].calls, [("speak", "um", True), ("speak", "dois", False)])
        self.assertEqual(self.sapi.calls, [])

    def test_windows_voice_is_silenced_when_screen_reader_returns(self):
        speaker, auto = make_speaker(self.sapi, self.workers)
        speaker.speak("um")
        auto.current = self.nvda
        speaker.speak("dois", interrupt=False)
        self.assertEqual(self.workers[0].calls, [("speak", "um", True), ("silence",)])
        self.assertEqual(self.nvda.calls, [("speak", "dois", False)])

    def test_screen_reader_is_silenced_when_windows_voice_takes_over(self):
        speaker, auto = make_speaker(self.nvda, self.workers)
        speaker.speak("um")
        auto.current = self.sapi
        speaker.speak("dois")
        self.assertEqual(self.nvda.calls, [("speak", "um", True), ("silence",)])
        self.assertEqual(self.workers[0].calls, [("speak", "dois", True)])

    def test_silence_failure_still_speaks(self):
        failing = FakeOutput("Outro", fail_silence=True)
        speaker, auto = make_speaker(failing, self.workers)
        speaker.speak("um")
        auto.current = self.nvda
        with self.assertLogs("src.view.speaker", "WARNING") as logs:
            speaker.speak("dois")
        self.assertEqual(self.nvda.calls, [("speak", "dois", True)])
        self.assertIn("Falha ao interromper a fala anterior (RuntimeError)", logs.output[0])

    def test_no_output_available_keeps_last_output(self):
        speaker, auto = make_speaker(self.sapi, self.workers)
        speaker.speak("um")
        auto.current = None
        speaker.speak("dois")
        auto.current = self.nvda
        speaker.speak("três")
        self.assertEqual(self.workers[0].calls, [("speak", "um", True), ("silence",)])
        self.assertEqual(self.nvda.calls, [("speak", "três", True)])

    def test_empty_text_and_unavailable_speech_do_nothing(self):
        speaker, _ = make_speaker(self.nvda, self.workers)
        speaker.speak("")
        self.assertEqual(self.nvda.calls, [])
        with mock.patch("accessible_output2.outputs.auto.Auto", side_effect=OSError):
            with self.assertLogs("src.view.speaker", "ERROR"):
                broken = Speaker()
        self.assertFalse(broken.available)
        broken.speak("nada")


class BlockedFactory:
    def __init__(self, output) -> None:
        self.output = output
        self.release = threading.Event()
        self.thread = None

    def __call__(self):
        self.thread = threading.current_thread()
        self.release.wait(5)
        return self.output


class SapiWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.output = FakeOutput("SAPI5")
        self.factory = BlockedFactory(self.output)
        self.worker = SapiWorker(factory=self.factory)

    def finish(self) -> None:
        self.factory.release.set()
        done = threading.Event()
        self.worker._queue.put(("__fim__", False))
        for _ in range(500):
            if self.output.calls and self.output.calls[-1] == ("speak", "__fim__", False):
                done.set()
                break
            threading.Event().wait(0.01)
        self.assertTrue(done.is_set())
        self.output.calls.pop()
        self.worker.close()

    def test_voice_is_created_and_used_in_its_own_thread(self):
        self.worker.speak("um", interrupt=True)
        self.finish()
        self.assertIsNot(self.factory.thread, threading.current_thread())
        self.assertEqual(self.output.calls, [("speak", "um", True)])

    def test_interrupt_discards_pending_speech(self):
        self.worker.speak("um", interrupt=True)
        self.worker.speak("dois", interrupt=False)
        self.worker.speak("três", interrupt=True)
        self.finish()
        self.assertEqual(self.output.calls, [("speak", "três", True)])

    def test_queued_speech_without_interrupt_is_kept(self):
        self.worker.speak("um", interrupt=True)
        self.worker.speak("dois", interrupt=False)
        self.finish()
        self.assertEqual(self.output.calls, [("speak", "um", True), ("speak", "dois", False)])

    def test_silence_discards_pending_speech(self):
        self.worker.speak("um", interrupt=True)
        self.worker.silence()
        self.finish()
        self.assertEqual(self.output.calls, [("silence",)])

    def test_speech_failure_is_logged_and_worker_continues(self):
        self.output.speak = mock.Mock(side_effect=[RuntimeError("x"), None, None])
        with self.assertLogs("src.view.speaker", "WARNING") as logs:
            self.worker.speak("um")
            self.factory.release.set()
            for _ in range(500):
                if self.output.speak.call_count:
                    break
                threading.Event().wait(0.01)
            self.worker.speak("dois")
            for _ in range(500):
                if self.output.speak.call_count == 2:
                    break
                threading.Event().wait(0.01)
            self.worker.close()
        self.assertIn("Falha ao falar pela voz do Windows (RuntimeError)", logs.output[0])
        self.assertEqual(self.output.speak.call_count, 2)


class SapiWorkerStartFailureTests(unittest.TestCase):
    def test_start_failure_is_logged_and_speech_is_ignored(self):
        with self.assertLogs("src.view.speaker", "ERROR") as logs:
            worker = SapiWorker(factory=mock.Mock(side_effect=OSError))
            worker.speak("um")
            worker.close()
        self.assertIn("Não foi possível iniciar a voz do Windows.", logs.output[0])
        self.assertFalse(worker._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
