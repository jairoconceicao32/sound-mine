import unittest

import numpy as np
import wx

from src.controllers import effects_menu
from src.controllers.effect_form import CONFIRM_LABEL
from src.models.effects import equalizer, fade, volume
from src.models.effects.catalog import EFFECTS
from src.models.selection import INCOMPLETE, NOTHING_SELECTED
from src.view.confirm_screen import ConfirmScreen
from src.view.editor_screen import EditorScreen
from src.view.keys import Command, KeyCommand, translate
from src.view.preview_screen import PreviewScreen
from src.view.settings_screen import SettingsScreen
from tests.test_effect_preview import RATE, SECONDS, make_player
from tests.test_exit_flow import ScreenFlowCase, flush

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


class EffectsMenuTests(ScreenFlowCase):
    def setUp(self) -> None:
        super().setUp()
        self.player = make_player(self)
        self.original = self.player.data
        self.menu = effects_menu.build_effects_menu(self.manager, self.player)
        self.screen = EditorScreen(self.manager.parent, self.manager, self.menu, self.player)
        self.manager.push(self.screen)
        flush()
        self.log.clear()

    def apply_preview(self) -> None:
        self.assertIsInstance(self.manager.current, PreviewScreen)
        self.press(wx.WXK_ESCAPE)
        self.assertIsInstance(self.manager.current, ConfirmScreen)
        self.press(wx.WXK_RETURN)
        flush()

    def confirm_form(self, **values) -> SettingsScreen:
        screen = self.manager.current
        self.assertIsInstance(screen, SettingsScreen)
        screen._form._values.update(values)
        next(button for button in screen._form.buttons if button.label == CONFIRM_LABEL).action()
        flush()
        return screen

    def test_items_follow_the_official_order_and_letters(self):
        official = [("A", "Aumentar o volume"), ("D", "Diminuir o volume"), ("I", "Fade in"), ("O", "Fade out"),
                    ("E", "Eco"), ("S", "Super eco"), ("R", "Reverberação"), ("X", "Super reverberação"),
                    ("T", "Inverter o áudio"), ("G", "Graves"), ("H", "Agudos")]
        self.assertEqual(
            [(item.key, item.label, item.shift) for item in self.menu.items],
            [(key, label, shift) for key, label in official for shift in (False, True)],
        )

    def test_each_effect_has_an_item_for_the_selection(self):
        texts = [self.menu.item_text(item) for item in self.menu.items]
        self.assertIn("A - Aumentar o volume", texts)
        self.assertIn("Shift + A - Aumentar o volume no trecho selecionado", texts)
        self.assertEqual(texts.index("Shift + G - Graves no trecho selecionado"),
                         texts.index("G - Graves") + 1)

    def test_selection_item_from_the_list_needs_a_selection(self):
        self.press(wx.WXK_DOWN)
        self.press(wx.WXK_DOWN)
        self.assertTrue(self.screen._navigator.current().shift)
        self.log.clear()
        self.press(wx.WXK_RETURN)
        self.assertIn(f"erro [aplicar efeito]: {NOTHING_SELECTED[0]} {NOTHING_SELECTED[1]}", self.log)
        self.assertIs(self.player.data, self.original)

    def test_unavailable_effects_are_announced(self):
        implemented = {effect.key for effect in EFFECTS}
        pending = [(key, label) for key, label in effects_menu.UNAVAILABLE_ITEMS if key not in implemented]
        self.assertEqual(pending, [])
        for key, label in pending:
            with self.subTest(label=label):
                self.letter(key)
                self.assertIn(f"fala: {effects_menu.unavailable_message(label)}", self.log)
                self.assertIs(self.manager.current, self.screen)
        self.assertIs(self.player.data, self.original)

    def test_volume_increase_is_previewed_and_applied(self):
        self.letter("A")
        self.assertIn("fala: Prévia do efeito Aumentar o volume", self.log)
        self.apply_preview()
        np.testing.assert_allclose(self.player.data, np.asarray(self.original) * 1.25, rtol=1e-6)
        self.assertTrue(np.all(np.asarray(self.player.levels) == 125))
        self.assertIs(self.manager.current, self.screen)

    def test_volume_limit_is_reported(self):
        self.player.edit(lambda data, cursor, marked: (data, cursor),
                         lambda levels, cursor, marked: np.full_like(levels, 25))
        self.letter("D")
        self.assertIn(f"erro [aplicar efeito]: {volume.MIN_MESSAGE}", self.log)
        self.assertIs(self.manager.current, self.screen)

    def test_volume_uses_selection(self):
        self.player.seek(2)
        self.player.mark()
        self.player.seek(6)
        self.player.mark()
        self.letter("A")
        self.apply_preview()
        levels = self.player.levels
        self.assertTrue(np.all(levels[:2 * RATE] == 100))
        self.assertTrue(np.all(levels[3 * RATE:5 * RATE] == 125))
        self.assertTrue(np.all(levels[6 * RATE:] == 100))

    def test_fade_asks_duration_then_previews_and_applies(self):
        self.letter("I")
        form = self.manager.current
        self.assertIsInstance(form, SettingsScreen)
        self.assertEqual(form._form.values, {fade.DURATION: fade.DURATION_DEFAULT})
        self.confirm_form(duracao=2)
        self.assertIsInstance(self.manager.current, PreviewScreen)
        self.apply_preview()
        self.assertEqual(float(self.player.data[0, 0]), 0.0)
        np.testing.assert_array_equal(self.player.data[2 * RATE:], self.original[2 * RATE:])
        self.assertIs(self.manager.current, self.screen)

    def test_fade_duration_longer_than_audio_keeps_form_open(self):
        self.letter("O")
        form = self.confirm_form(duracao=SECONDS + 1)
        self.assertIn(f"erro [aplicar efeito]: {fade.TOO_LONG[0]} {fade.TOO_LONG[1]}", self.log)
        self.assertIs(self.manager.current, form)
        self.assertFalse(self.player.previewing)
        self.confirm_form(duracao=3)
        self.assertIsInstance(self.manager.current, PreviewScreen)

    def test_incomplete_selection_is_refused_with_guidance(self):
        self.player.seek(2)
        self.player.mark()
        self.letter("A")
        self.assertIn(f"erro [aplicar efeito]: {INCOMPLETE[0]} {INCOMPLETE[1]}", self.log)
        self.assertIs(self.manager.current, self.screen)
        self.assertIs(self.player.data, self.original)

    def shift_letter(self, char: str) -> None:
        self.screen.handle_command(KeyCommand(Command.LETTER, char, shift=True))
        flush()

    def test_shift_letter_without_selection_is_refused(self):
        self.shift_letter("A")
        self.assertIn(f"erro [aplicar efeito]: {NOTHING_SELECTED[0]} {NOTHING_SELECTED[1]}", self.log)
        self.assertIs(self.manager.current, self.screen)
        self.assertIs(self.player.data, self.original)

    def test_shift_letter_with_incomplete_selection_is_refused(self):
        self.player.seek(2)
        self.player.mark()
        self.shift_letter("G")
        self.assertIn(f"erro [aplicar efeito]: {INCOMPLETE[0]} {INCOMPLETE[1]}", self.log)
        self.assertIs(self.manager.current, self.screen)

    def test_shift_letter_applies_only_to_the_selection(self):
        self.player.seek(2)
        self.player.mark()
        self.player.seek(6)
        self.player.mark()
        self.shift_letter("A")
        self.assertIsInstance(self.manager.current, PreviewScreen)
        self.assertAlmostEqual(self.player.duration, 4, places=3)
        self.apply_preview()
        levels = self.player.levels
        self.assertTrue(np.all(levels[:2 * RATE] == 100))
        self.assertTrue(np.all(levels[3 * RATE:5 * RATE] == 125))
        self.assertTrue(np.all(levels[6 * RATE:] == 100))

    def test_letter_without_shift_still_uses_whole_audio_without_selection(self):
        self.letter("A")
        self.assertIsInstance(self.manager.current, PreviewScreen)
        self.assertAlmostEqual(self.player.duration, SECONDS, places=3)

    def test_help_mentions_shift_letter(self):
        self.assertIn("Shift + letra: executa a opção somente no trecho selecionado.", self.screen.help_lines())

    def gain_form(self, letter: str) -> SettingsScreen:
        self.letter(letter)
        form = self.manager.current
        self.assertIsInstance(form, SettingsScreen)
        return form

    def test_gain_starts_at_zero_and_is_spoken_by_the_program(self):
        form = self.gain_form("G")
        self.assertEqual(form._form.values, {equalizer.GAIN: 0})
        self.assertIsNone(form._native_control())
        self.assertIn("fala: Ajuste em decibéis: 0 dB", self.log)

    def test_gain_moves_one_db_at_a_time(self):
        form = self.gain_form("H")
        self.log.clear()
        self.press(wx.WXK_DOWN)
        self.press(wx.WXK_DOWN)
        self.press(wx.WXK_UP)
        self.press(wx.WXK_RIGHT)
        self.press(wx.WXK_RIGHT)
        self.press(wx.WXK_LEFT)
        spoken = [line for line in self.log if line.startswith("fala:")]
        self.assertEqual(spoken, ["fala: -1 dB", "fala: -2 dB", "fala: -1 dB", "fala: 0 dB", "fala: +1 dB",
                                  "fala: 0 dB"])
        self.assertEqual(form._form.values[equalizer.GAIN], 0)

    def test_gain_stops_at_minus_20_and_plus_20(self):
        form = self.gain_form("G")
        self.press(wx.WXK_END)
        self.log.clear()
        self.press(wx.WXK_UP)
        self.assertEqual(form._form.values[equalizer.GAIN], 20)
        self.assertIn("fala: +20 dB", self.log)
        self.press(wx.WXK_HOME)
        self.log.clear()
        self.press(wx.WXK_DOWN)
        self.assertEqual(form._form.values[equalizer.GAIN], -20)
        self.assertIn("fala: -20 dB", self.log)
        self.press(wx.WXK_PAGEUP)
        self.assertEqual(form._form.values[equalizer.GAIN], -15)

    def test_gain_zero_keeps_form_open(self):
        form = self.confirm_form_from("G")
        self.assertIn(f"erro [aplicar efeito]: {equalizer.NO_CHANGE[0]} {equalizer.NO_CHANGE[1]}", self.log)
        self.assertIs(self.manager.current, form)
        self.assertIs(self.player.data, self.original)

    def confirm_form_from(self, letter: str) -> SettingsScreen:
        self.gain_form(letter)
        return self.confirm_form()

    def test_cancelling_form_returns_to_menu(self):
        self.letter("I")
        form = self.manager.current
        next(button for button in form._form.buttons if button.label != CONFIRM_LABEL).action()
        flush()
        self.assertIs(self.manager.current, self.screen)
        self.assertIs(self.player.data, self.original)


class ShiftLetterKeyTests(unittest.TestCase):
    def key(self, shift: bool) -> KeyCommand:
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("A"))
        event.SetUnicodeKey(ord("A"))
        event.SetShiftDown(shift)
        return translate(event)

    def test_letter_says_whether_shift_was_pressed(self):
        self.assertEqual(self.key(True), KeyCommand(Command.LETTER, "A", shift=True))
        self.assertEqual(self.key(False), KeyCommand(Command.LETTER, "A"))


if __name__ == "__main__":
    unittest.main()
