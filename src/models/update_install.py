import json
import os
import shutil
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from src.models.update_check import (
    DIGEST_PATTERN,
    PORTABLE_PATTERN,
    Asset,
    Version,
    parse_version,
    version_text,
)

APP_FOLDER_NAME = "Sound Mine"
UPDATE_FOLDER_NAME = "atualizacao"
MARKER_NAME = "pendente.json"
MAX_MARKER_BYTES = 4096


class InstallKind(Enum):
    PORTABLE = "portatil"
    SOURCE = "codigo"


class PendingResult(Enum):
    SUCCESS = "sucesso"
    FAILED = "falhou"


class UpdateInstallError(Exception):
    pass


@dataclass(frozen=True)
class Pending:
    version: Version
    file: Path
    size: int
    sha256: str

    @property
    def version_text(self) -> str:
        return version_text(self.version)


def install_kind(frozen: bool | None = None) -> InstallKind:
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    return InstallKind.PORTABLE if frozen else InstallKind.SOURCE


def current_program_folder() -> Path:
    return Path(sys.executable).resolve().parent


def update_folder(environ=os.environ) -> Path | None:
    base = environ.get("LOCALAPPDATA")
    if not base:
        return None
    return Path(base) / APP_FOLDER_NAME / UPDATE_FOLDER_NAME


def write_pending(folder: Path, version: str, asset: Asset) -> None:
    data = {
        "versao": version,
        "arquivo": asset.name,
        "tamanho": asset.size,
        "sha256": asset.sha256,
    }
    try:
        (folder / MARKER_NAME).write_text(json.dumps(data), encoding="utf-8")
    except OSError as error:
        raise UpdateInstallError(type(error).__name__) from error


def read_pending(folder: Path | None) -> Pending | None:
    if folder is None:
        return None
    marker = folder / MARKER_NAME
    try:
        if not marker.is_file() or marker.stat().st_size > MAX_MARKER_BYTES:
            return None
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    version = parse_version(data.get("versao"))
    name = data.get("arquivo")
    size = data.get("tamanho")
    sha256 = data.get("sha256")
    if (version is None or not isinstance(name, str)
            or not PORTABLE_PATTERN.fullmatch(name)
            or type(size) is not int or size <= 0
            or not isinstance(sha256, str) or not DIGEST_PATTERN.fullmatch("sha256:" + sha256)):
        return None
    return Pending(version, folder / name, size, sha256)


def has_marker(folder: Path | None) -> bool:
    return folder is not None and (folder / MARKER_NAME).exists()


def pending_result(pending: Pending, installed: Version) -> PendingResult:
    return PendingResult.SUCCESS if installed >= pending.version else PendingResult.FAILED


def clear_folder(folder: Path | None) -> bool:
    if folder is None or not folder.exists():
        return True
    try:
        shutil.rmtree(folder)
    except OSError:
        return False
    return True
