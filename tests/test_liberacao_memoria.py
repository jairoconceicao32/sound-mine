import gc
import unittest
import weakref

import wx

from pathlib import Path
from unittest import mock

import numpy as np

from src.controllers import editor_menu, effect_preview
from src.controllers.background_form import build_background_form
from src.controllers.effect_form import build_effect_form
from src.models.audio_player import AudioLoadError
from src.models.audio_save import AudioSaveError
from src.models.effects.fade import FADE_IN
from src.view.confirm_screen import ConfirmScreen
from src.view.preview_screen import PreviewScreen
from src.view.save_screen import SaveScreen
from src.view.settings_screen import SettingsScreen
from tests.test_effect_preview import make_player
from tests.test_exit_flow import FakePlayer, ScreenFlowCase, flush
from tests.test_save_screen import BlockingPlayer, SaveSettings, wait_until

def wraps(track, array) -> bool:
    return bool(track.blocks) and all(np.shares_memory(block, array) for block in track.blocks)


_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


class DeferredLoadPlayer(FakePlayer):
    def __init__(self, changes: bool) -> None:
        super().__init__(changes)
        self.listeners = []

    def when_loaded(self, listener) -> None:
        self.listeners.append(listener)

    def finish_loading(self, error: AudioLoadError | None) -> None:
        listeners, self.listeners = self.listeners, []
        for listener in listeners:
            listener(error)
        flush()


class LoadingPlayer(DeferredLoadPlayer):
    def __init__(self) -> None:
        super().__init__(changes=False)
        self.loading = True
        self.edits = 0

    def edit(self, operation, levels=None) -> None:
        self.edits += 1

    def finish_loading(self, error: AudioLoadError | None) -> None:
        self.loading = False
        super().finish_loading(error)


def holding(array: np.ndarray):
    calls = []

    def action(*values) -> None:
        calls.append((values, len(array)))
    return action, calls


class ReleaseCase(ScreenFlowCase):
    def setUp(self) -> None:
        super().setUp()
        gc.collect()
        gc.disable()

    def tearDown(self) -> None:
        gc.enable()
        super().tearDown()

    def open_tracked(self, player: FakePlayer) -> tuple[weakref.ref, weakref.ref]:
        editor_menu.open_editor(self.manager, player)
        flush()
        return weakref.ref(player), weakref.ref(self.manager.current)

    def choose(self, label: str) -> None:
        screen = self.manager.current
        self.assertIsInstance(screen, ConfirmScreen)
        for _ in range(len(screen._confirmation.options)):
            if screen.selected == label:
                break
            self.press(wx.WXK_DOWN)
        self.assertEqual(screen.selected, label)
        del screen
        self.press(wx.WXK_RETURN)

    def assert_released(self, player_ref: weakref.ref, screen_ref: weakref.ref) -> None:
        self.assertIs(self.manager.current, self.main_menu)
        self.assertIsNone(screen_ref())
        self.assertIsNone(player_ref())


class EditorReleaseTests(ReleaseCase):
    def test_esc_without_changes_releases_editor_and_player(self):
        player = FakePlayer(changes=False)
        player_ref, screen_ref = self.open_tracked(player)
        del player
        self.press(wx.WXK_ESCAPE)
        self.assert_released(player_ref, screen_ref)

    def test_leave_without_saving_releases_editor_and_player(self):
        player = FakePlayer(changes=True)
        player_ref, screen_ref = self.open_tracked(player)
        del player
        self.press(wx.WXK_ESCAPE)
        self.choose("Sair sem salvar")
        self.assert_released(player_ref, screen_ref)

    def test_load_error_with_editor_open_closes_and_releases(self):
        player = DeferredLoadPlayer(changes=False)
        player_ref, screen_ref = self.open_tracked(player)
        self.log.clear()
        player.finish_loading(AudioLoadError("O arquivo está corrompido."))
        self.assertTrue(player.closed)
        self.assertIn("erro [abrir arquivo]: O arquivo está corrompido.", self.log)
        del player
        self.assert_released(player_ref, screen_ref)

    def test_load_error_after_editor_closed_is_ignored(self):
        player = DeferredLoadPlayer(changes=False)
        player_ref, screen_ref = self.open_tracked(player)
        self.press(wx.WXK_ESCAPE)
        self.assertIsNone(screen_ref())
        self.log.clear()
        player.finish_loading(AudioLoadError("O arquivo está corrompido."))
        self.assertFalse(any(entry.startswith("erro") for entry in self.log))
        self.assertIs(self.manager.current, self.main_menu)
        del player
        self.assertIsNone(player_ref())

    def test_repeated_open_and_close_does_not_accumulate(self):
        refs = []
        for _ in range(5):
            player = FakePlayer(changes=False)
            refs.append(self.open_tracked(player))
            del player
            self.press(wx.WXK_ESCAPE)
        for player_ref, screen_ref in refs:
            self.assertIsNone(screen_ref())
            self.assertIsNone(player_ref())


class SaveReleaseTests(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        self.manager.settings = SaveSettings()
        self.choose_file = mock.patch.object(editor_menu, "choose_save_file", return_value=Path("saida.wav"))
        self.choose_file.start()
        self.addCleanup(self.choose_file.stop)
        self.results: list[bool] = []

    def open_blocking(self) -> tuple[BlockingPlayer, weakref.ref, weakref.ref]:
        player = BlockingPlayer()
        self.addCleanup(player.release.set)
        player_ref, editor_ref = self.open_tracked(player)
        return player, player_ref, editor_ref

    def start_save(self, player: BlockingPlayer) -> weakref.ref:
        editor_menu.save_audio_file(self.manager, player, self.results.append)
        self.assertTrue(player.halfway.wait(5))
        flush()
        self.assertIsInstance(self.manager.current, SaveScreen)
        return weakref.ref(self.manager.current)

    def finish_save(self, player: BlockingPlayer) -> None:
        player.release.set()
        self.assertTrue(wait_until(lambda: self.results))

    def leave_editor(self) -> None:
        self.press(wx.WXK_ESCAPE)
        if isinstance(self.manager.current, ConfirmScreen):
            self.choose("Sair sem salvar")

    def test_save_then_leave_releases_player_and_save_screen(self):
        player, player_ref, editor_ref = self.open_blocking()
        save_ref = self.start_save(player)
        self.finish_save(player)
        self.assertEqual(self.results, [True])
        self.assertIsNone(save_ref())
        del player
        self.leave_editor()
        self.assert_released(player_ref, editor_ref)

    def test_save_and_leave_from_exit_confirmation_releases_player(self):
        player, player_ref, editor_ref = self.open_blocking()
        player.release.set()
        del player
        self.press(wx.WXK_ESCAPE)
        self.choose("Salvar e sair")
        self.assertTrue(wait_until(lambda: self.manager.current is self.main_menu))
        self.assertIn("concluído: Arquivo salvo: saida.wav.", self.log)
        self.assert_released(player_ref, editor_ref)

    def test_canceled_save_releases_player_and_save_screen(self):
        player, player_ref, editor_ref = self.open_blocking()
        save_ref = self.start_save(player)
        self.press(wx.WXK_ESCAPE)
        self.finish_save(player)
        self.assertEqual(self.results, [False])
        self.assertIsNone(save_ref())
        del player
        self.leave_editor()
        self.assert_released(player_ref, editor_ref)

    def test_failed_save_releases_player_and_save_screen(self):
        player, player_ref, editor_ref = self.open_blocking()
        player.error = AudioSaveError("Não foi possível salvar o arquivo.")
        save_ref = self.start_save(player)
        self.finish_save(player)
        self.assertEqual(self.results, [False])
        self.assertIn("erro [salvar]: Não foi possível salvar o arquivo.", self.log)
        self.assertIsNone(save_ref())
        player.error = None
        del player
        self.leave_editor()
        self.assert_released(player_ref, editor_ref)


class PreviewReleaseTests(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        self.player = make_player(self)
        candidate = np.full_like(self.player.data, 0.5)
        self.candidate_ref = weakref.ref(candidate)
        effect_preview.open_preview(self.manager, self.player, "Teste", candidate, 0, len(candidate))
        del candidate
        flush()
        self.assertIsInstance(self.manager.current, PreviewScreen)

    def show_options(self) -> None:
        self.press(wx.WXK_ESCAPE)
        self.assertIsInstance(self.manager.current, ConfirmScreen)

    def test_discard_releases_candidate(self):
        self.show_options()
        self.choose(effect_preview.DISCARD_LABEL)
        self.assertIs(self.manager.current, self.main_menu)
        self.assertIsNone(self.candidate_ref())

    def test_applied_candidate_lives_as_audio_until_undo(self):
        self.show_options()
        self.choose(effect_preview.APPLY_LABEL)
        self.assertIs(self.manager.current, self.main_menu)
        self.assertTrue(wraps(self.player.data, self.candidate_ref()))
        self.player.undo()
        self.assertIsNone(self.candidate_ref())

    def test_listen_again_keeps_candidate_until_decision(self):
        self.show_options()
        self.choose(effect_preview.LISTEN_LABEL)
        self.assertIsInstance(self.manager.current, PreviewScreen)
        self.assertIsNotNone(self.candidate_ref())
        self.show_options()
        self.choose(effect_preview.DISCARD_LABEL)
        self.assertIsNone(self.candidate_ref())


class FormReleaseTests(ReleaseCase):
    def open_form(self, form) -> None:
        self.manager.push(SettingsScreen(self.manager.parent, self.manager, form))
        flush()

    def test_canceled_background_form_releases_second_file(self):
        other = np.zeros((48000, 2), dtype=np.float32)
        other_ref = weakref.ref(other)
        action, calls = holding(other)
        del other
        self.open_form(build_background_form("Fundo sonoro no início", action, self.manager.pop))
        del action
        self.manager.pop()
        flush()
        self.assertEqual(calls, [])
        self.assertIsNone(other_ref())

    def test_confirmed_background_form_reads_values_then_releases(self):
        other = np.zeros((48000, 2), dtype=np.float32)
        other_ref = weakref.ref(other)
        action, calls = holding(other)
        del other
        self.open_form(build_background_form("Fundo sonoro no início", action, self.manager.pop))
        del action
        self.manager.current._form.buttons[0].action()
        self.manager.pop()
        flush()
        self.assertEqual(calls, [((100, 30), 48000)])
        self.assertIsNone(other_ref())

    def test_canceled_effect_form_releases_base_audio(self):
        base = np.zeros((48000, 2), dtype=np.float32)
        base_ref = weakref.ref(base)
        action, calls = holding(base)
        del base
        self.open_form(build_effect_form(FADE_IN, FADE_IN.parameters, action, self.manager.pop))
        del action
        self.manager.current._form.buttons[0].action()
        self.manager.pop()
        flush()
        self.assertEqual(calls, [(({"duracao": 5},), 48000)])
        self.assertIsNone(base_ref())


class LoadingOptionTests(ScreenFlowCase):
    def open_loading(self) -> LoadingPlayer:
        player = LoadingPlayer()
        editor_menu.open_editor(self.manager, player)
        flush()
        self.log.clear()
        return player

    def test_submenus_open_while_loading(self):
        player = self.open_loading()
        for key, title in (("e", "Qual efeito"), ("R", "Remover"), ("M", "Misturar")):
            with self.subTest(key=key):
                self.letter(key)
                self.assertEqual(self.manager.current.title, title)
                self.press(wx.WXK_ESCAPE)
        self.assertTrue(player.loading)

    def test_option_chosen_while_loading_runs_when_loading_ends(self):
        player = self.open_loading()
        self.letter("R")
        self.letter("A")
        self.assertIn(f"fala: {editor_menu.LOADING_MESSAGE}", self.log)
        self.assertEqual(player.edits, 0)
        player.finish_loading(None)
        self.assertEqual(player.edits, 1)
        self.assertIn("concluído: Trecho anterior removido.", self.log)

    def test_last_option_chosen_while_loading_wins(self):
        player = self.open_loading()
        self.letter("R")
        self.letter("A")
        self.letter("D")
        player.finish_loading(None)
        self.assertEqual(player.edits, 1)
        self.assertIn("concluído: Trecho posterior removido.", self.log)
        self.assertNotIn("concluído: Trecho anterior removido.", self.log)

    def test_leaving_the_menu_cancels_the_waiting_option(self):
        player = self.open_loading()
        self.letter("R")
        self.letter("A")
        self.press(wx.WXK_ESCAPE)
        player.finish_loading(None)
        self.assertEqual(player.edits, 0)

    def test_load_error_drops_the_waiting_option(self):
        player = self.open_loading()
        self.letter("R")
        self.letter("A")
        player.finish_loading(AudioLoadError("O arquivo está corrompido."))
        self.assertEqual(player.edits, 0)
        self.assertIs(self.manager.current, self.main_menu)
        self.assertIn("erro [abrir arquivo]: O arquivo está corrompido.", self.log)

    def test_loaded_file_runs_option_at_once(self):
        player = self.open_loading()
        player.finish_loading(None)
        self.log.clear()
        self.letter("R")
        self.letter("A")
        self.assertEqual(player.edits, 1)
        self.assertNotIn(f"fala: {editor_menu.LOADING_MESSAGE}", self.log)


if __name__ == "__main__":
    unittest.main()
