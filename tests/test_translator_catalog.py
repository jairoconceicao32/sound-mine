import tempfile
import unittest
from pathlib import Path

from src.translator.catalog import (
    MAX_FILE_BYTES,
    MAX_LINE_CHARS,
    LangFileError,
    parse_lang,
    placeholder_problem,
    read_lang,
)

HEADER = "@codigo=en\n@nome=English\n"


def reasons(text: str) -> list[tuple[int, str]]:
    return [(problem.line, problem.reason) for problem in parse_lang(text).problems]


class ParseLangTests(unittest.TestCase):
    def test_reads_header_sections_comments_and_translations(self):
        lang = parse_lang(
            "# Tradução do Sound Mine.\n"
            "@codigo = en\n"
            "@nome = English\n"
            "\n"
            "[Menu principal]\n"
            "# Letra de atalho.\n"
            "letra Abrir arquivo=O\n"
            "  Abrir arquivo  =  Open file  \n"
        )
        self.assertEqual(lang.code, "en")
        self.assertEqual(lang.name, "English")
        self.assertEqual(dict(lang.texts), {"letra Abrir arquivo": "O", "Abrir arquivo": "Open file"})
        self.assertEqual(lang.problems, ())

    def test_empty_translation_is_left_out_without_problem(self):
        lang = parse_lang(HEADER + "Configurações salvas.=\n")
        self.assertEqual(dict(lang.texts), {})
        self.assertEqual(lang.problems, ())

    def test_splits_on_first_equal_sign(self):
        lang = parse_lang(HEADER + "Valor=a=b\n")
        self.assertEqual(lang.texts["Valor"], "a=b")

    def test_escapes(self):
        lang = parse_lang(HEADER + "a\\=b=c\\nd\nbarra \\\\=back \\\\ slash\n")
        self.assertEqual(lang.texts["a=b"], "c\nd")
        self.assertEqual(lang.texts["barra \\"], "back \\ slash")

    def test_windows_line_endings(self):
        lang = parse_lang("@codigo=en\r\nSair=Exit\r\n")
        self.assertEqual(lang.code, "en")
        self.assertEqual(lang.texts["Sair"], "Exit")

    def test_invalid_lines_are_ignored_alone(self):
        text = (HEADER
                + "sem sinal de igual\n"
                + "=sem original\n"
                + "barra \\x inválida=x\n"
                + "Sair=Exit\n")
        lang = parse_lang(text)
        self.assertEqual(dict(lang.texts), {"Sair": "Exit"})
        self.assertEqual(reasons(text), [
            (3, "linha sem sinal de igual"),
            (4, "frase original vazia"),
            (5, "barra invertida inválida"),
        ])

    def test_long_line_is_ignored(self):
        text = HEADER + "a=" + "b" * MAX_LINE_CHARS + "\nSair=Exit\n"
        lang = parse_lang(text)
        self.assertEqual(dict(lang.texts), {"Sair": "Exit"})
        self.assertEqual(reasons(text), [(3, "linha longa demais")])

    def test_first_repeated_original_wins(self):
        text = HEADER + "Sair=Exit\nSair=Quit\n"
        self.assertEqual(parse_lang(text).texts["Sair"], "Exit")
        self.assertEqual(reasons(text), [(4, "frase original repetida")])

    def test_metadata_problems(self):
        text = "@codigo=en\n@codigo=es\n@nome=\n@outro=x\n"
        lang = parse_lang(text)
        self.assertEqual(lang.code, "en")
        self.assertIsNone(lang.name)
        self.assertEqual(reasons(text), [
            (2, "informação repetida"),
            (3, "informação vazia"),
            (4, "informação desconhecida"),
        ])

    def test_translation_with_different_placeholders_is_ignored(self):
        text = (HEADER
                + "Erro na opção {opção}.=Error in option {opção}.\n"
                + "Arquivo {nome}.=File.\n"
                + "Tempo {n}.=Time {n} {m}.\n"
                + "Valor {v}.=Value {v.__class__}.\n"
                + "Total {t}.=Total {t:>999999999}.\n"
                + "Chave {x}.=Key {x.\n")
        lang = parse_lang(text)
        self.assertEqual(dict(lang.texts), {"Erro na opção {opção}.": "Error in option {opção}."})
        self.assertEqual([line for line, _reason in reasons(text)], [4, 5, 6, 7, 8])

    def test_placeholders_may_change_order(self):
        self.assertIsNone(placeholder_problem("{a} de {b}", "{b} of {a}"))

    def test_original_with_invalid_braces(self):
        self.assertEqual(placeholder_problem("chave {", "key {"), "chaves inválidas na frase original")


class ReadLangTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "en.lang"

    def test_reads_utf8_with_bom(self):
        self.path.write_bytes("﻿@codigo=en\nConfigurações=Settings\n".encode("utf-8"))
        lang = read_lang(self.path)
        self.assertEqual(lang.code, "en")
        self.assertEqual(lang.texts["Configurações"], "Settings")

    def test_rejects_other_encodings(self):
        self.path.write_bytes("@codigo=en\nConfigurações=Settings\n".encode("cp1252"))
        with self.assertRaises(LangFileError):
            read_lang(self.path)

    def test_rejects_large_file(self):
        self.path.write_bytes(b"#" * (MAX_FILE_BYTES + 1))
        with self.assertRaises(LangFileError):
            read_lang(self.path)

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            read_lang(self.path)


if __name__ == "__main__":
    unittest.main()
