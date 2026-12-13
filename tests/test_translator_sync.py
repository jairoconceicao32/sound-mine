import tempfile
import unittest
from pathlib import Path

from src.translator.catalog import NEW_SECTION, OUT_SECTION, parse_catalog, parse_lang, read_text
from src.translator.sync import extract, report_lines, synchronize

MAIN_MENU = '''
from src.translator.language import N_


def build():
    return Menu(
        title=N_("Menu principal"),
        items=[
            MenuItem("A", N_("Abrir arquivo"), abrir),
            MenuItem("s", N_("Sair"), sair),
        ],
    )
'''

OTHER = '''
from src.translator.language import _, formatted


def falar(nome, valor):
    _(nome)
    formatted("Erro na opção {opção}.", opção=valor)
    _("Linha 1\\nLinha 2")
'''


class SyncCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "src"
        self.lang = self.root / "lang"
        (self.source / "controllers").mkdir(parents=True)
        self.write_source("controllers/main_menu.py", MAIN_MENU)
        self.write_source("outro.py", OTHER)

    def write_source(self, name: str, content: str) -> None:
        (self.source / name).write_text(content, encoding="utf-8")

    def sync(self):
        return synchronize(self.source, self.lang, self.root)

    def catalog(self):
        return parse_catalog(read_text(self.lang / "catalogo.txt"))

    def english(self):
        return parse_lang(read_text(self.lang / "en.lang"))

    def english_text(self) -> str:
        return read_text(self.lang / "en.lang")

    def set_english(self, old: str, new: str) -> None:
        path = self.lang / "en.lang"
        text = read_text(path)
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


class ExtractTests(SyncCase):
    def test_finds_marked_texts_letters_and_menus(self):
        extraction = extract(self.source, self.root)
        texts = [phrase.text for phrase in extraction.phrases]
        self.assertEqual(texts, [
            "Menu principal",
            "Abrir arquivo", "letra Abrir arquivo",
            "Sair", "letra Sair",
            "Erro na opção {opção}.",
            "Linha 1\nLinha 2",
        ])
        self.assertEqual(extraction.letters, {"Abrir arquivo": "A", "Sair": "S"})
        self.assertEqual(extraction.menus, [["Abrir arquivo", "Sair"]])
        self.assertEqual(extraction.errors, [])

    def test_finds_letters_in_tuples_and_effects(self):
        self.write_source("efeitos.py", '''
from src.translator.language import N_

ITENS = (
    ("A", N_("Aumentar"), 1),
    ("D", N_("Diminuir"), 2),
)
ECO = EffectSpec(effect_id="eco", key="e", label=N_("Eco"))
OUTRO = ("palavra", N_("Não é letra"))
''')
        extraction = extract(self.source, self.root)
        self.assertEqual(extraction.letters, {"Abrir arquivo": "A", "Sair": "S", "Aumentar": "A",
                                              "Diminuir": "D", "Eco": "E"})
        self.assertIn(["Aumentar", "Diminuir"], extraction.menus)
        self.assertNotIn("letra Não é letra", [phrase.text for phrase in extraction.phrases])

    def test_list_of_menu_items_outside_menu_is_a_group(self):
        self.write_source("submenu.py", '''
from src.translator.language import N_


def itens():
    return [
        MenuItem("I", N_("No início"), inicio),
        MenuItem("F", N_("No final"), final),
    ]
''')
        self.assertIn(["No início", "No final"], extract(self.source, self.root).menus)

    def test_f_string_is_an_error(self):
        self.write_source("ruim.py", 'from x import _\n\n_(f"Olá {nome}")\n')
        extraction = extract(self.source, self.root)
        self.assertEqual(len(extraction.errors), 1)
        self.assertIn("src/ruim.py, linha 3", extraction.errors[0])

    def test_file_with_syntax_error_is_reported(self):
        self.write_source("quebrado.py", "def (:\n")
        extraction = extract(self.source, self.root)
        self.assertIn("src/quebrado.py", extraction.errors[0])


class SynchronizeTests(SyncCase):
    def test_creates_catalog_and_language_files(self):
        report = self.sync()
        self.assertEqual(report.added, 7)
        catalog = self.catalog()
        self.assertEqual([section.title for section in catalog.sections], ["Menu principal", NEW_SECTION])
        self.assertEqual(len(catalog.sections[0].phrases), 5)
        for code, name in (("en", "English"), ("es", "Español")):
            lang = parse_lang(read_text(self.lang / f"{code}.lang"))
            self.assertEqual((lang.code, lang.name), (code, name))
            self.assertEqual(dict(lang.texts), {})
            self.assertEqual(lang.problems, ())
        self.assertEqual(report.languages[0].pending, 7)

    def test_new_section_phrases_have_no_source_location(self):
        self.sync()
        hints = [phrase.hint for phrase in self.catalog().sections[1].phrases]
        self.assertEqual(hints[0], "")
        self.assertNotIn("src/", read_text(self.lang / "en.lang"))

    def test_letter_phrase_gets_hint(self):
        self.sync()
        phrases = {phrase.text: phrase.hint for phrase in self.catalog().sections[0].phrases}
        self.assertIn("Letra de atalho", phrases["letra Abrir arquivo"])

    def test_keeps_translations_and_manual_changes(self):
        self.sync()
        self.set_english("\nAbrir arquivo=\n", "\nAbrir arquivo=Open file\n")
        path = self.lang / "catalogo.txt"
        path.write_text(read_text(path).replace("[Novas frases]", "[Mensagens]"),
                        encoding="utf-8", newline="\n")
        report = self.sync()
        self.assertEqual(report.added, 0)
        self.assertEqual(self.english().texts["Abrir arquivo"], "Open file")
        self.assertEqual([section.title for section in self.catalog().sections], ["Menu principal", "Mensagens"])

    def test_multiline_phrase_round_trip(self):
        self.sync()
        self.set_english("Linha 1\\nLinha 2=\n", "Linha 1\\nLinha 2=Line 1\\nLine 2\n")
        self.sync()
        self.assertEqual(self.english().texts["Linha 1\nLinha 2"], "Line 1\nLine 2")
        self.assertIn("Linha 1\nLinha 2", self.catalog().texts())

    def test_removed_phrase_goes_out_of_catalog_with_translation(self):
        self.sync()
        self.set_english("\nSair=\n", "\nSair=Exit\n")
        self.write_source("controllers/main_menu.py", MAIN_MENU.replace(
            '            MenuItem("s", N_("Sair"), sair),\n', ""))
        report = self.sync()
        self.assertEqual(report.removed, 2)
        self.assertNotIn("Sair", self.catalog().texts())
        self.assertIn(f"[{OUT_SECTION}]\n", self.english_text())
        self.assertEqual(self.english().texts["Sair"], "Exit")
        self.assertEqual(report.languages[0].out, 1)

    def test_file_with_broken_line_is_not_rewritten(self):
        self.sync()
        self.set_english("\nSair=\n", "\nSair sem igual\n")
        before = self.english_text()
        report = self.sync()
        self.assertFalse(report.languages[0].updated)
        self.assertEqual(self.english_text(), before)
        self.assertTrue(any("não atualizado" in line for line in report_lines(report)))

    def test_reports_placeholder_and_letter_errors(self):
        self.sync()
        self.set_english("Erro na opção {opção}.=\n", "Erro na opção {opção}.=Error.\n")
        self.set_english("letra Abrir arquivo=\n", "letra Abrir arquivo=s\n")
        report = self.sync()
        errors = report.languages[0].errors
        self.assertEqual(len(errors), 2)
        self.assertIn("marcadores diferentes", errors[0])
        self.assertIn("letra S repetida", errors[1])
        self.assertEqual(self.english().texts.get("letra Abrir arquivo"), "s")

    def test_letter_with_more_than_one_character(self):
        self.sync()
        self.set_english("letra Sair=\n", "letra Sair=Ex\n")
        errors = self.sync().languages[0].errors
        self.assertEqual(len(errors), 1)
        self.assertIn("única letra", errors[0])

    def test_report_lines(self):
        lines = report_lines(self.sync())
        self.assertEqual(lines[0], "Catálogo: 7 frases novas, 0 removidas.")
        self.assertEqual(lines[1], "English: 7 sem tradução, 0 fora do catálogo, 0 com erro.")


if __name__ == "__main__":
    unittest.main()
