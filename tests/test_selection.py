import unittest

import numpy as np
import wx

from src.models import audio_edit
from src.models.selection import MarkEvent, Selection, SelectionError
from src.view.keys import Command, KeyCommand
from src.view.player_screen import PlayerScreen
from tests.test_effect_preview import RATE, SECONDS, make_player
from tests.test_exit_flow import ScreenFlowCase, flush

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


class SelectionStateTests(unittest.TestCase):
    def test_first_press_marks_the_start(self):
        selection, event = Selection().press(10)
        self.assertEqual(event, MarkEvent.STARTED)
        self.assertTrue(selection.incomplete)
        self.assertIsNone(selection.frames)

    def test_second_press_marks_the_end(self):
        selection, event = Selection(10).press(30)
        self.assertEqual(event, MarkEvent.COMPLETED)
        self.assertEqual(selection.frames, (10, 30))

    def test_end_before_start_keeps_the_same_range(self):
        selection, event = Selection(30).press(10)
        self.assertEqual(event, MarkEvent.COMPLETED)
        self.assertEqual(selection.frames, (10, 30))

    def test_end_at_the_start_is_refused(self):
        selection, event = Selection(10).press(10)
        self.assertEqual(event, MarkEvent.SAME_POSITION)
        self.assertEqual(selection, Selection(10))

    def test_press_after_complete_selection_starts_a_new_one(self):
        selection, event = Selection(10, 30).press(50)
        self.assertEqual(event, MarkEvent.RESTARTED)
        self.assertEqual(selection, Selection(50))

    def test_cancel_clears_complete_and_incomplete_selections(self):
        for current in (Selection(10), Selection(10, 30)):
            with self.subTest(seleção=current):
                selection, event = current.cancel()
                self.assertEqual(event, MarkEvent.CANCELED)
                self.assertTrue(selection.empty)

    def test_cancel_without_selection_says_nothing_to_cancel(self):
        selection, event = Selection().cancel()
        self.assertEqual(event, MarkEvent.NOTHING_TO_CANCEL)
        self.assertTrue(selection.empty)

    def test_clamped_keeps_selection_inside_audio(self):
        self.assertEqual(Selection(10, 300).clamped(100), Selection(10, 100))
        self.assertEqual(Selection(200, 300).clamped(100), Selection(100))
        self.assertEqual(Selection(200).clamped(100), Selection(100))

    def test_invalid_selections_are_refused(self):
        for start, end in ((-1, None), (None, 5), (5, 5), (1.5, None)):
            with self.subTest(início=start, fim=end), self.assertRaises(SelectionError):
                Selection(start, end)


class PlayerSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.player = make_player(self)

    def test_marks_start_and_end_at_the_cursor(self):
        self.player.seek(2)
        self.assertEqual(self.player.mark()[1], MarkEvent.STARTED)
        self.player.seek(5)
        selection, event = self.player.mark()
        self.assertEqual(event, MarkEvent.COMPLETED)
        self.assertEqual(selection.frames, (2 * RATE, 5 * RATE))
        self.assertEqual(self.player.selection, selection)

    def test_mark_uses_the_position_captured_at_the_key_press(self):
        self.player.seek(2)
        frame = self.player.cursor_frame
        self.player.seek(3)
        selection, _ = self.player.mark(frame)
        self.assertEqual(selection.start, 2 * RATE)

    def test_cancel_selection(self):
        self.player.mark()
        self.assertEqual(self.player.cancel_selection(), MarkEvent.CANCELED)
        self.assertEqual(self.player.cancel_selection(), MarkEvent.NOTHING_TO_CANCEL)

    def test_editing_clears_the_selection(self):
        self.player.seek(1)
        self.player.mark()
        self.player.seek(3)
        self.player.mark()
        self.player.edit(lambda data, cursor, selection: audio_edit.remove_selection(data, selection),
                         lambda levels, cursor, selection: audio_edit.remove_selection(levels, selection)[0])
        self.assertEqual(len(self.player.data), (SECONDS - 2) * RATE)
        self.assertTrue(self.player.selection.empty)

    def test_undo_clears_the_selection(self):
        self.player.edit(lambda data, cursor, selection: audio_edit.remove_after(data, 5 * RATE),
                         lambda levels, cursor, selection: audio_edit.remove_after(levels, 5 * RATE)[0])
        self.player.seek(1)
        self.player.mark()
        self.player.undo()
        self.assertTrue(self.player.selection.empty)


class PlayerScreenMarkTests(ScreenFlowCase):
    def setUp(self) -> None:
        super().setUp()
        self.player = make_player(self)
        self.player.wait_loaded()
        self.screen = PlayerScreen(self.manager.parent, self.manager, self.player)
        self.manager.push(self.screen)
        flush()
        self.press(wx.WXK_SPACE)
        self.log.clear()

    def spoken(self) -> list[str]:
        return [line for line in self.log if line.startswith("fala:")]

    def mark_at(self, seconds: float) -> None:
        self.player.seek(seconds)
        self.letter("M")
        self.screen._finish_mark()

    def test_single_presses_mark_start_and_end(self):
        self.mark_at(2)
        self.mark_at(5)
        self.assertEqual(self.spoken(), ["fala: Início da seleção em 2 segundos.",
                                         "fala: Fim da seleção em 5 segundos. Trecho de 3 segundos selecionado."])
        self.assertEqual(self.player.selection.frames, (2 * RATE, 5 * RATE))

    def test_double_press_cancels_the_selection(self):
        self.mark_at(2)
        self.mark_at(5)
        self.log.clear()
        self.letter("M")
        self.letter("M")
        self.screen._finish_mark()
        self.assertEqual(self.spoken(), ["fala: Seleção desfeita."])
        self.assertTrue(self.player.selection.empty)

    def test_double_press_without_selection_says_so(self):
        self.letter("M")
        self.letter("M")
        self.assertEqual(self.spoken(), ["fala: Não há seleção para desfazer."])
        self.assertTrue(self.player.selection.empty)

    def test_held_key_is_not_a_double_press(self):
        self.player.seek(2)
        self.letter("M")
        self.screen.handle_command(KeyCommand(Command.LETTER, "M", repeat=True))
        self.screen._finish_mark()
        self.assertEqual(self.spoken(), ["fala: Início da seleção em 2 segundos."])

    def test_end_at_the_start_is_refused(self):
        self.mark_at(2)
        self.log.clear()
        self.mark_at(2)
        self.assertEqual(self.spoken(), ["fala: O fim da seleção precisa ser diferente do início."])
        self.assertTrue(self.player.selection.incomplete)

    def test_new_press_after_complete_selection_starts_again(self):
        self.mark_at(2)
        self.mark_at(5)
        self.log.clear()
        self.mark_at(7)
        self.assertEqual(self.spoken(), ["fala: Nova seleção iniciada em 7 segundos."])

    def test_short_selection_is_described(self):
        self.mark_at(2)
        self.log.clear()
        self.mark_at(2.5)
        self.assertEqual(self.spoken(), ["fala: Fim da seleção em 2 segundos. "
                                         "Trecho de menos de 1 segundo selecionado."])

    def test_leaving_the_player_keeps_a_pending_mark(self):
        self.player.seek(2)
        self.letter("M")
        self.press(wx.WXK_ESCAPE)
        self.assertEqual(self.player.selection.start, 2 * RATE)
        self.assertIn("fala: Início da seleção em 2 segundos.", self.log)


if __name__ == "__main__":
    unittest.main()
