from dataclasses import dataclass
from pathlib import Path

from src.translator.catalog import (
    CATALOG_NAME,
    CODE_KEY,
    LETTER_PREFIX,
    MAX_LINE_CHARS,
    NAME_KEY,
    Catalog,
    CatalogPhrase,
    CatalogSection,
    LangFileError,
    escape,
    lang_text,
    parse_catalog,
    placeholder_problem,
    read_pairs,
    read_text,
    write_text,
)
from src.translator.language import LANGUAGE_NAMES, PROGRAM_LANG_FOLDER, TRANSLATED


class SessionError(Exception):
    pass


@dataclass(frozen=True)
class Check:
    error: str | None = None
    warning: str | None = None


def load_catalog(lang_folder: Path = PROGRAM_LANG_FOLDER) -> Catalog:
    try:
        return parse_catalog(read_text(lang_folder / CATALOG_NAME))
    except FileNotFoundError:
        raise SessionError("O catálogo de frases não foi encontrado. "
                           "Use a opção Sincronizar frases com o programa.") from None
    except LangFileError as error:
        raise SessionError(f"O catálogo de frases não pôde ser lido: {error}.") from None
    except OSError:
        raise SessionError("O catálogo de frases não pôde ser lido.") from None


class TranslationSession:
    def __init__(self, code: str, catalog: Catalog, lang_folder: Path = PROGRAM_LANG_FOLDER,
                 menus: list[list[str]] | None = None, letters: dict[str, str] | None = None) -> None:
        if code not in TRANSLATED:
            raise SessionError(f"Idioma sem tradução: {code}.")
        self.code = code
        self.catalog = catalog
        self.path = lang_folder / f"{code}.lang"
        self._menus = menus or []
        self._letters = letters or {}
        self.name = LANGUAGE_NAMES[code]
        self._translations: dict[str, str] = {}
        self._load()

    @property
    def file_name(self) -> str:
        return self.path.name

    def _load(self) -> None:
        try:
            raw = read_pairs(read_text(self.path))
        except FileNotFoundError:
            return
        except LangFileError as error:
            raise SessionError(f"O arquivo {self.file_name} não pôde ser lido: {error}.") from None
        except OSError:
            raise SessionError(f"O arquivo {self.file_name} não pôde ser lido.") from None
        if raw.problems:
            problem = raw.problems[0]
            raise SessionError(f"O arquivo {self.file_name} tem um erro na linha {problem.line}: "
                               f"{problem.reason}. Corrija no Bloco de Notas antes de continuar.")
        code = raw.metadata.get(CODE_KEY)
        if code is not None and code != self.code:
            raise SessionError(f"O arquivo {self.file_name} é de outro idioma ({code}).")
        self.name = raw.metadata.get(NAME_KEY) or self.name
        self._translations = dict(raw.pairs)

    def sections(self) -> list[CatalogSection]:
        return [section for section in self.catalog.sections if section.phrases]

    def all_phrases(self) -> list[CatalogPhrase]:
        return [phrase for section in self.sections() for phrase in section.phrases]

    def pending_phrases(self) -> list[CatalogPhrase]:
        return [phrase for phrase in self.all_phrases() if not self.translation(phrase.text)]

    def pending_count(self, phrases: list[CatalogPhrase] | None = None) -> int:
        phrases = self.all_phrases() if phrases is None else phrases
        return sum(1 for phrase in phrases if not self.translation(phrase.text))

    def translation(self, text: str) -> str:
        return self._translations.get(text, "")

    def check(self, text: str, translation: str) -> Check:
        if not translation:
            return Check()
        if len(escape(text)) + 1 + len(escape(translation, False)) > MAX_LINE_CHARS:
            return Check(error="A tradução é longa demais.")
        if text.startswith(LETTER_PREFIX):
            label = text[len(LETTER_PREFIX):]
            if len(translation) != 1 or not translation.isalnum():
                return Check(error="A letra de atalho precisa ser uma única letra ou número.")
            other = self._letter_conflict(label, translation.upper())
            if other is not None:
                return Check(warning=f"A letra {translation.upper()} já é usada na opção {other} "
                                     "deste menu. Salvar assim mesmo?")
        problem = placeholder_problem(text, translation)
        if problem is not None:
            return Check(warning="A tradução está com marcadores entre chaves diferentes do original. "
                                 "Salvar assim mesmo?")
        return Check()

    def save(self, text: str, translation: str) -> bool:
        if translation == self.translation(text):
            return False
        updated = dict(self._translations)
        updated[text] = translation
        try:
            write_text(self.path, lang_text(self.catalog, self.code, self.name, updated))
        except OSError:
            raise SessionError(f"Não foi possível gravar o arquivo {self.file_name}.") from None
        self._translations = updated
        return True

    def _letter_conflict(self, label: str, letter: str) -> str | None:
        for labels in self._menus:
            if label not in labels:
                continue
            for other in labels:
                if other == label:
                    continue
                other_letter = self.translation(f"{LETTER_PREFIX}{other}") or self._letters.get(other, "")
                if other_letter.upper() == letter:
                    return other
        return None
