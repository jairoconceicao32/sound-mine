import gc
import time
import unittest
import weakref
from unittest import mock

import wx

from src.controllers import effects_menu
from src.models.effects import engine, progress
from src.models.effects.errors import INTERNAL_ERROR, EffectError
from src.models.settings import Settings
from src.view.editor_screen import EditorScreen
from src.view.preview_screen import PreviewScreen
from src.view.save_screen import SaveScreen
from src.view.settings_screen import SettingsScreen
from tests.test_effect_preview import make_player
from tests.test_exit_flow import ScreenFlowCase, flush
from tests.test_save_screen import wait_until

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


def endless_apply(effect, data, rate, start, end, values):
    while True:
        progress.report(0.5)
        time.sleep(0.01)


class BackgroundEffectTests(ScreenFlowCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager.settings = Settings()
        self.player = make_player(self)
        menu = effects_menu.build_effects_menu(self.manager, self.player, background=True)
        self.menu_screen = EditorScreen(self.manager.parent, self.manager, menu, self.player)
        self.manager.push(self.menu_screen)
        flush()
        self.log.clear()

    def tearDown(self) -> None:
        if isinstance(self.manager.current, SaveScreen):
            self.manager.current._task.cancel()
            wait_until(lambda: not isinstance(self.manager.current, SaveScreen))
        self.player.stop_preview()
        super().tearDown()

    def test_effect_is_processed_in_background_then_preview_opens(self):
        self.letter("E")
        self.assertIn(f"fala: {effects_menu.processing_text('Eco')}", self.log)
        self.assertTrue(wait_until(lambda: isinstance(self.manager.current, PreviewScreen)))

    def test_escape_cancels_processing_and_keeps_audio(self):
        data = self.player.data
        with mock.patch.object(engine, "apply", side_effect=endless_apply):
            self.letter("E")
            self.assertIsInstance(self.manager.current, SaveScreen)
            self.press(wx.WXK_ESCAPE)
            self.assertIn(f"fala: {effects_menu.EFFECT_CANCELING_TEXT}", self.log)
            self.assertTrue(wait_until(lambda: self.manager.current is self.menu_screen))
        self.assertIn(f"fala: {effects_menu.EFFECT_CANCELED_MESSAGE}", self.log)
        self.assertIs(self.player.data, data)
        self.assertFalse(self.player.previewing)

    def test_effect_error_is_announced_and_returns_to_menu(self):
        with mock.patch.object(engine, "apply", side_effect=EffectError("Falhou o efeito.")):
            self.letter("E")
            self.assertTrue(wait_until(lambda: self.manager.current is self.menu_screen))
        self.assertIn("erro [aplicar efeito]: Falhou o efeito.", self.log)

    def test_unexpected_error_becomes_internal_error(self):
        with mock.patch.object(engine, "apply", side_effect=RuntimeError("quebrou")):
            with self.assertLogs("src.controllers.effects_menu", level="ERROR"):
                self.letter("E")
                self.assertTrue(wait_until(lambda: self.manager.current is self.menu_screen))
        self.assertIn(f"erro [aplicar efeito]: {INTERNAL_ERROR[0]} {INTERNAL_ERROR[1]}", self.log)

    def test_program_cannot_close_while_processing(self):
        with mock.patch.object(engine, "apply", side_effect=endless_apply):
            self.letter("E")
            self.log.clear()
            self.assertFalse(self.alt_f4())
            self.assertIn(f"fala: {effects_menu.EFFECT_CLOSE_REFUSED_TEXT}", self.log)
            self.press(wx.WXK_ESCAPE)
            self.assertTrue(wait_until(lambda: self.manager.current is self.menu_screen))

    def test_processing_screen_is_released_without_collector(self):
        gc.collect()
        gc.disable()
        try:
            self.letter("E")
            screen_ref = weakref.ref(self.manager.current)
            self.assertTrue(wait_until(lambda: isinstance(self.manager.current, PreviewScreen)))
            self.assertIsNone(screen_ref())
        finally:
            gc.enable()

    def test_effect_with_form_leaves_form_then_opens_preview(self):
        self.letter("I")
        self.assertIsInstance(self.manager.current, SettingsScreen)
        self.manager.current._form.buttons[0].action()
        self.assertTrue(wait_until(lambda: isinstance(self.manager.current, PreviewScreen)))
        self.assertFalse(any(isinstance(screen, SettingsScreen) for screen in self.manager._stack))

    def test_effect_error_with_form_keeps_form_open(self):
        with mock.patch.object(engine, "apply", side_effect=EffectError("Falhou o efeito.")):
            self.letter("I")
            form_screen = self.manager.current
            form_screen._form.buttons[0].action()
            self.assertTrue(wait_until(lambda: self.manager.current is form_screen))
        self.assertIn("erro [aplicar efeito]: Falhou o efeito.", self.log)

    def test_progress_text_matches_save_style(self):
        self.assertEqual(effects_menu.processing_progress_text(0.3), "Processando: 30 por cento.")


if __name__ == "__main__":
    unittest.main()
