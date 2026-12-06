import os
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter

MAX_FILE_BYTES = 512 * 1024
MAX_LINE_CHARS = 2000
CODE_KEY = "@codigo"
NAME_KEY = "@nome"
ESCAPES = {"=": "=", "n": "\n", "\\": "\\"}
CATALOG_NAME = "catalogo.txt"
LETTER_PREFIX = "letra "
NEW_SECTION = "Novas frases"
OUT_SECTION = "Fora do catálogo"
CATALOG_HEADER = (
    "# Sound Mine - catálogo de frases (idioma original: português)",
    "#",
    "# Este arquivo lista todas as frases do programa, agrupadas por tela.",
    "# Ele é atualizado pela sincronização: python -m src.translator.sync",
    "# - [Seção] agrupa as frases.",
    "# - ## logo abaixo da seção é uma nota da seção inteira.",
    "# - # antes de uma frase é a dica dessa frase para o tradutor.",
    f"# - [{NEW_SECTION}] recebe frases de arquivos sem seção definida; mova cada uma para a seção certa.",
)
LANG_HEADER = (
    "# Sound Mine - tradução para {name}",
    "#",
    "# Formato: frase original em português=tradução",
    "# - Traduza só o que vem depois do sinal de igual.",
    "# - Não altere a frase antes do sinal de igual: é por ela que o programa encontra a tradução.",
    "# - Não altere o que está entre chaves, como {{opção}}. A ordem pode mudar.",
    "# - Linhas que começam com \"letra\" são letras de atalho: use uma única letra,",
    "#   diferente das outras opções do mesmo menu.",
    "# - Tradução vazia significa ainda não traduzida: o programa fala em português.",
)


class LangFileError(Exception):
    pass


@dataclass(frozen=True)
class LangProblem:
    line: int
    reason: str


@dataclass(frozen=True)
class LangFile:
    code: str | None
    name: str | None
    texts: Mapping[str, str]
    problems: tuple[LangProblem, ...]


@dataclass(frozen=True)
class LangPairs:
    metadata: Mapping[str, str]
    pairs: Mapping[str, str]
    problems: tuple[LangProblem, ...]


@dataclass
class CatalogPhrase:
    text: str
    hint: str = ""


@dataclass
class CatalogSection:
    title: str
    notes: list[str] = field(default_factory=list)
    phrases: list[CatalogPhrase] = field(default_factory=list)


@dataclass
class Catalog:
    sections: list[CatalogSection] = field(default_factory=list)

    def texts(self) -> list[str]:
        return [phrase.text for section in self.sections for phrase in section.phrases]

    def section(self, title: str) -> CatalogSection:
        for section in self.sections:
            if section.title == title:
                return section
        section = CatalogSection(title)
        position = len(self.sections)
        for index, existing in enumerate(self.sections):
            if existing.title == NEW_SECTION:
                position = index
        self.sections.insert(position, section)
        return section


class _InvalidLine(Exception):
    pass


def read_text(path: Path) -> str:
    with path.open("rb") as file:
        raw = file.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise LangFileError("arquivo grande demais")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise LangFileError("codificação diferente de UTF-8") from None


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=".sound_mine_", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def read_lang(path: Path) -> LangFile:
    return parse_lang(read_text(path))


def parse_lang(text: str) -> LangFile:
    metadata: dict[str, str] = {}
    texts: dict[str, str] = {}
    seen: set[str] = set()
    problems: list[LangProblem] = []
    for number, original, translation in _pairs(text, problems):
        if original.startswith("@"):
            reason = _add_metadata(metadata, original, translation)
            if reason:
                problems.append(LangProblem(number, reason))
            continue
        if original in seen:
            problems.append(LangProblem(number, "frase original repetida"))
            continue
        seen.add(original)
        if not translation:
            continue
        reason = placeholder_problem(original, translation)
        if reason:
            problems.append(LangProblem(number, reason))
            continue
        texts[original] = translation
    problems.sort(key=lambda problem: problem.line)
    return LangFile(metadata.get(CODE_KEY), metadata.get(NAME_KEY), texts, tuple(problems))


def read_pairs(text: str) -> LangPairs:
    problems: list[LangProblem] = []
    metadata: dict[str, str] = {}
    pairs: dict[str, str] = {}
    for _number, original, translation in _pairs(text, problems):
        target = metadata if original.startswith("@") else pairs
        target.setdefault(original, translation)
    return LangPairs(metadata, pairs, tuple(problems))


def placeholder_problem(original: str, translation: str) -> str | None:
    try:
        expected = placeholders(original)
    except ValueError:
        return "chaves inválidas na frase original"
    try:
        found = placeholders(translation)
    except ValueError:
        return "chaves inválidas na tradução"
    if found != expected:
        return "marcadores diferentes do original"
    return None


def placeholders(text: str) -> list[tuple[str, str, str]]:
    found = []
    for _literal, name, spec, conversion in Formatter().parse(text):
        if name is not None:
            found.append((name, spec or "", conversion or ""))
    return sorted(found)


def parse_catalog(text: str) -> Catalog:
    catalog = Catalog()
    current: CatalogSection | None = None
    hint = ""
    for line in text.split("\n"):
        stripped = line.removesuffix("\r").strip()
        if not stripped:
            hint = ""
            continue
        if _is_section(stripped):
            current = catalog.section(stripped[1:-1])
            hint = ""
            continue
        if current is None:
            continue
        if stripped.startswith("##"):
            current.notes.append(stripped[2:].strip())
            continue
        if stripped.startswith("#"):
            part = stripped[1:].strip()
            hint = f"{hint} {part}" if hint else part
            continue
        try:
            phrase = _unescape(stripped)
        except _InvalidLine:
            continue
        if phrase not in catalog.texts():
            current.phrases.append(CatalogPhrase(phrase, hint))
        hint = ""
    return catalog


def catalog_text(catalog: Catalog) -> str:
    lines = list(CATALOG_HEADER)
    for section in catalog.sections:
        if not section.phrases:
            continue
        lines.append("")
        lines.append(f"[{section.title}]")
        lines.extend(f"## {note}" for note in section.notes)
        for phrase in section.phrases:
            if phrase.hint:
                lines.append(f"# {phrase.hint}")
            lines.append(escape(phrase.text, False))
    return "\n".join(lines) + "\n"


def lang_text(catalog: Catalog, code: str, name: str, translations: Mapping[str, str]) -> str:
    lines = [line.format(name=name) for line in LANG_HEADER]
    lines.append("")
    lines.append(f"{CODE_KEY}={code}")
    lines.append(f"{NAME_KEY}={name}")
    used: set[str] = set()
    for section in catalog.sections:
        if not section.phrases:
            continue
        lines.append("")
        lines.append(f"[{section.title}]")
        lines.extend(f"# {note}" for note in section.notes)
        for phrase in section.phrases:
            if phrase.hint:
                lines.append(f"# {phrase.hint}")
            lines.append(_pair_line(phrase.text, translations.get(phrase.text, "")))
            used.add(phrase.text)
    leftovers = out_of_catalog(translations, used)
    if leftovers:
        lines.append("")
        lines.append(f"[{OUT_SECTION}]")
        lines.append("# Traduções de frases que não estão mais no programa. Podem ser apagadas.")
        lines.extend(_pair_line(original, translations[original]) for original in leftovers)
    return "\n".join(lines) + "\n"


def out_of_catalog(translations: Mapping[str, str], catalog_texts: Iterable[str]) -> list[str]:
    known = set(catalog_texts)
    return [original for original, translation in translations.items()
            if original not in known and translation]


def escape(text: str, equal_sign: bool = True) -> str:
    text = text.replace("\\", "\\\\").replace("\n", "\\n")
    return text.replace("=", "\\=") if equal_sign else text


def _pair_line(original: str, translation: str) -> str:
    return f"{escape(original)}={escape(translation, False)}"


def _pairs(text: str, problems: list[LangProblem]) -> list[tuple[int, str, str]]:
    found = []
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.removesuffix("\r")
        if len(line) > MAX_LINE_CHARS:
            problems.append(LangProblem(number, "linha longa demais"))
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or _is_section(stripped):
            continue
        try:
            original, translation = _split(stripped)
        except _InvalidLine as error:
            problems.append(LangProblem(number, str(error)))
            continue
        found.append((number, original, translation))
    return found


def _is_section(line: str) -> bool:
    return len(line) > 2 and line.startswith("[") and line.endswith("]")


def _split(line: str) -> tuple[str, str]:
    index = 0
    while index < len(line):
        char = line[index]
        if char == "\\":
            index += 2
            continue
        if char == "=":
            original = _unescape(line[:index].strip())
            if not original:
                raise _InvalidLine("frase original vazia")
            return original, _unescape(line[index + 1:].strip())
        index += 1
    raise _InvalidLine("linha sem sinal de igual")


def _unescape(text: str) -> str:
    result = []
    index = 0
    while index < len(text):
        char = text[index]
        if char != "\\":
            result.append(char)
            index += 1
            continue
        following = text[index + 1:index + 2]
        if following not in ESCAPES:
            raise _InvalidLine("barra invertida inválida")
        result.append(ESCAPES[following])
        index += 2
    return "".join(result)


def _add_metadata(metadata: dict[str, str], key: str, value: str) -> str | None:
    if key not in (CODE_KEY, NAME_KEY):
        return "informação desconhecida"
    if key in metadata:
        return "informação repetida"
    if not value:
        return "informação vazia"
    metadata[key] = value
    return None
