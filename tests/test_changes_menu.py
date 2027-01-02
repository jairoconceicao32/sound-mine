import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import wx

from src.controllers import changes_menu
from src.controllers.main_menu import build_main_menu
from src.models.changelog import (
    CHANGELOG_FILES,
    INVALID_TEXT,
    MAX_CHANGELOG_BYTES,
    MISSING_TEXT,
    SOURCE_FOLDER,
    ChangelogError,
    VersionChanges,
    changelog_folder,
    parse_changelog,
    read_changelog,
)
from src.models.errors import READ_CHANGES
from src.translator.language import LANGUAGE_NAMES, set_language
from src.view.list_screen import ListScreen
from src.view.menu_screen import MenuScreen
from src.view.notes_screen import NotesScreen
from tests.test_exit_flow import ScreenFlowCase, flush, setUpModule

TEXT = "V 1.1.0\r\n\r\nNovidades\r\n- Eco:\r\n  - forte;\r\n\r\nV 1.0.0\r\n\r\n- Início\r\n"
CHANGES = (VersionChanges("1.1.0", "Novidades\n- Eco:\n  - forte;"), VersionChanges("1.0.0", "- Início"))


class ChangelogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, name: str, data: bytes) -> None:
        (self.folder / name).write_bytes(data)

    def assert_error(self, reason: str, language: str = "pt") -> None:
        with self.assertRaises(ChangelogError) as caught:
            read_changelog(language, self.folder)
        self.assertEqual(caught.exception.reason, reason)

    def test_splits_versions_and_keeps_indentation(self):
        self.assertEqual(parse_changelog(TEXT), CHANGES)

    def test_version_inside_a_phrase_does_not_start_a_block(self):
        changes = parse_changelog("V 1.0.0\n- Corrige a V 0.9.0\n")
        self.assertEqual(changes, (VersionChanges("1.0.0", "- Corrige a V 0.9.0"),))

    def test_version_without_text_is_ignored(self):
        self.assertEqual(parse_changelog("V 1.1.0\n\nV 1.0.0\n- A"), (VersionChanges("1.0.0", "- A"),))

    def test_reads_the_file_of_each_language(self):
        for language, name in CHANGELOG_FILES.items():
            self.write(name, f"V 1.0.0\n- {language}".encode())
        for language in CHANGELOG_FILES:
            self.assertEqual(read_changelog(language, self.folder)[0].text, f"- {language}")

    def test_missing_or_invalid_translation_falls_back_to_portuguese(self):
        self.write("changelog.txt", b"\xef\xbb\xbf" + TEXT.encode())
        self.write("changelogES.txt", b"\xff\xfe\x00")
        self.assertEqual(read_changelog("en", self.folder), CHANGES)
        self.assertEqual(read_changelog("es", self.folder), CHANGES)

    def test_missing_file(self):
        self.assert_error(MISSING_TEXT)
        self.assert_error(MISSING_TEXT, "en")

    def test_invalid_files(self):
        for data in (b"", b"texto sem versao", b"V 1.0.0\n\xff", b"V 1.0.0\n" + b"a" * MAX_CHANGELOG_BYTES):
            with self.subTest(data=data[:20]):
                self.write("changelog.txt", data)
                self.assert_error(INVALID_TEXT)

    def test_package_reads_docs_next_to_the_program(self):
        self.assertEqual(changelog_folder(), SOURCE_FOLDER)
        program = self.folder / "Sound Mine.exe"
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", str(program)):
            self.assertEqual(changelog_folder(), self.folder.resolve() / "docs")

    def test_repository_changelogs_have_every_version_in_every_language(self):
        self.assertEqual(set(CHANGELOG_FILES), set(LANGUAGE_NAMES))
        versions = {}
        for language, name in CHANGELOG_FILES.items():
            text = (SOURCE_FOLDER / name).read_text(encoding="utf-8-sig")
            versions[language] = [change.version for change in parse_changelog(text)]
            self.assertEqual(versions[language], re.findall(r"(?m)^V (\S+)\s*$", text))
        self.assertEqual(versions["en"], versions["pt"])
        self.assertEqual(versions["es"], versions["pt"])


class ChangesMenuTests(ScreenFlowCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(set_language, "pt")
        patcher = mock.patch.object(changes_menu, "read_changelog", return_value=CHANGES)
        self.read = patcher.start()
        self.addCleanup(patcher.stop)
        item = next(item for item in build_main_menu(self.manager).items if item.label == "Mudanças recentes")
        item.action()
        flush()
        self.menu = self.manager.current

    def open_option(self, letter: str):
        self.letter(letter)
        self.press(wx.WXK_RETURN)
        return self.manager.current

    def test_main_menu_option_opens_the_submenu(self):
        self.assertIsInstance(self.menu, MenuScreen)
        self.assertEqual(self.menu.title, "Mudanças recentes")
        self.press(wx.WXK_ESCAPE)
        self.assertIs(self.manager.current, self.main_menu)

    def test_option_comes_before_the_update_check(self):
        labels = [item.label for item in build_main_menu(self.manager, lambda: None).items]
        self.assertEqual(labels, ["Abrir arquivo", "Configurações", "Mudanças recentes",
                                  "Verificar atualizações", "Sair"])

    def test_latest_version_shows_only_the_first_block(self):
        screen = self.open_option("U")
        self.assertIsInstance(screen, NotesScreen)
        self.assertEqual(screen.title, "Mudanças da versão 1.1.0")
        self.assertEqual(screen.text, CHANGES[0].text)
        self.assertIn("Esc ou o botão Fechar: volta à tela anterior.", screen.help_lines())
        self.press(wx.WXK_ESCAPE)
        self.assertIs(self.manager.current, self.menu)

    def test_history_lists_all_versions_and_returns_to_the_same_item(self):
        history = self.open_option("H")
        self.assertIsInstance(history, ListScreen)
        self.assertEqual([item.label for item in history.model.items], ["Versão 1.1.0", "Versão 1.0.0"])
        self.press(wx.WXK_DOWN)
        self.press(wx.WXK_RETURN)
        self.assertEqual(self.manager.current.text, "- Início")
        self.press(wx.WXK_TAB)
        self.press(wx.WXK_RETURN)
        self.assertIs(self.manager.current, history)
        self.assertEqual(history.model.current().label, "Versão 1.0.0")
        self.press(wx.WXK_ESCAPE)
        self.assertIs(self.manager.current, self.menu)

    def test_disabled_tips_speak_only_the_history_title(self):
        with mock.patch.object(self.manager.settings, "disable_tips", True, create=True):
            self.open_option("H")
            self.assertIn("fala: Histórico de mudanças", self.log)

    def test_error_is_reported_and_menu_stays_open(self):
        self.read.side_effect = ChangelogError(MISSING_TEXT)
        for letter in "UH":
            self.log.clear()
            self.assertIs(self.open_option(letter), self.menu)
            self.assertIn(f"erro [{READ_CHANGES}]: {MISSING_TEXT}", self.log)

    def test_uses_the_program_language(self):
        set_language("en")
        history = self.open_option("H")
        self.read.assert_called_once_with("en")
        self.assertEqual(history.title, "Change history")
        self.assertEqual(history.model.current().label, "Version 1.1.0")
        self.assertIn("Enter: opens the selected item.", history.help_lines())


if __name__ == "__main__":
    unittest.main()
