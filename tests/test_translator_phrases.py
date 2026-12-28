from src.translator.catalog import parse_lang, read_text
from src.translator.editor import TranslationEditor, prepare_work_folder
from src.translator.phrases import PhraseListError, collect_text, read_phrases
from src.translator.sync import extract, synchronize_with
from tests.test_exit_flow import setUpModule
from tests.test_translator_editor import EditorCase
from tests.test_translator_sync import SyncCase


class PhraseListTests(SyncCase):
    def setUp(self):
        super().setUp()
        self.sync()
        self.path = self.root / "frases.json"
        self.work = self.root / "traducoes"
        self.export()

    def export(self) -> None:
        self.path.write_text(collect_text(self.source, self.lang, self.root), encoding="utf-8", newline="\n")

    def work_english(self) -> dict[str, str]:
        return dict(parse_lang(read_text(self.work / "en.lang")).texts)

    def test_list_keeps_catalog_letters_and_menus(self):
        phrases = read_phrases(self.path)
        extraction = extract(self.source, self.root)
        self.assertEqual(phrases.catalog, self.catalog())
        self.assertEqual((phrases.extraction.letters, phrases.extraction.menus),
                         (extraction.letters, extraction.menus))

    def test_catalog_different_from_code_is_refused(self):
        self.write_source("novo.py", '_("Frase nova")\n')
        with self.assertRaises(PhraseListError):
            collect_text(self.source, self.lang, self.root)

    def test_invalid_list_is_refused(self):
        for content in ("", "[]", "{}", '{"catalogo": "", "letras": {}, "menus": []}'):
            self.path.write_text(content, encoding="utf-8")
            with self.subTest(content), self.assertRaises(PhraseListError):
                read_phrases(self.path)

    def test_first_opening_copies_the_program_translations(self):
        self.set_english("\nSair=\n", "\nSair=Exit\n")
        prepare_work_folder(self.work, self.lang, self.path)
        self.assertEqual(self.work_english(), {"Sair": "Exit"})
        self.assertTrue((self.work / "catalogo.txt").is_file())

    def test_next_openings_keep_the_translator_work(self):
        prepare_work_folder(self.work, self.lang, self.path)
        path = self.work / "en.lang"
        path.write_text(read_text(path).replace("\nSair=\n", "\nSair=Quit\n"), encoding="utf-8", newline="\n")
        prepare_work_folder(self.work, self.lang, self.path)
        self.assertEqual(self.work_english(), {"Sair": "Quit"})

    def test_new_list_adds_phrases_and_keeps_translations(self):
        self.set_english("\nSair=\n", "\nSair=Exit\n")
        prepare_work_folder(self.work, self.lang, self.path)
        self.write_source("novo.py", '_("Frase nova")\n')
        self.sync()
        self.export()
        phrases = read_phrases(self.path)
        report = synchronize_with(phrases.catalog, phrases.extraction, self.work)
        self.assertEqual((report.added, report.removed), (1, 0))
        self.assertEqual(self.work_english(), {"Sair": "Exit"})
        self.assertIn("\nFrase nova=\n", read_text(self.work / "en.lang"))


class PackagedEditorTests(EditorCase):
    def setUp(self):
        super().setUp()
        self.path = self.root / "frases.json"
        self.path.write_text(collect_text(self.source, self.lang, self.root), encoding="utf-8", newline="\n")
        self.packaged = TranslationEditor(self.manager, self.lang, self.root / "sem_codigo", self.root, self.path)

    def test_synchronizes_without_source(self):
        self.packaged.start()
        labels = [item.label for item in self.manager.current._model.items]
        self.assertIn("Sincronizar frases com o programa", labels)
        self.packaged._synchronize()
        self.assertIn("diálogo [Sincronização]: Catálogo: 0 frases novas, 0 removidas.", "\n".join(self.log))

    def test_checks_repeated_letters_without_source(self):
        self.assertIsNotNone(self.packaged.session("en").check("letra Sair", "A").warning)
