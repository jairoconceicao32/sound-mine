import json
from dataclasses import dataclass
from pathlib import Path

from src.translator.catalog import (
    CATALOG_NAME,
    Catalog,
    LangFileError,
    catalog_text,
    parse_catalog,
    read_text,
)
from src.translator.language import PROGRAM_LANG_FOLDER, PROJECT_ROOT
from src.translator.sync import SOURCE_FOLDER, Extraction, extract

PHRASES_NAME = "frases.json"
PROGRAM_PHRASES = PROGRAM_LANG_FOLDER / PHRASES_NAME


class PhraseListError(Exception):
    pass


@dataclass
class PhraseList:
    catalog: Catalog
    extraction: Extraction


def collect_text(source_folder: Path = SOURCE_FOLDER, lang_folder: Path = PROGRAM_LANG_FOLDER,
                 root: Path = PROJECT_ROOT) -> str:
    extraction = extract(source_folder, root)
    if extraction.errors:
        raise PhraseListError(extraction.errors[0])
    try:
        catalog = parse_catalog(read_text(lang_folder / CATALOG_NAME))
    except (LangFileError, OSError) as error:
        raise PhraseListError(f"catálogo não lido ({type(error).__name__})") from error
    if set(catalog.texts()) != {phrase.text for phrase in extraction.phrases}:
        raise PhraseListError("o catálogo está diferente do código; sincronize as frases com python tradutor.py")
    data = {"catalogo": catalog_text(catalog), "letras": extraction.letters, "menus": extraction.menus}
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def read_phrases(path: Path = PROGRAM_PHRASES) -> PhraseList:
    try:
        data = json.loads(read_text(path))
        catalog = parse_catalog(data["catalogo"])
        extraction = Extraction(letters=dict(data["letras"]), menus=[list(menu) for menu in data["menus"]])
    except (LangFileError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise PhraseListError(f"lista de frases não lida ({type(error).__name__})") from error
    if not catalog.texts():
        raise PhraseListError("lista de frases vazia")
    return PhraseList(catalog, extraction)
