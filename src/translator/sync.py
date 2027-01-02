import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path

from src.translator.catalog import (
    CATALOG_NAME,
    LETTER_PREFIX,
    NEW_SECTION,
    Catalog,
    CatalogPhrase,
    LangFileError,
    catalog_text,
    lang_text,
    out_of_catalog,
    parse_catalog,
    placeholder_problem,
    read_pairs,
    read_text,
    write_text,
)
from src.translator.language import LANGUAGE_NAMES, PROGRAM_LANG_FOLDER, PROJECT_ROOT, TRANSLATED

SOURCE_FOLDER = PROJECT_ROOT / "src"
MARKERS = ("_", "N_", "formatted")
FILE_SECTIONS = {
    "src/controllers/main_menu.py": "Menu principal",
    "src/controllers/changes_menu.py": "Mudanças recentes",
    "src/models/changelog.py": "Mudanças recentes",
    "src/controllers/updates.py": "Atualizações",
    "src/view/notes_screen.py": "Atualizações",
    "src/controllers/settings.py": "Configurações",
    "src/models/settings.py": "Configurações",
    "src/models/settings_store.py": "Configurações",
    "src/view/settings_screen.py": "Configurações",
    "src/translator/language.py": "Configurações",
    "src/controllers/editor_menu.py": "Menu de edição",
    "src/controllers/editor_exit.py": "Menu de edição",
    "src/view/editor_screen.py": "Menu de edição",
    "src/view/save_screen.py": "Menu de edição",
    "src/models/save_feedback.py": "Menu de edição",
    "src/view/file_dialog.py": "Menu de edição",
    "src/view/menu_screen.py": "Ajuda e confirmações",
    "src/view/list_screen.py": "Ajuda e confirmações",
    "src/view/confirm_screen.py": "Ajuda e confirmações",
    "src/controllers/confirmation.py": "Ajuda e confirmações",
    "src/controllers/background_form.py": "Fundo sonoro",
    "src/controllers/effects_menu.py": "Efeitos",
    "src/controllers/effect_form.py": "Efeitos",
    "src/controllers/effect_preview.py": "Efeitos",
    "src/view/preview_screen.py": "Efeitos",
    "src/models/effects/fade.py": "Efeitos",
    "src/models/effects/echo.py": "Efeitos",
    "src/models/effects/reverb.py": "Efeitos",
    "src/models/effects/equalizer.py": "Efeitos",
    "src/models/effects/errors.py": "Efeitos",
    "src/models/effects/volume.py": "Efeitos",
    "src/models/errors.py": "Mensagens de erro",
    "src/models/audio_edit.py": "Mensagens de erro",
    "src/models/audio_player.py": "Mensagens de erro",
    "src/models/audio_save.py": "Mensagens de erro",
    "src/controllers/translations.py": "Configurações",
    "src/translator/install.py": "Configurações",
    "src/view/player_screen.py": "Mini player",
    "src/view/playback.py": "Mini player",
    "src/models/audio_output.py": "Mini player",
    "src/models/screen_manager.py": "Ajuda e confirmações",
}


@dataclass(frozen=True)
class FoundPhrase:
    text: str
    file: str
    line: int
    hint: str = ""


@dataclass
class Extraction:
    phrases: list[FoundPhrase] = field(default_factory=list)
    letters: dict[str, str] = field(default_factory=dict)
    menus: list[list[str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def add(self, phrase: FoundPhrase) -> None:
        if all(found.text != phrase.text for found in self.phrases):
            self.phrases.append(phrase)


@dataclass
class LanguageReport:
    code: str
    updated: bool = True
    pending: int = 0
    out: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class SyncReport:
    added: int = 0
    removed: int = 0
    errors: list[str] = field(default_factory=list)
    languages: list[LanguageReport] = field(default_factory=list)


def letter_phrase(label: str) -> str:
    return f"{LETTER_PREFIX}{label}"


def extract(source_folder: Path = SOURCE_FOLDER, root: Path = PROJECT_ROOT) -> Extraction:
    extraction = Extraction()
    for path in sorted(source_folder.rglob("*.py")):
        name = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=name)
        except (SyntaxError, UnicodeDecodeError, OSError) as error:
            extraction.errors.append(f"{name}: não foi possível ler o arquivo ({type(error).__name__}).")
            continue
        _Collector(name, extraction).visit(tree)
    return extraction


class _Collector(ast.NodeVisitor):
    def __init__(self, file: str, extraction: Extraction) -> None:
        self._file = file
        self._extraction = extraction

    def visit_Call(self, node: ast.Call) -> None:
        name = _call_name(node)
        if name in MARKERS:
            self._marker(node)
        elif name == "MenuItem":
            self._menu_item(node)
        elif name == "EffectSpec":
            self._effect(node)
        self.generic_visit(node)

    def _marker(self, node: ast.Call) -> None:
        if not node.args:
            return
        argument = node.args[0]
        if isinstance(argument, ast.JoinedStr):
            self._extraction.errors.append(
                f"{self._file}, linha {node.lineno}: f-string marcada para tradução; use marcadores {{nome}}.")
        elif isinstance(argument, ast.Constant) and isinstance(argument.value, str) and argument.value:
            self._extraction.add(FoundPhrase(argument.value, self._file, node.lineno))

    def visit_Tuple(self, node: ast.Tuple) -> None:
        if len(node.elts) >= 2:
            self._letter(node.elts[0], node.elts[1], node.lineno)
        self._group(node.elts)
        self.generic_visit(node)

    def visit_List(self, node: ast.List) -> None:
        self._group(node.elts)
        self.generic_visit(node)

    def _group(self, elements: list[ast.expr]) -> None:
        labels = [label for label in map(_option_label, elements) if label is not None]
        if len(labels) >= 2:
            self._extraction.menus.append(labels)

    def _menu_item(self, node: ast.Call) -> None:
        if len(node.args) >= 2:
            self._letter(node.args[0], node.args[1], node.lineno)

    def _effect(self, node: ast.Call) -> None:
        values = {keyword.arg: keyword.value for keyword in node.keywords}
        if "key" in values and "label" in values:
            self._letter(values["key"], values["label"], node.lineno)

    def _letter(self, key: ast.expr, marked: ast.expr, line: int) -> None:
        label = _marked_text(marked)
        if (label is None or not isinstance(key, ast.Constant) or not isinstance(key.value, str)
                or len(key.value) != 1):
            return
        self._extraction.letters[label] = key.value.upper()
        self._extraction.add(FoundPhrase(label, self._file, line))
        hint = (f"Letra de atalho da opção \"{label}\". "
                "Use uma única letra, diferente das outras opções do mesmo menu.")
        self._extraction.add(FoundPhrase(letter_phrase(label), self._file, line, hint))


def _option_label(node: ast.expr) -> str | None:
    if isinstance(node, ast.Call) and _call_name(node) == "MenuItem" and len(node.args) >= 2:
        key, label = node.args[0], node.args[1]
    elif isinstance(node, ast.Tuple) and len(node.elts) >= 2:
        key, label = node.elts[0], node.elts[1]
    else:
        return None
    if not isinstance(key, ast.Constant) or not isinstance(key.value, str) or len(key.value) != 1:
        return None
    return _marked_text(label)


def _call_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _marked_text(node: ast.expr) -> str | None:
    if isinstance(node, ast.Call) and _call_name(node) in MARKERS and node.args:
        argument = node.args[0]
        if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
            return argument.value
    return None


def update_catalog(catalog: Catalog, extraction: Extraction) -> tuple[int, int]:
    found = {phrase.text for phrase in extraction.phrases}
    removed = 0
    for section in catalog.sections:
        kept = [phrase for phrase in section.phrases if phrase.text in found]
        removed += len(section.phrases) - len(kept)
        section.phrases = kept
    known = set(catalog.texts())
    added = 0
    for phrase in extraction.phrases:
        if phrase.text in known:
            continue
        title = FILE_SECTIONS.get(phrase.file, NEW_SECTION)
        catalog.section(title).phrases.append(CatalogPhrase(phrase.text, phrase.hint))
        known.add(phrase.text)
        added += 1
    return added, removed


def letter_errors(extraction: Extraction, translations: dict[str, str]) -> list[str]:
    errors = []
    for label, original in extraction.letters.items():
        letter = translations.get(letter_phrase(label), "")
        if letter and (len(letter) != 1 or not letter.isalnum()):
            errors.append(f"letra de \"{label}\" precisa ser uma única letra ou número.")
    for labels in extraction.menus:
        used: dict[str, str] = {}
        for label in labels:
            letter = (translations.get(letter_phrase(label)) or extraction.letters.get(label, "")).upper()
            if letter in used:
                errors.append(f"letra {letter} repetida em \"{used[letter]}\" e \"{label}\".")
            else:
                used[letter] = label
    return errors


def synchronize(source_folder: Path = SOURCE_FOLDER, lang_folder: Path = PROGRAM_LANG_FOLDER,
                root: Path = PROJECT_ROOT) -> SyncReport:
    report = SyncReport()
    extraction = extract(source_folder, root)
    report.errors.extend(extraction.errors)
    catalog_path = lang_folder / CATALOG_NAME
    try:
        catalog = parse_catalog(read_text(catalog_path))
    except FileNotFoundError:
        catalog = Catalog()
    report.added, report.removed = update_catalog(catalog, extraction)
    _write_files(report, catalog, extraction, lang_folder)
    return report


def synchronize_with(catalog: Catalog, extraction: Extraction, lang_folder: Path) -> SyncReport:
    try:
        before = set(parse_catalog(read_text(lang_folder / CATALOG_NAME)).texts())
    except (FileNotFoundError, LangFileError):
        before = set()
    after = set(catalog.texts())
    report = SyncReport(added=len(after - before), removed=len(before - after))
    _write_files(report, catalog, extraction, lang_folder)
    return report


def _write_files(report: SyncReport, catalog: Catalog, extraction: Extraction, lang_folder: Path) -> None:
    write_text(lang_folder / CATALOG_NAME, catalog_text(catalog))
    for code in TRANSLATED:
        report.languages.append(_sync_language(catalog, extraction, lang_folder, code))


def _sync_language(catalog: Catalog, extraction: Extraction, lang_folder: Path, code: str) -> LanguageReport:
    report = LanguageReport(code)
    path = lang_folder / f"{code}.lang"
    try:
        raw = read_pairs(read_text(path))
    except FileNotFoundError:
        raw = read_pairs("")
    except (LangFileError, OSError) as error:
        report.updated = False
        report.errors.append(f"arquivo não atualizado: {error}.")
        return report
    if raw.problems:
        report.updated = False
        report.errors.extend(f"linha {problem.line}: {problem.reason}; arquivo não atualizado."
                             for problem in raw.problems)
        return report
    translations = dict(raw.pairs)
    name = raw.metadata.get("@nome") or LANGUAGE_NAMES[code]
    write_text(path, lang_text(catalog, code, name, translations))
    texts = catalog.texts()
    report.pending = sum(1 for text in texts if not translations.get(text))
    report.out = len(out_of_catalog(translations, texts))
    for text in texts:
        translation = translations.get(text, "")
        reason = placeholder_problem(text, translation) if translation else None
        if reason:
            report.errors.append(f"\"{text}\": {reason}.")
    report.errors.extend(letter_errors(extraction, translations))
    return report


def report_lines(report: SyncReport) -> list[str]:
    lines = [f"Catálogo: {report.added} frases novas, {report.removed} removidas."]
    lines.extend(f"Erro: {error}" for error in report.errors)
    for language in report.languages:
        name = LANGUAGE_NAMES[language.code]
        if language.updated:
            lines.append(f"{name}: {language.pending} sem tradução, {language.out} fora do catálogo, "
                         f"{len(language.errors)} com erro.")
        else:
            lines.append(f"{name}: não atualizado.")
        lines.extend(f"  {error}" for error in language.errors)
    return lines


def main() -> int:
    try:
        report = synchronize()
    except OSError as error:
        print(f"Não foi possível gravar os arquivos de tradução ({type(error).__name__}).")
        return 1
    print("\n".join(report_lines(report)))
    return 1 if report.errors or any(language.errors for language in report.languages) else 0


if __name__ == "__main__":
    sys.exit(main())
