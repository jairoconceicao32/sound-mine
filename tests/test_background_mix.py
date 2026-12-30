import threading
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import wx

from src.controllers import editor_menu
from src.models import audio_edit, audio_player
from src.models.audio_edit import EditError
from src.models.audio_save import SaveCanceled
from src.models.effects import progress
from src.models.settings import Settings
from src.view.editor_screen import EditorScreen
from src.view.save_screen import SaveScreen
from src.view.settings_screen import SettingsScreen
from tests.test_effect_preview import RATE, make_player
from tests.test_exit_flow import ScreenFlowCase, flush
from tests.test_save_screen import wait_until

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


def background() -> np.ndarray:
    return np.full((RATE, 2), 0.1, dtype=np.float32)


def mix(data, cursor, selection):
    return audio_edit.overlay(data, background(), 0, 80, 50)


class PreparedEditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.player = make_player(self)
        self.player.wait_loaded()

    def test_prepared_edit_matches_direct_edit(self):
        other = make_player(self)
        other.edit(mix)
        self.player.apply_edit(self.player.prepare_edit(mix))
        np.testing.assert_array_equal(np.asarray(self.player.data), np.asarray(other.data))
        self.assertEqual(self.player.cursor_frame, other.cursor_frame)

    def test_preparing_does_not_change_the_audio(self):
        data = self.player.data
        self.player.prepare_edit(mix)
        self.assertIs(self.player.data, data)
        self.assertFalse(self.player.has_changes)

    def test_player_answers_while_the_edit_is_calculated(self):
        answered = []

        def slow(data, cursor, selection):
            reader = threading.Thread(target=lambda: answered.append(self.player.cursor_frame), daemon=True)
            reader.start()
            reader.join(5)
            return mix(data, cursor, selection)

        self.player.prepare_edit(slow)
        self.assertEqual(answered, [0])

    def test_progress_grows_until_the_end(self):
        reports = []
        with mock.patch.object(audio_edit, "BLOCK_FRAMES", RATE // 4):
            self.player.prepare_edit(mix, reports.append)
        self.assertEqual(reports, sorted(reports))
        self.assertGreater(len(reports), 4)
        self.assertEqual(reports[-1], 1.0)

    def test_cancel_keeps_the_audio(self):
        data = self.player.data
        with self.assertRaises(SaveCanceled):
            self.player.prepare_edit(mix, mock.Mock(side_effect=SaveCanceled()))
        self.assertIs(self.player.data, data)

    def test_edit_prepared_for_another_audio_is_refused(self):
        prepared = self.player.prepare_edit(mix)
        self.player.edit(mix)
        data = self.player.data
        with self.assertRaises(EditError):
            self.player.apply_edit(prepared)
        self.assertIs(self.player.data, data)


class BackgroundMixFlowTests(ScreenFlowCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager.settings = Settings()
        self.player = make_player(self)
        choose = mock.patch.object(editor_menu, "choose_audio_file", return_value=Path("fundo.wav"))
        choose.start()
        self.addCleanup(choose.stop)
        load = mock.patch.object(editor_menu, "run_loading", return_value=audio_player.AudioTrack.wrap(background()))
        load.start()
        self.addCleanup(load.stop)
        self.menu_screen = EditorScreen(self.manager.parent, self.manager,
                                        editor_menu.build_editor_menu(self.manager, self.player), self.player)
        self.manager.push(self.menu_screen)
        flush()
        self.letter("M")
        self.letter("F")
        self.submenu = self.manager.current
        self.letter("I")
        self.assertTrue(wait_until(lambda: isinstance(self.manager.current, SettingsScreen)))
        self.form = self.manager.current
        self.log.clear()

    def tearDown(self) -> None:
        if isinstance(self.manager.current, SaveScreen):
            self.manager.current._task.cancel()
            wait_until(lambda: not isinstance(self.manager.current, SaveScreen))
        super().tearDown()

    def confirm(self) -> None:
        self.form._form.buttons[0].action()

    def endless(self):
        def overlay(*args):
            while True:
                progress.report(0.3)
                threading.Event().wait(0.01)
        return mock.patch.object(audio_edit, "overlay", side_effect=overlay)

    def test_mix_is_applied_and_returns_to_the_submenu(self):
        self.confirm()
        self.assertIn(f"fala: {editor_menu.BACKGROUND_WORKING_TEXT}", self.log)
        self.assertTrue(wait_until(lambda: self.manager.current is self.submenu))
        self.assertIn("concluído: Fundo sonoro adicionado no início.", self.log)
        self.assertTrue(self.player.has_changes)

    def test_escape_cancels_and_returns_to_the_form(self):
        data = self.player.data
        with self.endless():
            self.confirm()
            self.assertIsInstance(self.manager.current, SaveScreen)
            self.press(wx.WXK_ESCAPE)
            self.assertTrue(wait_until(lambda: self.manager.current is self.form))
        self.assertIn(f"fala: {editor_menu.BACKGROUND_CANCELED_MESSAGE}", self.log)
        self.assertIs(self.player.data, data)

    def test_program_cannot_close_while_mixing(self):
        with self.endless():
            self.confirm()
            self.assertFalse(self.alt_f4())
            self.assertIn(f"fala: {editor_menu.BACKGROUND_CLOSE_REFUSED_TEXT}", self.log)
            self.press(wx.WXK_ESCAPE)
            self.assertTrue(wait_until(lambda: self.manager.current is self.form))

    def test_error_is_announced_and_returns_to_the_submenu(self):
        data = self.player.data
        with mock.patch.object(audio_edit, "overlay", side_effect=EditError("Não coube.")):
            self.confirm()
            self.assertTrue(wait_until(lambda: self.manager.current is self.submenu))
        self.assertIn("erro [adicionar fundo sonoro]: Não coube.", self.log)
        self.assertIs(self.player.data, data)

    def test_unexpected_error_becomes_internal_error(self):
        with mock.patch.object(audio_edit, "overlay", side_effect=RuntimeError("quebrou")), \
                self.assertLogs("src.controllers.editor_menu", level="ERROR"):
            self.confirm()
            self.assertTrue(wait_until(lambda: self.manager.current is self.submenu))
        self.assertTrue(any(audio_edit.INTERNAL_ERROR[0] in line for line in self.log))


if __name__ == "__main__":
    unittest.main()
