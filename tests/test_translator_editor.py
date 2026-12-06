import tempfile
import unittest
from pathlib import Path
from unittest import mock

import wx

from src.controllers.settings import (
    InfoField,
    SettingsDefinitionError,
    SettingsForm,
    SettingsTab,
    TextField,
)
from src.translator.catalog import parse_lang, read_text
from src.translator.editor import TRANSLATION_FIELD, TranslationEditor, max_translation_length
from src.translator.session import SessionError, TranslationSession, load_catalog
from src.translator.sync import synchronize
from src.view.confirm_screen import ConfirmScreen
from src.view.keys import Command, KeyCommand, translate
from src.view.list_screen import ListScreen
from src.view.settings_screen import SettingsScreen
from tests.test_exit_flow import FakeAnnouncer, ScreenFlowCase, flush, setUpModule
from tests.test_translator_sync import MAIN_MENU


class DialogAnnouncer(FakeAnnouncer):
    def dialog(self, message: str, title: str, icon: int = 0) -> None:
        self._log.append(f"diálogo [{title}]: {message}")


class TextFieldFormTests(unittest.TestCase):
    def make_form(self, value: str = "") -> SettingsForm:
        return SettingsForm("Frase", [SettingsTab("Frase", [
            InfoField("Original em português", "Abrir arquivo"),
            TextField("translation", "Tradução para English", 10),
        ])], [], {"translation": value}, show_tab_selector=False)

    def test_info_field_is_spoken_and_has_no_value(self):
        form = self.make_form()
        self.assertEqual(form.text_of(form.current()), "Original em português: Abrir arquivo")
        self.assertEqual(form.values, {"translation": ""})
        self.assertFalse(form.change_value(1))

    def test_text_field_accepts_text_and_trims(self):
        form = self.make_form()
        form.next_field()
        self.assertEqual(form.text_of(form.current()), "Tradução para English: em branco")
        self.assertTrue(form.set_text("  Open file "))
        self.assertEqual(form.values["translation"], "Open file")

    def test_text_field_rejects_long_text_and_line_breaks(self):
        form = self.make_form("Antes")
        form.next_field()
        self.assertFalse(form.set_text("x" * 11))
        self.assertFalse(form.set_text("a\nb"))
        self.assertEqual(form.values["translation"], "Antes")

    def test_initial_value_is_cut_to_maximum(self):
        self.assertEqual(self.make_form("y" * 20).values["translation"], "y" * 10)

    def test_invalid_definitions(self):
        with self.assertRaises(SettingsDefinitionError):
            TextField("t", "T", 0)
        with self.assertRaises(SettingsDefinitionError):
            TextField("t", "T", 5, "não chamável")
        with self.assertRaises(SettingsDefinitionError):
            InfoField(" ", "x")


class EditorCase(ScreenFlowCase):
    def setUp(self):
        super().setUp()
        self.manager.announcer = DialogAnnouncer(self.log)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "src"
        self.lang = self.root / "lang"
        (self.source / "controllers").mkdir(parents=True)
        (self.source / "controllers" / "main_menu.py").write_text(MAIN_MENU, encoding="utf-8")
        synchronize(self.source, self.lang, self.root)
        self.editor = TranslationEditor(self.manager, self.lang, self.source, self.root)

    def english(self) -> dict[str, str]:
        return dict(parse_lang(read_text(self.lang / "en.lang")).texts)

    def session(self) -> TranslationSession:
        return self.editor.session("en")

    def section_phrases(self):
        return list(self.session().sections()[0].phrases)

    def open_phrase(self, index: int, list_model=None) -> SettingsScreen:
        session = self.session()
        return self.editor.edit(session, list(session.sections()[0].phrases), index, "Menu principal", list_model)

    @staticmethod
    def type_translation(screen: SettingsScreen, text: str) -> None:
        form = screen._form
        form.next_field()
        form.set_text(text)

    @staticmethod
    def press(screen: SettingsScreen, label: str) -> None:
        next(button for button in screen._form.buttons if button.label == label).action()
        flush()


class SessionTests(EditorCase):
    def test_counts_pending(self):
        session = self.session()
        self.assertEqual(session.pending_count(), 5)
        self.assertEqual(len(session.all_phrases()), 5)

    def test_save_keeps_file_format(self):
        session = self.session()
        self.assertTrue(session.save("Sair", "Exit"))
        self.assertFalse(session.save("Sair", "Exit"))
        self.assertEqual(self.english(), {"Sair": "Exit"})
        self.assertEqual(session.pending_count(), 4)

    def test_checks(self):
        session = self.session()
        self.assertEqual(session.check("Sair", "").error, None)
        self.assertIsNotNone(session.check("letra Sair", "Ex").error)
        self.assertIn("A letra S", session.check("letra Abrir arquivo", "s").warning)
        self.assertIsNone(session.check("letra Abrir arquivo", "O").warning)
        self.assertIsNotNone(session.check("Erro {x}", "Error").warning)
        self.assertIsNotNone(session.check("Sair", "x" * 3000).error)

    def test_broken_language_file_is_refused(self):
        path = self.lang / "en.lang"
        path.write_text(read_text(path) + "linha sem igual\n", encoding="utf-8")
        with self.assertRaises(SessionError) as context:
            self.session()
        self.assertIn("en.lang", str(context.exception))

    def test_missing_catalog(self):
        (self.lang / "catalogo.txt").unlink()
        with self.assertRaises(SessionError):
            load_catalog(self.lang)

    def test_max_translation_length(self):
        self.assertEqual(max_translation_length("Sair"), 2000 - 5)


class EditorFlowTests(EditorCase):
    def test_main_list_shows_languages_sync_and_exit(self):
        self.editor.start()
        labels = [item.label for item in self.manager.current.model.items]
        self.assertEqual(labels, ["English: 5 pendentes de 5", "Español: 5 pendentes de 5",
                                  "Sincronizar frases com o programa", "Sair"])

    def test_without_source_there_is_no_sync_option(self):
        editor = TranslationEditor(self.manager, self.lang, self.root / "sem_codigo", self.root)
        editor.start()
        labels = [item.label for item in self.manager.current.model.items]
        self.assertNotIn("Sincronizar frases com o programa", labels)

    def test_language_and_section_lists(self):
        self.editor.start()
        self.manager.current.model.current().action()
        language = self.manager.current
        self.assertIsInstance(language, ListScreen)
        self.assertEqual([item.label for item in language.model.items],
                         ["Traduzir todas as pendentes: 5", "Menu principal: 5 pendentes de 5", "Voltar"])
        language.model.items[1].action()
        section = self.manager.current
        self.assertEqual(section.model.items[0].label, "Menu principal: pendente")

    def test_save_and_next_moves_to_next_phrase(self):
        screen = self.open_phrase(0)
        self.type_translation(screen, "Main menu")
        self.press(screen, "Salvar e próxima")
        self.assertEqual(self.english(), {"Menu principal": "Main menu"})
        current = self.manager.current
        self.assertIsInstance(current, SettingsScreen)
        self.assertEqual(current.title, "Menu principal, frase 2 de 5")

    def test_enter_in_translation_saves_and_moves(self):
        screen = self.open_phrase(0)
        self.type_translation(screen, "Main menu")
        screen._form.current().on_enter()
        flush()
        self.assertEqual(self.manager.current.title, "Menu principal, frase 2 de 5")

    def test_last_phrase_returns_to_list_with_notice(self):
        self.editor.start()
        self.manager.current.model.current().action()
        self.manager.current.model.items[1].action()
        section = self.manager.current
        section.model.select(4)
        section.model.current().action()
        screen = self.manager.current
        self.type_translation(screen, "X")
        self.log.clear()
        self.press(screen, "Salvar e próxima")
        self.assertIs(self.manager.current, section)
        self.assertIn("fala: Fim da lista.", self.log)
        self.assertEqual(section.model.index, 4)

    def test_previous_on_first_phrase_stays(self):
        screen = self.open_phrase(0)
        self.type_translation(screen, "Main menu")
        self.press(screen, "Salvar e anterior")
        self.assertIs(self.manager.current, screen)
        self.assertEqual(self.log[-1], "fala: Esta é a primeira frase.")
        self.assertEqual(self.english(), {"Menu principal": "Main menu"})

    def test_next_pending_skips_translated(self):
        self.session().save("Abrir arquivo", "Open file")
        screen = self.open_phrase(0)
        self.type_translation(screen, "Main menu")
        self.press(screen, "Salvar e próxima pendente")
        self.assertEqual(self.manager.current.title, "Menu principal, frase 3 de 5")

    def test_back_does_not_save(self):
        screen = self.open_phrase(0)
        self.type_translation(screen, "Main menu")
        self.press(screen, "Voltar para a lista")
        self.assertIs(self.manager.current, self.main_menu)
        self.assertEqual(self.english(), {})

    def test_invalid_letter_is_refused(self):
        screen = self.open_phrase(2)
        self.type_translation(screen, "Ab")
        self.press(screen, "Salvar e próxima")
        self.assertIs(self.manager.current, screen)
        self.assertEqual(self.log[-1], "fala: A letra de atalho precisa ser uma única letra ou número.")
        self.assertEqual(self.english(), {})

    def test_repeated_letter_asks_and_saves_on_yes(self):
        screen = self.open_phrase(2)
        self.type_translation(screen, "S")
        self.press(screen, "Salvar e próxima")
        confirm = self.manager.current
        self.assertIsInstance(confirm, ConfirmScreen)
        self.assertEqual(confirm.selected, "Não")
        confirm._confirmation.options[0].action()
        flush()
        self.assertEqual(self.english(), {"letra Abrir arquivo": "S"})
        self.assertEqual(self.manager.current.title, "Menu principal, frase 4 de 5")

    def test_repeated_letter_no_keeps_form(self):
        screen = self.open_phrase(2)
        self.type_translation(screen, "S")
        self.press(screen, "Salvar e próxima")
        self.manager.current._confirmation.options[1].action()
        flush()
        self.assertIs(self.manager.current, screen)
        self.assertEqual(self.english(), {})

    def test_synchronize_option_shows_report(self):
        self.editor.start()
        sync = next(item for item in self.manager.current.model.items
                    if item.label == "Sincronizar frases com o programa")
        sync.action()
        self.assertTrue(any(line.startswith("diálogo [Sincronização]: Catálogo: 0 frases novas")
                            for line in self.log))

    def test_open_language_with_broken_file_shows_error(self):
        path = self.lang / "en.lang"
        path.write_text(read_text(path) + "linha sem igual\n", encoding="utf-8")
        self.editor.start()
        main = self.manager.current
        self.assertEqual(main.model.items[0].label, "English: indisponível")
        main.model.items[0].action()
        self.assertIs(self.manager.current, main)
        self.assertTrue(any(line.startswith("erro [abrir a tradução]") for line in self.log))


class CopyOriginalTests(EditorCase):
    def setUp(self):
        super().setUp()
        self.copied: list[str] = []
        self.result = True

        def fake_copy(text: str) -> bool:
            self.copied.append(text)
            return self.result

        patcher = mock.patch("src.translator.editor.copy_to_clipboard", fake_copy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hinted_index(self) -> int:
        return next(index for index, phrase in enumerate(self.section_phrases()) if phrase.hint)

    def ctrl_shift_c(self) -> None:
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("C"))
        event.SetControlDown(True)
        event.SetShiftDown(True)
        self.manager._on_char_hook(event)
        flush()

    def test_shortcut_copies_only_the_original(self):
        index = self.hinted_index()
        self.open_phrase(index)
        self.log.clear()
        self.ctrl_shift_c()
        self.assertEqual(self.copied, [self.section_phrases()[index].text])
        self.assertEqual(self.log[-1], "fala: Original copiado.")

    def test_shortcut_works_in_the_translation_box(self):
        screen = self.open_phrase(0)
        self.press_key(wx.WXK_TAB)
        self.assertIsInstance(screen.focus_target(), wx.TextCtrl)
        self.ctrl_shift_c()
        self.assertEqual(self.copied, [self.section_phrases()[0].text])
        self.assertEqual(screen._form.values[TRANSLATION_FIELD], "")

    def test_button_is_last_and_copies(self):
        screen = self.open_phrase(0)
        self.assertEqual(screen._form.buttons[-1].label, "Copiar original")
        self.press(screen, "Copiar original")
        self.assertEqual(self.copied, [self.section_phrases()[0].text])

    def test_failure_is_spoken(self):
        self.open_phrase(0)
        self.result = False
        self.ctrl_shift_c()
        self.assertEqual(self.log[-1], "fala: Não foi possível copiar o original.")

    def test_help_mentions_the_shortcut(self):
        screen = self.open_phrase(0)
        self.assertIn("Ctrl+Shift+C: copia a frase original, sem a dica, para a área de transferência.",
                      screen.help_lines())

    def press_key(self, key_code: int) -> None:
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(key_code)
        self.manager._on_char_hook(event)
        flush()


class CopyKeyTests(unittest.TestCase):
    def key(self, control: bool, shift: bool, alt: bool = False):
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(ord("C"))
        event.SetControlDown(control)
        event.SetShiftDown(shift)
        event.SetAltDown(alt)
        return translate(event)

    def test_only_ctrl_shift_c_is_copy(self):
        self.assertEqual(self.key(True, True), KeyCommand(Command.COPY))
        self.assertIsNone(self.key(True, False))
        self.assertIsNone(self.key(True, True, True))


if __name__ == "__main__":
    unittest.main()
