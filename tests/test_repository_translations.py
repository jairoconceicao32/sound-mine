import unittest

from src.translator.catalog import CATALOG_NAME, parse_catalog, parse_lang, read_pairs, read_text
from src.translator.language import PROGRAM_LANG_FOLDER, TRANSLATED
from src.translator.sync import extract, letter_errors

SYNC_COMMAND = r"venv\Scripts\python.exe -m src.translator.sync"


class RepositoryTranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extraction = extract()
        cls.catalog = parse_catalog(read_text(PROGRAM_LANG_FOLDER / CATALOG_NAME))
        cls.catalog_texts = cls.catalog.texts()

    def test_code_has_no_marking_errors(self):
        self.assertEqual(self.extraction.errors, [])

    def test_every_marked_phrase_is_in_the_catalog(self):
        known = set(self.catalog_texts)
        missing = [f"{phrase.file}, linha {phrase.line}: {phrase.text}"
                   for phrase in self.extraction.phrases if phrase.text not in known]
        self.assertEqual(missing, [], f"Frases marcadas no código e fora do catálogo. Rode: {SYNC_COMMAND}")

    def test_catalog_has_no_phrase_removed_from_code(self):
        found = {phrase.text for phrase in self.extraction.phrases}
        stale = [text for text in self.catalog_texts if text not in found]
        self.assertEqual(stale, [], f"Frases do catálogo que saíram do código. Rode: {SYNC_COMMAND}")

    def test_language_files_follow_the_catalog(self):
        for code in TRANSLATED:
            with self.subTest(idioma=code):
                text = read_text(PROGRAM_LANG_FOLDER / f"{code}.lang")
                lang = parse_lang(text)
                self.assertEqual(lang.code, code)
                self.assertEqual([(problem.line, problem.reason) for problem in lang.problems], [])
                pairs = read_pairs(text).pairs
                missing = [phrase for phrase in self.catalog_texts if phrase not in pairs]
                self.assertEqual(missing, [], f"Frases do catálogo fora de {code}.lang. Rode: {SYNC_COMMAND}")
                self.assertEqual(letter_errors(self.extraction, dict(lang.texts)), [])


if __name__ == "__main__":
    unittest.main()
