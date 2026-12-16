import logging
from dataclasses import dataclass
from pathlib import Path

from src.models.errors import SoundMineError
from src.translator.catalog import LETTER_PREFIX, LangFileError, parse_lang, read_text, write_text
from src.translator.language import LANG_SUFFIX, LANGUAGE_NAMES, PORTUGUESE, TRANSLATED, N_

INVALID_FILE = N_("O arquivo escolhido não é uma tradução válida do Sound Mine.")
UNKNOWN_LANGUAGE = N_("Esta tradução é de um idioma que o Sound Mine não oferece.")
PORTUGUESE_FILE = N_("O português é o idioma original do Sound Mine e não precisa de tradução.")
HAS_ERRORS = N_("A tradução tem erros e não foi instalada.")
WRITE_FAILED = N_("Não foi possível instalar a tradução. Verifique se há espaço livre no disco.")
NOTHING_INSTALLED = N_("Não há traduções instaladas.")
RESTORE_FAILED = N_("Não foi possível restaurar as traduções originais.")

logger = logging.getLogger(__name__)


class TranslationInstallError(SoundMineError):
    pass


@dataclass(frozen=True)
class CheckedTranslation:
    code: str
    text: str

    @property
    def name(self) -> str:
        return LANGUAGE_NAMES[self.code]


def check_translation(path: Path) -> CheckedTranslation:
    try:
        text = read_text(path)
    except LangFileError as error:
        logger.warning("Tradução não instalada: %s.", error)
        raise TranslationInstallError(INVALID_FILE) from None
    except OSError as error:
        logger.warning("Não foi possível ler a tradução escolhida (%s, errno %s).", type(error).__name__, error.errno)
        raise TranslationInstallError(INVALID_FILE) from None
    return check_text(text)


def check_text(text: str) -> CheckedTranslation:
    lang = parse_lang(text)
    if lang.code is None:
        logger.warning("Tradução não instalada: arquivo sem código do idioma.")
        raise TranslationInstallError(INVALID_FILE)
    if lang.code == PORTUGUESE:
        logger.warning("Tradução não instalada: arquivo de português.")
        raise TranslationInstallError(PORTUGUESE_FILE)
    if lang.code not in TRANSLATED:
        logger.warning("Tradução não instalada: idioma não oferecido.")
        raise TranslationInstallError(UNKNOWN_LANGUAGE)
    problems = [(problem.line, problem.reason) for problem in lang.problems]
    problems.extend((None, f"letra de \"{original.removeprefix(LETTER_PREFIX)}\" não é uma única letra ou número")
                    for original, translation in lang.texts.items()
                    if original.startswith(LETTER_PREFIX) and (len(translation) != 1 or not translation.isalnum()))
    if problems:
        for line, reason in problems:
            if line is None:
                logger.warning("Tradução %s não instalada: %s.", lang.code, reason)
            else:
                logger.warning("Tradução %s não instalada, linha %s: %s.", lang.code, line, reason)
        raise TranslationInstallError(HAS_ERRORS)
    return CheckedTranslation(lang.code, text)


def installed_path(folder: Path, code: str) -> Path:
    if code not in TRANSLATED:
        raise ValueError(f"Idioma sem tradução: {code!r}.")
    return folder / f"{code}{LANG_SUFFIX}"


def is_installed(folder: Path | None, code: str) -> bool:
    return folder is not None and installed_path(folder, code).is_file()


def install(folder: Path | None, translation: CheckedTranslation) -> None:
    if folder is None:
        logger.warning("Tradução %s não instalada: pasta do usuário indisponível.", translation.code)
        raise TranslationInstallError(WRITE_FAILED)
    try:
        write_text(installed_path(folder, translation.code), translation.text)
    except OSError as error:
        logger.warning("Não foi possível gravar a tradução %s (%s, errno %s).",
                       translation.code, type(error).__name__, error.errno)
        raise TranslationInstallError(WRITE_FAILED) from None


def installed_codes(folder: Path | None) -> list[str]:
    return [code for code in TRANSLATED if is_installed(folder, code)]


def restore(folder: Path | None) -> None:
    codes = installed_codes(folder)
    if not codes:
        raise TranslationInstallError(NOTHING_INSTALLED)
    failed = False
    for code in codes:
        try:
            installed_path(folder, code).unlink(missing_ok=True)
        except OSError as error:
            failed = True
            logger.warning("Não foi possível apagar a tradução instalada %s (%s, errno %s).",
                           code, type(error).__name__, error.errno)
    if failed:
        raise TranslationInstallError(RESTORE_FAILED)
