import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.controllers.settings import (
    ButtonField,
    NumberField,
    OptionField,
    SettingsForm,
    SettingsTab,
    TextField,
    ToggleField,
    translated_affix,
)
from src.models.errors import SoundMineError, user_message
from src.translator.language import ENGLISH, Translator

TRANSLATION = """@codigo=en
Configurações=Settings
Geral=General
Desempenho=Performance
Guia {guia}  ({posição} de {total})=Tab {guia}  ({posição} of {total})
Tipo de canal=Channel type
Estéreo=Stereo
Desativar sons=Disable sounds
marcado=checked
não marcado=not checked
Memória=Memory
megabytes=megabytes EN
Automático=Automatic
Nome=Name
em branco=blank
Salvar configurações=Save settings
Falhou.=Failed.
Tente de novo.=Try again.
"""


def noop() -> None:
    pass


def build_form() -> SettingsForm:
    return SettingsForm(
        title="Configurações",
        tabs=[
            SettingsTab("Geral", [
                OptionField("channel", "Tipo de canal", ("Estéreo", "Mono")),
                ToggleField("sounds", "Desativar sons"),
                TextField("name", "Nome"),
            ]),
            SettingsTab("Desempenho", [
                NumberField("memory", "Memória", minimum=0, maximum=10, suffix=" megabytes",
                            zero_text="Automático"),
            ]),
        ],
        buttons=[ButtonField("Salvar configurações", noop)],
        values={},
    )


class SettingsTranslationTests(unittest.TestCase):
    def use_translation(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        (Path(folder.name) / "en.lang").write_text(TRANSLATION, encoding="utf-8")
        translator = Translator(Path(folder.name), lambda: None, lambda: ENGLISH)
        translator.set_language(ENGLISH)
        patcher = mock.patch("src.translator.language.translator", translator)
        patcher.start()
        self.addCleanup(patcher.stop)

    def texts(self, form: SettingsForm) -> list[str]:
        return [form.text_of(field) for field in form.fields]

    def test_portuguese_keeps_original_texts(self):
        form = build_form()
        self.assertEqual(form.display_title, "Configurações")
        self.assertEqual(form.tab_message, "Guia Geral  (1 de 2)")
        self.assertEqual(self.texts(form), [
            "Guia: Geral",
            "Tipo de canal: Estéreo",
            "Desativar sons: não marcado",
            "Nome: em branco",
            "Salvar configurações",
        ])

    def test_translated_texts(self):
        self.use_translation()
        form = build_form()
        self.assertEqual(form.display_title, "Settings")
        self.assertEqual(form.tab_message, "Tab General  (1 of 2)")
        self.assertEqual(self.texts(form), [
            "Guia: General",
            "Channel type: Stereo",
            "Disable sounds: not checked",
            "Name: blank",
            "Save settings",
        ])

    def test_translated_number_texts(self):
        self.use_translation()
        form = build_form()
        form.next_tab()
        self.assertEqual(form.tab_message, "Tab Performance  (2 of 2)")
        field = form.tab.fields[0]
        self.assertEqual(form.value_of(field), "Automatic")
        while form.current() is not field:
            form.next_field()
        form.set_text("4")
        self.assertEqual(form.value_of(field), "4 megabytes EN")

    def test_values_stay_original(self):
        self.use_translation()
        form = build_form()
        self.assertEqual(form.values["channel"], "Estéreo")

    def test_affix_keeps_spaces(self):
        self.assertEqual(translated_affix(" megabytes"), " megabytes")
        self.assertEqual(translated_affix(""), "")
        self.assertEqual(translated_affix("%"), "%")

    def test_error_message_is_translated(self):
        self.use_translation()
        self.assertEqual(user_message(SoundMineError("Falhou.", "Tente de novo.")), "Failed. Try again.")
        self.assertEqual(user_message(SoundMineError("Falhou.")), "Failed.")
        self.assertEqual(user_message(SoundMineError("Outro erro.")), "Outro erro.")


if __name__ == "__main__":
    unittest.main()
