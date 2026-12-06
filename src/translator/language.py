import ctypes
import logging
import os
from collections.abc import Callable
from pathlib import Path

from src.translator.catalog import LangFile, LangFileError, read_lang

SYSTEM = "system"
PORTUGUESE = "pt"
ENGLISH = "en"
SPANISH = "es"
LANGUAGES = (SYSTEM, PORTUGUESE, ENGLISH, SPANISH)
TRANSLATED = (ENGLISH, SPANISH)
LANGUAGE_NAMES = {PORTUGUESE: "Português", ENGLISH: "English", SPANISH: "Español"}
LEGACY_LANGUAGES = {"Português": SYSTEM, "inglês": ENGLISH, "espanhol": SPANISH}
WINDOWS_LANGUAGES = {0x16: PORTUGUESE, 0x09: ENGLISH, 0x0A: SPANISH}
PRIMARY_LANGUAGE_MASK = 0x3FF
LANG_SUFFIX = ".lang"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROGRAM_LANG_FOLDER = PROJECT_ROOT / "lang"

logger = logging.getLogger(__name__)


def N_(text: str) -> str:
    return text


SYSTEM_NAME = N_("Padrão do sistema")


def user_lang_folder() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Sound Mine" / "lang" if base else None


def windows_ui_language() -> int:
    return ctypes.windll.kernel32.GetUserDefaultUILanguage()


def windows_language(read_language: Callable[[], int] = windows_ui_language) -> str:
    try:
        language_id = read_language()
    except (AttributeError, OSError, ValueError):
        logger.warning("Não foi possível ler o idioma de exibição do Windows.")
        return PORTUGUESE
    if not isinstance(language_id, int):
        return PORTUGUESE
    return WINDOWS_LANGUAGES.get(language_id & PRIMARY_LANGUAGE_MASK, PORTUGUESE)


def resolve_language(choice: str, detect: Callable[[], str] = windows_language) -> str:
    if choice == SYSTEM:
        return detect()
    if choice in LANGUAGE_NAMES:
        return choice
    return PORTUGUESE


def language_files(code: str, program_folder: Path = PROGRAM_LANG_FOLDER,
                   user_folder: Path | None = None) -> list[tuple[str, Path]]:
    files = [("programa", program_folder / f"{code}{LANG_SUFFIX}")]
    if user_folder is not None:
        files.append(("instalada", user_folder / f"{code}{LANG_SUFFIX}"))
    return files


def load_texts(code: str, program_folder: Path = PROGRAM_LANG_FOLDER,
               user_folder: Path | None = None) -> dict[str, str]:
    return _load_texts(code, program_folder, user_folder)[0]


def _load_texts(code: str, program_folder: Path, user_folder: Path | None) -> tuple[dict[str, str], bool]:
    if code not in TRANSLATED:
        return {}, False
    texts: dict[str, str] = {}
    failed = False
    for source, path in language_files(code, program_folder, user_folder):
        lang, ok = _read(code, source, path)
        failed = failed or not ok
        if lang is not None:
            texts.update(lang.texts)
    return texts, failed


def files_signature(paths: list[Path]) -> tuple:
    signature = []
    for path in paths:
        try:
            info = path.stat()
        except OSError:
            signature.append(None)
        else:
            signature.append((info.st_mtime_ns, info.st_size))
    return tuple(signature)


def _read(code: str, source: str, path: Path) -> tuple[LangFile | None, bool]:
    try:
        lang = read_lang(path)
    except FileNotFoundError:
        if source == "programa":
            logger.warning("Tradução %s do programa não encontrada.", code)
        return None, True
    except LangFileError as error:
        logger.warning("Tradução %s (%s) ignorada: %s.", code, source, error)
        return None, False
    except OSError as error:
        logger.warning("Não foi possível ler a tradução %s (%s) (%s, errno %s).",
                       code, source, type(error).__name__, error.errno)
        return None, False
    if lang.code != code:
        logger.warning("Tradução %s (%s) ignorada: o código do idioma no arquivo não confere.", code, source)
        return None, False
    for problem in lang.problems:
        logger.warning("Tradução %s (%s), linha %s ignorada: %s.", code, source, problem.line, problem.reason)
    return lang, True


class Translator:
    def __init__(self, program_folder: Path = PROGRAM_LANG_FOLDER,
                 user_folder: Callable[[], Path | None] = user_lang_folder,
                 detect: Callable[[], str] = windows_language) -> None:
        self._program_folder = program_folder
        self._user_folder = user_folder
        self._detect = detect
        self._code = PORTUGUESE
        self._texts: dict[str, str] = {}
        self._signature: tuple = ()

    @property
    def code(self) -> str:
        return self._code

    def set_language(self, choice: str) -> str:
        code = resolve_language(choice, self._detect)
        paths = self._paths(code)
        self._texts = _load_texts(code, self._program_folder, self._user_folder())[0]
        self._code = code
        self._signature = files_signature(paths)
        return code

    def reload_if_changed(self) -> bool:
        if self._code not in TRANSLATED:
            return False
        paths = self._paths(self._code)
        signature = files_signature(paths)
        if signature == self._signature:
            return False
        self._signature = signature
        texts, failed = _load_texts(self._code, self._program_folder, self._user_folder())
        if failed:
            logger.warning("Tradução %s alterada com erro; mantida a tradução anterior.", self._code)
            return False
        self._texts = texts
        return True

    def _paths(self, code: str) -> list[Path]:
        return [path for _source, path in language_files(code, self._program_folder, self._user_folder())]

    def translate(self, text: str) -> str:
        return self._texts.get(text, text)

    def lookup(self, text: str) -> str | None:
        return self._texts.get(text)

    def format(self, text: str, **values: object) -> str:
        try:
            return self.translate(text).format(**values)
        except (KeyError, IndexError, ValueError, AttributeError, TypeError):
            logger.warning("Falha ao montar uma frase traduzida; usado o original.")
            return text.format(**values)


translator = Translator()


def set_language(choice: str) -> str:
    return translator.set_language(choice)


def current_language() -> str:
    return translator.code


def reload_if_changed() -> bool:
    return translator.reload_if_changed()


def _(text: str) -> str:
    return translator.translate(text)


def formatted(text: str, **values: object) -> str:
    return translator.format(text, **values)


def translation_of(text: str) -> str | None:
    return translator.lookup(text)


def language_text(code: str) -> str:
    if code == SYSTEM:
        return _(SYSTEM_NAME)
    return LANGUAGE_NAMES.get(code, code)
