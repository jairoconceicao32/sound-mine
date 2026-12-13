import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import wx

from src.controllers import editor_menu, main_menu
from src.controllers.menu_model import Menu, MenuItem
from src.models import audio_edit
from src.models.audio_edit import EditError
from src.models.audio_player import AudioLoadError
from src.models.audio_save import SAVE_FAILED_HINT, SAVE_FAILED_MESSAGE, AudioSaveError
from src.models.errors import (
    ADD_AUDIO,
    ADD_BACKGROUND,
    OPEN_FILE,
    REMOVE,
    RUN_OPTION,
    SAVE,
    UNDO,
    SoundMineError,
    error_title,
)
from src.view.menu_screen import MenuScreen
from tests.test_exit_flow import FakePlayer, ScreenFlowCase, flush
from tests.test_save_screen import wait_until


def edit_error(action) -> EditError:
    try:
        action()
    except EditError as error:
        return error
    raise AssertionError("a edição deveria falhar")

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


class SoundMineErrorTests(unittest.TestCase):
    def test_program_errors_share_the_base_exception(self):
        for error_class in (AudioLoadError, AudioSaveError, EditError):
            with self.subTest(error_class=error_class.__name__):
                self.assertTrue(issubclass(error_class, SoundMineError))

    def test_edit_error_is_still_a_value_error(self):
        self.assertTrue(issubclass(EditError, ValueError))

    def test_text_shown_to_the_user_does_not_change(self):
        for error_class in (AudioLoadError, AudioSaveError, EditError):
            with self.subTest(error_class=error_class.__name__):
                error = error_class("O arquivo não foi encontrado.")
                self.assertEqual(str(error), "O arquivo não foi encontrado.")
                self.assertEqual(error.reason, "O arquivo não foi encontrado.")
                self.assertIsNone(error.hint)

    def test_keeps_optional_hint(self):
        error = AudioSaveError("Não há espaço no disco.", "Escolha outra pasta.")
        self.assertEqual(str(error), "Não há espaço no disco.")
        self.assertEqual(error.hint, "Escolha outra pasta.")


class ErrorTitleTests(unittest.TestCase):
    def test_title_names_the_operation(self):
        self.assertEqual(error_title(SAVE), "Erro ao salvar")
        self.assertEqual(error_title(OPEN_FILE), "Erro ao abrir arquivo")

    def test_title_without_operation(self):
        for operation in (None, "", "  "):
            with self.subTest(operation=operation):
                self.assertEqual(error_title(operation), "Erro")

    def test_title_does_not_include_version(self):
        self.assertNotIn("Sound Mine", error_title(SAVE))


class FinishedLoading:
    done = True
    fraction = 1.0

    def __init__(self, error: AudioLoadError | None) -> None:
        self._error = error

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        pass

    def result(self):
        if self._error is not None:
            raise self._error
        return np.zeros((4, 2), dtype=np.float32), 48000


class EditorPlayer(FakePlayer):
    def __init__(self, changes: bool = True) -> None:
        super().__init__(changes)
        self.edit_error: EditError | None = None
        self.load_error: AudioLoadError | None = None
        self.save_error: AudioSaveError | None = None

    def edit(self, operation, levels_operation=None) -> None:
        if self.edit_error is not None:
            raise self.edit_error

    def compatible_loading(self, path: Path):
        return FinishedLoading(self.load_error)

    def save(self, path, file_format, channel, sample_rate, progress=None) -> int:
        raise self.save_error


class SaveSettings:
    disable_tips = False
    format = "wav"
    sample_rate = "44100"
    channel = "Estéreo"
    memory_mb = 0
    large_file_editing = False


class OperationTitleTests(ScreenFlowCase):
    def open_editor(self, changes: bool = True) -> EditorPlayer:
        player = EditorPlayer(changes)
        editor_menu.open_editor(self.manager, player)
        self.log.clear()
        return player

    def errors(self) -> list[str]:
        return [entry for entry in self.log if entry.startswith("erro")]

    def test_remove_reports_remove_operation(self):
        player = self.open_editor()
        player.edit_error = edit_error(lambda: audio_edit.remove_before(np.zeros((4, 2)), 0))
        self.letter("R")
        self.letter("A")
        self.assertEqual(self.errors(), [
            f"erro [{REMOVE}]: Não há trecho antes do cursor, porque ele está no início do áudio. "
            "No player, posicione o cursor depois do trecho que deseja remover.",
        ])

    def test_undo_without_changes_reports_undo_operation(self):
        self.open_editor(changes=False)
        self.letter("D")
        self.assertEqual(self.errors(), [
            f"erro [{UNDO}]: Não há alterações para desfazer.",
        ])

    def test_failed_load_names_the_mix_operation(self):
        for key, operation in (("A", ADD_AUDIO), ("F", ADD_BACKGROUND)):
            with self.subTest(operation=operation):
                player = self.open_editor()
                player.load_error = AudioLoadError("O arquivo não foi encontrado.", "Ele pode ter sido movido.")
                with mock.patch.object(editor_menu, "choose_audio_file", return_value=Path("outro.wav")):
                    self.letter("M")
                    self.letter(key)
                    self.letter("I")
                    wait_until(self.errors)
                self.assertEqual(self.errors(), [
                    f"erro [{operation}]: O arquivo não foi encontrado. Ele pode ter sido movido.",
                ])
                self.manager.pop_through(self.manager._stack[1])
                flush()

    def test_failed_edit_names_the_add_audio_operation(self):
        player = self.open_editor()
        player.edit_error = edit_error(lambda: audio_edit.insert(np.zeros((4, 2)), np.zeros((0, 2)), 0))
        with mock.patch.object(editor_menu, "choose_audio_file", return_value=Path("outro.wav")):
            self.letter("M")
            self.letter("A")
            self.letter("I")
            wait_until(self.errors)
        self.assertEqual(self.errors(), [
            f"erro [{ADD_AUDIO}]: O arquivo escolhido não tem áudio. Escolha outro arquivo.",
        ])

    def test_failed_save_reports_save_operation(self):
        player = EditorPlayer()
        player.save_error = AudioSaveError(SAVE_FAILED_MESSAGE, SAVE_FAILED_HINT)
        self.manager.settings = SaveSettings()
        with mock.patch.object(editor_menu, "choose_save_file", return_value=Path("saida.wav")):
            results = []
            editor_menu.save_audio_file(self.manager, player, results.append)
            deadline = time.monotonic() + 5
            while not results and time.monotonic() < deadline:
                flush()
        self.assertEqual(results, [False])
        self.assertEqual(self.errors(), [f"erro [{SAVE}]: {SAVE_FAILED_MESSAGE} {SAVE_FAILED_HINT}"])

    def test_failed_open_reports_open_operation(self):
        self.manager.settings = SaveSettings()
        menu = main_menu.build_main_menu(self.manager)
        open_file = menu.items[0].action
        with mock.patch.object(main_menu, "choose_audio_file", return_value=Path("musica.wav")), \
                mock.patch.object(main_menu, "AudioPlayer", side_effect=AudioLoadError("O arquivo não foi encontrado.")):
            open_file()
        self.assertEqual(self.errors(), [f"erro [{OPEN_FILE}]: O arquivo não foi encontrado."])

    def test_unexpected_option_error_reports_run_option(self):
        def broken() -> None:
            raise RuntimeError("falha")

        screen = MenuScreen(self.manager.parent, self.manager, Menu("Teste", [MenuItem("A", "Quebrada", broken)]))
        self.manager.push(screen)
        self.log.clear()
        with self.assertLogs("src.view.menu_screen", level="ERROR"):
            self.press(wx.WXK_RETURN)
        self.assertEqual(self.errors(), [
            f"erro [{RUN_OPTION}]: Ocorreu um erro inesperado na opção Quebrada. Tente novamente.",
        ])


if __name__ == "__main__":
    unittest.main()
