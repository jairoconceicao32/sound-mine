import os
import tempfile
import unittest
from pathlib import Path

from src.translator import language
from src.translator.language import (
    ENGLISH,
    PORTUGUESE,
    SPANISH,
    SYSTEM,
    Translator,
    language_text,
    load_texts,
    resolve_language,
    windows_language,
)

LOGGER = "src.translator.language"


def failing_read() -> int:
    raise OSError("sem acesso")


class WindowsLanguageTests(unittest.TestCase):
    def test_primary_language_decides(self):
        cases = [(0x0416, PORTUGUESE), (0x0816, PORTUGUESE), (0x0409, ENGLISH), (0x0809, ENGLISH),
                 (0x0C0A, SPANISH), (0x080A, SPANISH), (0x040C, PORTUGUESE), (0x0411, PORTUGUESE)]
        for language_id, expected in cases:
            with self.subTest(language_id=hex(language_id)):
                self.assertEqual(windows_language(lambda: language_id), expected)

    def test_failure_uses_portuguese(self):
        with self.assertLogs(LOGGER, "WARNING"):
            self.assertEqual(windows_language(failing_read), PORTUGUESE)

    def test_invalid_value_uses_portuguese(self):
        self.assertEqual(windows_language(lambda: None), PORTUGUESE)


class ResolveLanguageTests(unittest.TestCase):
    def test_system_uses_detection(self):
        self.assertEqual(resolve_language(SYSTEM, lambda: SPANISH), SPANISH)

    def test_fixed_language_ignores_detection(self):
        for code in (PORTUGUESE, ENGLISH, SPANISH):
            with self.subTest(code=code):
                self.assertEqual(resolve_language(code, lambda: SPANISH), code)

    def test_unknown_uses_portuguese(self):
        self.assertEqual(resolve_language("fr", lambda: ENGLISH), PORTUGUESE)


class LoadTextsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.program = Path(folder.name) / "programa"
        self.user = Path(folder.name) / "usuario"
        self.program.mkdir()
        self.user.mkdir()

    def write(self, folder: Path, code: str, content: str) -> None:
        (folder / f"{code}.lang").write_text(content, encoding="utf-8")

    def test_user_file_has_priority_and_program_fills_the_rest(self):
        self.write(self.program, "en", "@codigo=en\nSair=Exit\nVoltar=Back\n")
        self.write(self.user, "en", "@codigo=en\nSair=Quit\n")
        texts = load_texts("en", self.program, self.user)
        self.assertEqual(texts, {"Sair": "Quit", "Voltar": "Back"})

    def test_portuguese_has_no_file(self):
        self.write(self.program, "pt", "@codigo=pt\nSair=Exit\n")
        self.assertEqual(load_texts("pt", self.program, self.user), {})

    def test_missing_program_file_is_logged(self):
        with self.assertLogs(LOGGER, "WARNING") as logs:
            self.assertEqual(load_texts("en", self.program, self.user), {})
        self.assertIn("não encontrada", "\n".join(logs.output))

    def test_missing_user_file_is_silent(self):
        self.write(self.program, "en", "@codigo=en\nSair=Exit\n")
        with self.assertNoLogs(LOGGER, "WARNING"):
            self.assertEqual(load_texts("en", self.program, self.user), {"Sair": "Exit"})

    def test_file_with_other_code_is_ignored(self):
        self.write(self.program, "en", "@codigo=en\nSair=Exit\n")
        self.write(self.user, "en", "@codigo=es\nSair=Salir\n")
        with self.assertLogs(LOGGER, "WARNING"):
            self.assertEqual(load_texts("en", self.program, self.user), {"Sair": "Exit"})

    def test_problems_are_logged_with_line_and_without_text(self):
        self.write(self.program, "en", "@codigo=en\nSegredo {a}=Secret\nSair=Exit\n")
        with self.assertLogs(LOGGER, "WARNING") as logs:
            texts = load_texts("en", self.program, None)
        self.assertEqual(texts, {"Sair": "Exit"})
        text = "\n".join(logs.output)
        self.assertIn("linha 2", text)
        self.assertNotIn("Segredo", text)
        self.assertNotIn("Secret", text)

    def test_unreadable_file_is_ignored(self):
        (self.program / "en.lang").write_bytes("Configurações=x".encode("cp1252"))
        with self.assertLogs(LOGGER, "WARNING"):
            self.assertEqual(load_texts("en", self.program, None), {})


class TranslatorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.program = Path(folder.name)
        (self.program / "en.lang").write_text(
            "@codigo=en\nSair=Exit\nErro na opção {opção}.=Error in option {opção}.\n", encoding="utf-8")
        self.detected = ENGLISH
        self.translator = Translator(self.program, lambda: None, lambda: self.detected)

    def test_starts_in_portuguese(self):
        self.assertEqual(self.translator.code, PORTUGUESE)
        self.assertEqual(self.translator.translate("Sair"), "Sair")

    def test_set_language_translates_and_keeps_missing_text(self):
        self.assertEqual(self.translator.set_language(ENGLISH), ENGLISH)
        self.assertEqual(self.translator.translate("Sair"), "Exit")
        self.assertEqual(self.translator.translate("Voltar"), "Voltar")

    def test_system_follows_detection(self):
        self.assertEqual(self.translator.set_language(SYSTEM), ENGLISH)
        self.detected = SPANISH
        with self.assertLogs(LOGGER, "WARNING"):
            self.assertEqual(self.translator.set_language(SYSTEM), SPANISH)
        self.assertEqual(self.translator.translate("Sair"), "Sair")

    def test_back_to_portuguese(self):
        self.translator.set_language(ENGLISH)
        self.translator.set_language(PORTUGUESE)
        self.assertEqual(self.translator.translate("Sair"), "Sair")

    def test_format_with_names(self):
        self.translator.set_language(ENGLISH)
        self.assertEqual(self.translator.format("Erro na opção {opção}.", opção="Salvar"),
                         "Error in option Salvar.")
        self.assertEqual(self.translator.format("Sem {x}.", x=1), "Sem 1.")


class ReloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.program = Path(folder.name) / "programa"
        self.user = Path(folder.name) / "usuario"
        self.program.mkdir()
        self.user.mkdir()
        self.stamp = 1_700_000_000_000_000_000
        self.write(self.program, "@codigo=en\nSair=Exit\n")
        self.translator = Translator(self.program, lambda: self.user, lambda: ENGLISH)
        self.translator.set_language(ENGLISH)

    def write(self, folder: Path, content: str, encoding: str = "utf-8") -> None:
        path = folder / "en.lang"
        path.write_bytes(content.encode(encoding))
        self.stamp += 1_000_000_000
        os.utime(path, ns=(self.stamp, self.stamp))

    def test_unchanged_files_do_not_reload(self):
        self.assertFalse(self.translator.reload_if_changed())

    def test_changed_program_file_reloads(self):
        self.write(self.program, "@codigo=en\nSair=Quit now\n")
        self.assertTrue(self.translator.reload_if_changed())
        self.assertEqual(self.translator.translate("Sair"), "Quit now")
        self.assertFalse(self.translator.reload_if_changed())

    def test_new_user_file_reloads_with_priority(self):
        self.write(self.user, "@codigo=en\nSair=Leave\n")
        self.assertTrue(self.translator.reload_if_changed())
        self.assertEqual(self.translator.translate("Sair"), "Leave")

    def test_broken_file_keeps_previous_translation(self):
        self.write(self.program, "@codigo=en\nSair=Saída\n", "cp1252")
        with self.assertLogs(LOGGER, "WARNING"):
            self.assertFalse(self.translator.reload_if_changed())
        self.assertEqual(self.translator.translate("Sair"), "Exit")
        self.assertFalse(self.translator.reload_if_changed())

    def test_portuguese_never_reloads(self):
        self.translator.set_language(PORTUGUESE)
        self.write(self.program, "@codigo=en\nSair=Quit now\n")
        self.assertFalse(self.translator.reload_if_changed())


class ModuleFunctionsTests(unittest.TestCase):
    def test_marker_returns_text(self):
        self.assertEqual(language.N_("Abrir arquivo"), "Abrir arquivo")

    def test_language_texts(self):
        self.assertEqual(language_text(PORTUGUESE), "Português")
        self.assertEqual(language_text(ENGLISH), "English")
        self.assertEqual(language_text(SPANISH), "Español")
        self.assertEqual(language_text(SYSTEM), "Padrão do sistema")


if __name__ == "__main__":
    unittest.main()
