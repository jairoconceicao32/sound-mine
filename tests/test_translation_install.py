import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import wx

from src.controllers import translations
from src.controllers.confirmation import yes_no
from src.controllers.settings import build_settings_form
from src.models.audio_save import AudioSaveError
from src.models.errors import SoundMineError, error_title, unexpected_option_message, user_message
from src.models.settings import Settings
from src.translator.install import (
    HAS_ERRORS,
    INVALID_FILE,
    NOTHING_INSTALLED,
    PORTUGUESE_FILE,
    RESTORE_FAILED,
    UNKNOWN_LANGUAGE,
    WRITE_FAILED,
    TranslationInstallError,
    check_translation,
    install,
    installed_codes,
    restore,
)
from src.translator.language import ENGLISH, SPANISH, Translator
from src.view.settings_screen import SettingsScreen
from tests.test_exit_flow import ScreenFlowCase, setUpModule

VALID = "@codigo=en\n@nome=English\nSair=Exit\nletra Sair=x\nArquivo {nome}={nome} file\n"
ERRORS_EN = """@codigo=en
Erro=Error
abrir arquivo=open file
Erro ao {operação}=Error while trying to {operação}
O arquivo será salvo no formato {formato}, definido nas configurações.=The file will be saved as {formato}.
Use a extensão {extensão}.=Use the {extensão} extension.
Ocorreu um erro inesperado na opção {opção}. Tente novamente.=Unexpected error in {opção}. Try again.
Já existe uma tradução instalada em {idioma}. Deseja substituir?=There is already a {idioma} translation. Replace it?
"""


def raised(action) -> TranslationInstallError:
    try:
        action()
    except TranslationInstallError as error:
        return error
    raise AssertionError("TranslationInstallError não foi lançado.")


class FolderTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.user = self.root / "usuario" / "lang"
        logger = logging.getLogger("src.translator.install")
        handler = logging.NullHandler()
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)

    def write(self, name: str, text: str, encoding: str = "utf-8") -> Path:
        path = self.root / name
        path.write_text(text, encoding=encoding)
        return path


class CheckTranslationTests(FolderTestCase):
    def check_fails(self, text: str, reason: str, encoding: str = "utf-8") -> None:
        error = raised(lambda: check_translation(self.write("arquivo.lang", text, encoding)))
        self.assertEqual(error.reason, reason)

    def test_valid_file_returns_code_from_content(self):
        checked = check_translation(self.write("qualquer_nome.txt", VALID.replace("en", "es", 1)))
        self.assertEqual(checked.code, SPANISH)
        self.assertEqual(checked.name, "Español")

    def test_file_without_language_code_is_invalid(self):
        self.check_fails("Sair=Exit\n", INVALID_FILE)

    def test_file_that_is_not_utf8_is_invalid(self):
        self.check_fails("@codigo=es\nSair=Salír\n", INVALID_FILE, "cp1252")

    def test_too_big_file_is_invalid(self):
        self.check_fails("@codigo=en\n" + "# x\n" * 200_000, INVALID_FILE)

    def test_portuguese_file_is_refused(self):
        self.check_fails("@codigo=pt\n", PORTUGUESE_FILE)

    def test_unknown_language_is_refused(self):
        self.check_fails("@codigo=fr\nSair=Quitter\n", UNKNOWN_LANGUAGE)

    def test_any_bad_line_refuses_the_file(self):
        for text in ("@codigo=en\nlinha sem igual\n",
                     "@codigo=en\nArquivo {nome}=File\n",
                     "@codigo=en\nSair=Exit\nSair=Quit\n",
                     "@codigo=en\nSair=Ex\\it\n",
                     "@codigo=en\nletra Sair=ex\n",
                     "@codigo=en\nletra Sair=-\n"):
            with self.subTest(text=text):
                self.check_fails(text, HAS_ERRORS)

    def test_problems_are_logged_without_translation_text(self):
        with self.assertLogs("src.translator.install", "WARNING") as logs:
            raised(lambda: check_translation(self.write("a.lang", "@codigo=en\nArquivo {nome}=Segredo\n")))
        self.assertIn("linha 2", logs.output[0])
        self.assertNotIn("Segredo", "\n".join(logs.output))


class InstallAndRestoreTests(FolderTestCase):
    def test_install_writes_the_checked_text_with_program_name(self):
        checked = check_translation(self.write("minha correção.lang", VALID))
        install(self.user, checked)
        self.assertEqual((self.user / "en.lang").read_text(encoding="utf-8"), VALID)
        self.assertEqual(installed_codes(self.user), [ENGLISH])
        self.assertEqual([path.name for path in self.user.iterdir()], ["en.lang"])

    def test_install_without_user_folder_fails(self):
        checked = check_translation(self.write("a.lang", VALID))
        self.assertEqual(raised(lambda: install(None, checked)).reason, WRITE_FAILED)

    def test_install_write_failure_keeps_previous_file(self):
        self.user.mkdir(parents=True)
        (self.user / "en.lang").write_text("@codigo=en\n", encoding="utf-8")
        checked = check_translation(self.write("a.lang", VALID))
        with mock.patch("src.translator.catalog.os.replace", side_effect=OSError(28, "sem espaço")):
            self.assertEqual(raised(lambda: install(self.user, checked)).reason, WRITE_FAILED)
        self.assertEqual((self.user / "en.lang").read_text(encoding="utf-8"), "@codigo=en\n")
        self.assertEqual([path.name for path in self.user.iterdir()], ["en.lang"])

    def test_restore_removes_only_installed_translations(self):
        self.user.mkdir(parents=True)
        for name in ("en.lang", "es.lang", "outro.lang"):
            (self.user / name).write_text("@codigo=en\n", encoding="utf-8")
        restore(self.user)
        self.assertEqual([path.name for path in self.user.iterdir()], ["outro.lang"])

    def test_restore_without_installed_translations(self):
        self.assertEqual(raised(lambda: restore(self.user)).reason, NOTHING_INSTALLED)
        self.assertEqual(raised(lambda: restore(None)).reason, NOTHING_INSTALLED)

    def test_restore_failure(self):
        self.user.mkdir(parents=True)
        (self.user / "es.lang").write_text("@codigo=es\n", encoding="utf-8")
        with mock.patch.object(Path, "unlink", side_effect=PermissionError(13, "negado")):
            self.assertEqual(raised(lambda: restore(self.user)).reason, RESTORE_FAILED)

    def test_installed_translation_applies_without_restart(self):
        program = self.root / "programa"
        program.mkdir()
        (program / "en.lang").write_text("@codigo=en\nSair=Exit\n", encoding="utf-8")
        translator = Translator(program, lambda: self.user, lambda: ENGLISH)
        translator.set_language(ENGLISH)
        self.assertEqual(translator.translate("Sair"), "Exit")
        install(self.user, check_translation(self.write("a.lang", "@codigo=en\nSair=Quit\n")))
        self.assertTrue(translator.reload_if_changed())
        self.assertEqual(translator.translate("Sair"), "Quit")
        restore(self.user)
        self.assertTrue(translator.reload_if_changed())
        self.assertEqual(translator.translate("Sair"), "Exit")


class FakeAnnouncer:
    def __init__(self) -> None:
        self.errors: list[tuple[str, str | None]] = []
        self.done_messages: list[str] = []

    def error(self, message: str, operation: str | None = None, error=None) -> None:
        self.errors.append((message, operation))

    def done(self, message: str) -> None:
        self.done_messages.append(message)


class FakeSpeaker:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text: str, interrupt: bool = True) -> None:
        self.spoken.append(text)


class FakeWindow:
    def GetTopLevelParent(self):
        return self


class FakeManager:
    def __init__(self) -> None:
        self.parent = FakeWindow()
        self.announcer = FakeAnnouncer()
        self.speaker = FakeSpeaker()
        self.pushed: list = []
        self.popped = 0

    def push(self, screen) -> None:
        self.pushed.append(screen)

    def pop(self) -> None:
        self.popped += 1


class FakeConfirmScreen:
    def __init__(self, parent, manager, confirmation) -> None:
        self.confirmation = confirmation

    def answer(self, index: int) -> None:
        self.confirmation.action(index)()

    def cancel(self) -> None:
        self.confirmation.on_cancel()


class TranslationActionsTests(FolderTestCase):
    def setUp(self):
        super().setUp()
        self.manager = FakeManager()
        for target, value in (("src.controllers.translations.ConfirmScreen", FakeConfirmScreen),
                              ("src.controllers.translations.wx.CallAfter", lambda action: action()),
                              ("src.controllers.translations.reload_if_changed", lambda: False)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_install(self, path: Path | None) -> None:
        translations.install_translation(self.manager, lambda: self.user, lambda parent: path)

    def test_closing_the_dialog_does_nothing(self):
        self.run_install(None)
        self.assertEqual((self.manager.announcer.errors, self.manager.announcer.done_messages), ([], []))
        self.assertFalse(self.user.exists())

    def test_install_new_translation(self):
        self.run_install(self.write("a.lang", VALID))
        self.assertEqual(self.manager.announcer.done_messages, ["Tradução em English instalada."])
        self.assertTrue((self.user / "en.lang").is_file())
        self.assertEqual(self.manager.pushed, [])

    def test_invalid_translation_shows_error(self):
        self.run_install(self.write("a.lang", "texto qualquer"))
        self.assertEqual(self.manager.announcer.errors, [(INVALID_FILE, "instalar a tradução")])
        self.assertFalse(self.user.exists())

    def test_replacing_asks_first_with_no_selected(self):
        self.run_install(self.write("a.lang", VALID))
        self.run_install(self.write("b.lang", VALID.replace("Exit", "Quit")))
        screen = self.manager.pushed[0]
        self.assertEqual(screen.confirmation.display_question,
                         "Já existe uma tradução instalada em English. Deseja substituir?")
        self.assertEqual(screen.confirmation.initial_index, 1)
        screen.answer(1)
        self.assertIn("Exit", (self.user / "en.lang").read_text(encoding="utf-8"))
        self.assertEqual(self.manager.speaker.spoken, ["Operação cancelada."])
        self.assertEqual(self.manager.popped, 1)
        screen.answer(0)
        self.assertIn("Quit", (self.user / "en.lang").read_text(encoding="utf-8"))
        self.assertEqual(self.manager.announcer.done_messages[-1], "Tradução em English instalada.")

    def test_restore_without_installed_translations(self):
        translations.restore_translations(self.manager, lambda: self.user)
        self.assertEqual(self.manager.announcer.errors,
                         [(NOTHING_INSTALLED, "restaurar as traduções originais")])
        self.assertEqual(self.manager.pushed, [])

    def test_restore_asks_and_removes(self):
        self.run_install(self.write("a.lang", VALID))
        translations.restore_translations(self.manager, lambda: self.user)
        screen = self.manager.pushed[0]
        self.assertEqual(screen.confirmation.display_question,
                         "Deseja restaurar as traduções originais? As traduções instaladas serão apagadas.")
        self.assertEqual(screen.confirmation.initial_index, 1)
        screen.cancel()
        self.assertTrue((self.user / "en.lang").is_file())
        screen.answer(0)
        self.assertFalse((self.user / "en.lang").exists())
        self.assertEqual(self.manager.announcer.done_messages[-1], "Traduções originais restauradas.")


class ErrorTranslationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "en.lang").write_text(ERRORS_EN, encoding="utf-8")
        translator = Translator(Path(folder.name), lambda: None, lambda: ENGLISH)
        translator.set_language(ENGLISH)
        patcher = mock.patch("src.translator.language.translator", translator)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_error_title_translates_operation(self):
        self.assertEqual(error_title("abrir arquivo"), "Error while trying to open file")
        self.assertEqual(error_title(None), "Error")

    def test_error_with_values_is_translated_and_filled(self):
        error = AudioSaveError("O arquivo será salvo no formato {formato}, definido nas configurações.",
                               "Use a extensão {extensão}.", {"formato": "WAV", "extensão": ".wav"})
        self.assertEqual(user_message(error), "The file will be saved as WAV. Use the .wav extension.")
        self.assertEqual(str(error), "O arquivo será salvo no formato WAV, definido nas configurações.")

    def test_unexpected_option_message(self):
        self.assertEqual(unexpected_option_message("Exit"), "Unexpected error in Exit. Try again.")

    def test_error_without_translation_stays_portuguese(self):
        self.assertEqual(user_message(SoundMineError("Falhou {x}.", values={"x": 1})), "Falhou 1.")

    def test_confirmation_question_with_values(self):
        confirmation = yes_no("Instalar tradução", "Já existe uma tradução instalada em {idioma}. Deseja substituir?",
                              print, print, print, values={"idioma": "Español"})
        self.assertEqual(confirmation.display_question, "There is already a Español translation. Replace it?")




class SettingsScreenButtonTests(ScreenFlowCase):
    def test_translation_buttons_are_native_buttons_in_general_tab(self):
        self.manager.settings = Settings()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        calls = []
        with mock.patch("src.controllers.settings.install_translation", calls.append):
            screen = SettingsScreen(self.manager.parent, self.manager,
                                    build_settings_form(self.manager, Path(folder.name) / "settings.dat"))
            self.manager.push(screen)
            self.press(wx.WXK_TAB)
            self.press(wx.WXK_TAB)
            self.assertIsInstance(screen.focus_target(), wx.Button)
            self.assertEqual(screen.focus_target().GetLabel(), "Instalar tradução")
            self.press(wx.WXK_RETURN)
        self.assertEqual(calls, [self.manager])
        self.press(wx.WXK_TAB)
        self.assertEqual(screen.focus_target().GetLabel(), "Restaurar traduções originais")


class TranslatorOptionsTests(unittest.TestCase):
    def test_program_needs_the_editor_in_its_folder(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            self.assertFalse(translations.translator_available(True, folder))
            (folder / "tradutor.exe").write_bytes(b"")
            self.assertTrue(translations.translator_available(True, folder))

    def test_source_code_always_has_the_options(self):
        with tempfile.TemporaryDirectory() as name:
            self.assertTrue(translations.translator_available(False, Path(name)))


if __name__ == "__main__":
    unittest.main()
