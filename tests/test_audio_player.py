import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import wx

from src.models import audio_player
from src.models.audio_edit import EditError
from src.models.audio_output import OutputCoordinator, output_message
from src.models.audio_player import AudioLoadError, AudioPlayer, PlaybackError
from src.models.errors import PLAY, SoundMineError
from src.models.screen_manager import ScreenManager
from src.view.interface_sounds import InterfaceSounds
from src.view.player_screen import WAITING_TEXT, PlayerScreen
from tests.test_audio_output import HEADSET, OTHER_RATE, SPEAKERS, Clock, FakeBackend, FakeClient
from tests.test_exit_flow import FakeAnnouncer, FakeSettings, FakeSounds, FakeSpeaker, ScreenFlowCase, flush

RATE = 48000

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


def fake_load(path, memory_mb, rate):
    return np.zeros((rate * 10, 2), dtype=np.float32), rate


def loading_from(load):
    class FakeLoading:
        done = True
        progressive = True
        elapsed = 0.0
        fraction = 1.0

        def __init__(self, path, memory_mb, rate, large_file_editing=True):
            self.large_file_editing = large_file_editing
            self._data, self.rate = load(path, memory_mb, rate)
            self.estimated_frames = len(self._data)

        def available(self):
            return self._data

        def wait_frames(self, frames):
            pass

        def start(self):
            pass

        def cancel(self):
            pass

        def when_done(self, listener):
            listener(None)

        def result(self):
            return self._data, self.rate

    return FakeLoading


class PlayerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.backend = FakeBackend([HEADSET, SPEAKERS], HEADSET)
        self.clock = Clock()
        self.outputs = OutputCoordinator(self.backend, self.clock)
        self.messages: list[str] = []
        self.outputs.set_listener(self.messages.append)
        self.sounds = FakeClient()
        self.outputs.register(self.sounds)
        patcher = mock.patch.object(audio_player, "AudioLoading", loading_from(fake_load))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.player = AudioPlayer(Path("musica.wav"), 0, self.outputs)

    def player_output(self):
        return self.outputs._outputs[self.player]

    def disconnect_headset(self) -> None:
        self.backend.disconnect(HEADSET, SPEAKERS)
        self.player_output().on_failure()
        self.outputs.check()


class AutomaticMemoryTests(PlayerCase):
    def test_automatic_budget_stays_stable_after_opening(self):
        budget = self.player._memory_limit()
        with mock.patch("src.models.memory_budget.available_memory_bytes", return_value=0):
            self.player.wait_loaded()
            self.player.edit(lambda data, cursor, mark: (data, cursor))
            self.assertEqual(self.player._memory_limit(), budget)

    def test_manual_limit_remains_authoritative(self):
        self.player._memory_mb = 512
        with mock.patch("src.models.memory_budget.available_memory_bytes", return_value=0):
            self.assertEqual(self.player._memory_limit(), 512 * 1024 ** 2)

    def test_additional_audio_checks_current_available_memory(self):
        with mock.patch.object(audio_player, "load_audio", return_value=(self.player.data, RATE)) as load:
            self.player.load_compatible(Path("outro.wav"))
        load.assert_called_once_with(Path("outro.wav"), 0, RATE, large_file_editing=False)


class PlayerOutputTests(PlayerCase):
    def test_player_opens_output_at_its_rate(self):
        self.assertTrue(self.player.has_output)
        self.assertEqual(self.player_output().device, HEADSET)
        self.assertEqual(self.player_output().rate, RATE)

    def test_no_output_when_opening_raises_load_error(self):
        self.backend.fail_open = True
        with self.assertRaises(AudioLoadError):
            AudioPlayer(Path("outro.wav"), 0, self.outputs)
        self.assertEqual(len(self.outputs._clients), 2)

    def test_playback_error_is_a_sound_mine_error(self):
        self.assertTrue(issubclass(PlaybackError, SoundMineError))

    def test_playing_keeps_playing_from_same_position_after_switch(self):
        self.player.seek(3)
        self.player.play()
        frame = self.player._frame
        self.disconnect_headset()
        self.assertTrue(self.player.playing)
        self.assertFalse(self.player.waiting)
        self.assertEqual(self.player._frame, frame)
        self.assertEqual(self.player_output().device, SPEAKERS)
        self.assertEqual(self.messages, [output_message(SPEAKERS)])

    def test_paused_stays_paused_after_switch(self):
        self.player.seek(3)
        self.disconnect_headset()
        self.assertFalse(self.player.playing)
        self.assertAlmostEqual(self.player.position(), 3)

    def test_player_keeps_its_rate_on_device_with_other_rate(self):
        self.backend.devices.append(OTHER_RATE)
        self.backend.disconnect(HEADSET, OTHER_RATE)
        self.backend.devices.remove(SPEAKERS)
        self.player_output().on_failure()
        self.outputs.check()
        self.assertEqual(self.player_output().device, OTHER_RATE)
        self.assertEqual(self.player_output().rate, RATE)
        self.assertEqual(self.outputs._outputs[self.sounds].rate, 44100)

    def test_without_any_output_play_intention_is_kept(self):
        self.player.play()
        self.backend.devices.clear()
        self.backend.default = None
        self.player_output().on_failure()
        self.outputs.check()
        self.assertTrue(self.player.playing)
        self.assertTrue(self.player.waiting)
        self.backend.connect(SPEAKERS, new_default=SPEAKERS)
        self.clock.now += 2
        self.outputs.check()
        self.assertTrue(self.player.playing)
        self.assertFalse(self.player.waiting)

    def test_paused_without_output_stays_paused_when_output_returns(self):
        self.backend.devices.clear()
        self.backend.default = None
        self.player_output().on_failure()
        self.outputs.check()
        self.backend.connect(SPEAKERS, new_default=SPEAKERS)
        self.clock.now += 2
        self.outputs.check()
        self.assertFalse(self.player.playing)

    def test_play_without_any_device_waits_instead_of_failing(self):
        self.player_output().alive = False
        self.backend.devices.clear()
        self.backend.default = None
        self.player.play()
        self.assertTrue(self.player.playing)
        self.assertTrue(self.player.waiting)

    def test_play_when_output_cannot_start_raises_and_pauses(self):
        self.player_output().alive = False
        self.backend.fail_open = True
        with self.assertRaises(PlaybackError):
            self.player.play()
        self.assertFalse(self.player.playing)

    def test_play_recovers_stopped_output_before_playing(self):
        self.player_output().alive = False
        self.player.play()
        self.assertTrue(self.player.playing)
        self.assertTrue(self.player.has_output)
        self.assertEqual(self.backend.restarts, 1)

    def test_play_with_healthy_output_does_not_restart(self):
        self.player.play()
        self.assertTrue(self.player.playing)
        self.assertEqual(self.backend.restarts, 0)

    def test_edit_after_switch_still_works(self):
        self.disconnect_headset()
        self.player.edit(lambda data, cursor, marked: (data[RATE:], 0),
                         lambda levels, cursor, marked: levels[RATE:])
        self.assertTrue(self.player.has_changes)
        self.player.undo()
        self.assertFalse(self.player.has_changes)

    def test_edit_that_changes_length_needs_levels(self):
        with self.assertRaises(EditError):
            self.player.edit(lambda data, cursor, marked: (data[RATE:], 0))
        self.assertFalse(self.player.has_changes)

    def test_levels_follow_audio_on_edit_save_and_undo(self):
        self.assertTrue(np.all(np.asarray(self.player.levels) == 100))
        raised = np.full(len(self.player.data), 150, dtype=np.float32)
        self.player.edit(lambda data, cursor, marked: (np.asarray(data) * 1.5, cursor),
                         lambda levels, cursor, marked: raised)
        np.testing.assert_array_equal(self.player.levels, raised)
        self.player.undo()
        self.assertTrue(np.all(np.asarray(self.player.levels) == 100))
        self.player.edit(lambda data, cursor, marked: (np.asarray(data) * 1.5, cursor),
                         lambda levels, cursor, marked: raised)
        with mock.patch.object(audio_player, "save_audio", return_value=RATE):
            self.player.save(Path("musica_editado.wav"), "wav", "Estéreo", RATE)
        self.player.edit(lambda data, cursor, marked: (data, cursor),
                         lambda levels, cursor, marked: np.full_like(levels, 175))
        self.player.undo()
        np.testing.assert_array_equal(self.player.levels, raised)

    def test_close_releases_only_player_output(self):
        output = self.player_output()
        self.player.close()
        self.assertTrue(output.closed)
        self.assertFalse(self.outputs._outputs[self.sounds].closed)


class InterfaceSoundsOutputTests(unittest.TestCase):
    def setUp(self) -> None:
        self.backend = FakeBackend([HEADSET, OTHER_RATE], HEADSET)
        self.outputs = OutputCoordinator(self.backend, Clock())

    def test_sounds_are_loaded_at_device_rate_and_reloaded_when_it_changes(self):
        sounds = InterfaceSounds(outputs=self.outputs)
        self.assertTrue(sounds.has_output)
        self.assertEqual(sounds._rate, HEADSET.rate)
        duration = sounds.duration_ms("navigation")
        self.assertGreater(duration, 0)
        self.backend.disconnect(HEADSET, OTHER_RATE)
        self.outputs._outputs[sounds].on_failure()
        self.outputs.check()
        self.assertEqual(sounds._rate, OTHER_RATE.rate)
        self.assertEqual(self.outputs._outputs[sounds].rate, OTHER_RATE.rate)
        self.assertAlmostEqual(sounds.duration_ms("navigation"), duration, delta=2)

    def test_play_and_wait_does_not_block_without_output(self):
        self.backend.fail_open = True
        sounds = InterfaceSounds(outputs=self.outputs)
        self.assertFalse(sounds.has_output)
        with mock.patch("src.view.interface_sounds.time.sleep") as sleep:
            sounds.play_and_wait("close")
        sleep.assert_not_called()

    def test_close_unregisters(self):
        sounds = InterfaceSounds(outputs=self.outputs)
        sounds.close()
        self.assertNotIn(sounds, self.outputs._clients)


class ManagerOutputTests(ScreenFlowCase):
    def setUp(self) -> None:
        self.backend = FakeBackend([HEADSET, SPEAKERS], HEADSET)
        self.outputs = OutputCoordinator(self.backend, Clock())
        self.log = []
        self.frame = wx.Frame(None)
        self.manager = ScreenManager(self.frame, FakeAnnouncer(self.log), FakeSpeaker(self.log),
                                     FakeSounds(self.log), "Sound Mine", FakeSettings(), self.outputs)
        self.sounds = FakeClient()
        self.outputs.register(self.sounds)

    def test_initial_status_names_current_output(self):
        self.assertEqual(self.manager.output_status, output_message(HEADSET))

    def test_switch_updates_status_and_announces_without_interrupting(self):
        self.backend.disconnect(HEADSET, SPEAKERS)
        self.outputs._outputs[self.sounds].on_failure()
        self.manager._on_output_timer(None)
        self.assertEqual(self.manager.output_status, output_message(SPEAKERS))
        self.manager._announce_output(self.manager.output_status)
        self.assertIn(f"fala: {output_message(SPEAKERS)}", self.log)

    def test_close_stops_timer_and_releases_outputs(self):
        output = self.outputs._outputs[self.sounds]
        self.frame.Close()
        flush()
        self.assertTrue(output.closed)
        self.assertEqual(self.outputs._clients, [])


class FakeScreenPlayer:
    file_name = "musica.wav"
    duration = 10.0
    volume = 100

    def __init__(self) -> None:
        self.playing = False
        self.waiting = False
        self.error = None

    def position(self) -> float:
        return 0.0

    def play(self) -> None:
        if self.error is not None:
            raise self.error
        self.playing = True

    def pause(self) -> None:
        self.playing = False
        self.waiting = False


class PlayerScreenTests(ScreenFlowCase):
    def open_player(self, player: FakeScreenPlayer) -> PlayerScreen:
        screen = PlayerScreen(self.manager.parent, self.manager, player)
        self.manager.push(screen)
        flush()
        return screen

    def test_playback_error_shows_dialog_and_never_says_playing(self):
        player = FakeScreenPlayer()
        player.error = PlaybackError(audio_player.PLAYBACK_MESSAGE, audio_player.PLAYBACK_HINT)
        self.open_player(player)
        self.assertIn(f"erro [{PLAY}]: {audio_player.PLAYBACK_MESSAGE} {audio_player.PLAYBACK_HINT}", self.log)
        self.log.clear()
        self.press(wx.WXK_SPACE)
        self.assertIn(f"erro [{PLAY}]: {audio_player.PLAYBACK_MESSAGE} {audio_player.PLAYBACK_HINT}", self.log)
        self.assertNotIn("fala: Reproduzindo", self.log)
        self.assertFalse(player.playing)

    def test_space_while_waiting_announces_waiting(self):
        player = FakeScreenPlayer()
        self.open_player(player)
        self.press(wx.WXK_SPACE)
        self.assertIn("fala: Pausado", self.log)
        player.waiting = True
        self.press(wx.WXK_SPACE)
        self.assertIn(f"fala: Reproduzindo. {WAITING_TEXT}", self.log)

    def test_status_shows_waiting_state(self):
        player = FakeScreenPlayer()
        screen = self.open_player(player)
        player.waiting = True
        screen.output_changed()
        self.assertIn(WAITING_TEXT, screen._status.GetLabel())


if __name__ == "__main__":
    unittest.main()
