import re
import sys
from dataclasses import dataclass
from pathlib import Path

from src.models.errors import SoundMineError
from src.translator.language import ENGLISH, N_, PORTUGUESE, PROJECT_ROOT, SPANISH

CHANGELOG_FILES = {
    PORTUGUESE: "changelog.txt",
    ENGLISH: "changes_en.txt",
    SPANISH: "changelogES.txt",
}
SOURCE_FOLDER = PROJECT_ROOT / "documentação"
PACKAGE_FOLDER_NAME = "docs"
MAX_CHANGELOG_BYTES = 1024 * 1024
VERSION_LINE = re.compile(r"V (\d+\.\d+\.\d+)")
MISSING_TEXT = N_("O arquivo com as mudanças do programa não foi encontrado na pasta do Sound Mine.")
UNREADABLE_TEXT = N_("Não foi possível ler o arquivo com as mudanças do programa.")
INVALID_TEXT = N_("O arquivo com as mudanças do programa não é válido.")


class ChangelogError(SoundMineError):
    pass


@dataclass(frozen=True)
class VersionChanges:
    version: str
    text: str


def changelog_folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / PACKAGE_FOLDER_NAME
    return SOURCE_FOLDER


def parse_changelog(text: str) -> tuple[VersionChanges, ...]:
    blocks: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        match = VERSION_LINE.fullmatch(line.strip())
        if match:
            blocks.append((match.group(1), []))
        elif blocks:
            blocks[-1][1].append(line.rstrip())
    changes = (VersionChanges(version, "\n".join(lines).strip()) for version, lines in blocks)
    return tuple(change for change in changes if change.text)


def read_changelog(language: str, folder: Path | None = None) -> tuple[VersionChanges, ...]:
    folder = folder or changelog_folder()
    name = CHANGELOG_FILES.get(language, CHANGELOG_FILES[PORTUGUESE])
    try:
        return _read(folder / name)
    except ChangelogError:
        if name == CHANGELOG_FILES[PORTUGUESE]:
            raise
    return _read(folder / CHANGELOG_FILES[PORTUGUESE])


def _read(path: Path) -> tuple[VersionChanges, ...]:
    try:
        with path.open("rb") as file:
            raw = file.read(MAX_CHANGELOG_BYTES + 1)
    except FileNotFoundError as error:
        raise ChangelogError(MISSING_TEXT) from error
    except OSError as error:
        raise ChangelogError(UNREADABLE_TEXT) from error
    if len(raw) > MAX_CHANGELOG_BYTES:
        raise ChangelogError(INVALID_TEXT)
    try:
        changes = parse_changelog(raw.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise ChangelogError(INVALID_TEXT) from error
    if not changes:
        raise ChangelogError(INVALID_TEXT)
    return changes
