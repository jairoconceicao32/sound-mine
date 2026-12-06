import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.controllers.confirmation import yes_no
from src.controllers.effect_preview import applied_message, effect_options
from src.controllers.effects_menu import conflict_question, not_last_error
from src.models.errors import user_message
from src.controllers.menu_model import LetterMode, Menu, MenuItem
from src.controllers.menu_navigator import MenuNavigator
from src.translator.language import ENGLISH, Translator

TRANSLATION = """@codigo=en
Menu principal=Main menu
Use as setas.=Use the arrows.
Abrir arquivo=Open file
letra Abrir arquivo=o
Configurações=Settings
Sair=Exit
letra Sair=x
Remover=Remove
Qual sua opção?=What is your choice?
Desfazer=Undo
Desfazer?=Undo?
Sim=Yes
Não=No
Eco=Echo
Fade in=Fade-in
Efeito {efeito} aplicado.=Effect {efeito} applied.
Efeito {efeito}=Effect {efeito}
Aplicar efeito=Apply effect
Este áudio já possui o efeito {anterior} aplicado. Para utilizar {novo}, será necessário substituir o efeito existente.=This audio already has {anterior}. To use {novo}, replace it.
O efeito {anterior} não pode ser substituído, porque o áudio foi alterado depois dele.={anterior} cannot be replaced.
Para aplicar {novo}, desfaça as alterações feitas depois do efeito {anterior}.=To apply {novo}, undo the changes after {anterior}.
"""


def noop() -> None:
    pass


def main_menu(letter_mode: LetterMode = LetterMode.SELECT) -> Menu:
    return Menu(
        title="Menu principal",
        intro="Use as setas.",
        items=[
            MenuItem("A", "Abrir arquivo", noop),
            MenuItem("C", "Configurações", noop),
            MenuItem("S", "Sair", noop),
        ],
        letter_mode=letter_mode,
    )


class MenuTranslationTests(unittest.TestCase):
    def use_translation(self, content: str) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "en.lang").write_text(content, encoding="utf-8")
        translator = Translator(Path(folder.name), lambda: None, lambda: ENGLISH)
        translator.set_language(ENGLISH)
        for target, value in (("src.translator.language.translator", translator),
                              ("src.controllers.menu_model._warned_menus", set())):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_portuguese_keeps_original_texts(self):
        menu = main_menu(LetterMode.ACTIVATE)
        self.assertEqual(menu.display_title, "Menu principal")
        self.assertEqual(menu.opening_message, "Use as setas.")
        self.assertEqual([menu.item_text(item) for item in menu.items],
                         ["A - Abrir arquivo", "C - Configurações", "S - Sair"])

    def test_translated_texts_and_letters(self):
        self.use_translation(TRANSLATION)
        menu = main_menu(LetterMode.ACTIVATE)
        self.assertEqual(menu.display_title, "Main menu")
        self.assertEqual(menu.opening_message, "Use the arrows.")
        self.assertEqual([menu.item_text(item) for item in menu.items],
                         ["O - Open file", "C - Settings", "X - Exit"])
        self.assertEqual(menu.items[0].label, "Abrir arquivo")

    def test_navigator_uses_translated_letters(self):
        self.use_translation(TRANSLATION)
        navigator = MenuNavigator(main_menu())
        self.assertEqual(navigator.select_by_key("x").label, "Sair")
        self.assertIsNone(navigator.select_by_key("S"))

    def test_repeated_letters_fall_back_to_original_letters(self):
        self.use_translation(TRANSLATION.replace("letra Sair=x", "letra Sair=o"))
        menu = main_menu(LetterMode.ACTIVATE)
        with self.assertLogs("src.controllers.menu_model", "WARNING"):
            texts = [menu.item_text(item) for item in menu.items]
        self.assertEqual(texts, ["A - Open file", "C - Settings", "S - Exit"])
        self.assertEqual(MenuNavigator(menu).select_by_key("S").label, "Sair")

    def test_translated_letter_colliding_with_untranslated_letter_falls_back(self):
        self.use_translation(TRANSLATION.replace("letra Sair=x", "letra Sair=c"))
        menu = main_menu()
        with self.assertLogs("src.controllers.menu_model", "WARNING"):
            self.assertEqual(menu.item_key(menu.items[2]), "S")

    def test_invalid_translated_letter_uses_original(self):
        self.use_translation(TRANSLATION.replace("letra Abrir arquivo=o", "letra Abrir arquivo=Op"))
        menu = main_menu()
        self.assertEqual(menu.item_key(menu.items[0]), "A")

    def test_question_follows_translated_title(self):
        menu = Menu(title="Remover", items=[MenuItem("A", "Sair", noop)], question="Qual sua opção?")
        self.assertEqual(menu.opening_message, "Remover. Qual sua opção?")
        self.use_translation(TRANSLATION)
        self.assertEqual(menu.opening_message, "Remove. What is your choice?")

    def test_intro_has_priority_over_question(self):
        self.use_translation(TRANSLATION)
        menu = Menu(title="Remover", items=[MenuItem("A", "Sair", noop)], intro="Use as setas.",
                    question="Qual sua opção?")
        self.assertEqual(menu.opening_message, "Use the arrows.")

    def test_confirmation_is_translated(self):
        self.use_translation(TRANSLATION)
        confirmation = yes_no("Desfazer", "Desfazer?", noop, noop, noop, default_yes=False)
        self.assertEqual(confirmation.display_title, "Undo")
        self.assertEqual(confirmation.display_question, "Undo?")
        self.assertEqual(confirmation.labels, ("Yes", "No"))
        self.assertEqual(confirmation.options[0].label, "Sim")

    def test_confirmation_letters_follow_translation(self):
        confirmation = yes_no("Desfazer", "Desfazer?", noop, noop, noop)
        self.assertEqual(confirmation.index_for_key("s"), 0)
        self.use_translation(TRANSLATION)
        self.assertEqual(confirmation.index_for_key("y"), 0)
        self.assertEqual(confirmation.index_for_key("n"), 1)
        self.assertIsNone(confirmation.index_for_key("s"))

    def test_effect_messages_use_translated_names(self):
        self.use_translation(TRANSLATION)
        self.assertEqual(applied_message("Eco"), "Effect Echo applied.")
        self.assertEqual(conflict_question("Eco", "Fade in"), "This audio already has Echo. To use Fade-in, replace it.")
        self.assertEqual(user_message(not_last_error("Eco", "Fade in")),
                         "Echo cannot be replaced. To apply Fade-in, undo the changes after Echo.")

    def test_effect_options_are_translated(self):
        self.use_translation(TRANSLATION)
        options = effect_options("Eco", noop, noop, noop)
        self.assertEqual(options.display_title, "Effect Echo")
        self.assertEqual(options.labels[0], "Apply effect")
        self.assertEqual(options.options[0].label, "Aplicar efeito")


if __name__ == "__main__":
    unittest.main()
