import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from src.models.update_check import (
    ASSET_PATTERN,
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
INSTALL_LOG_NAME = "instalacao.log"
UNINSTALLER_NAME = "unins000.exe"
MAX_MARKER_BYTES = 4096
ERROR_ELEVATION_REQUIRED = 740
INSTALLER_ARGS = ("/SILENT", "/SP-", "/SUPPRESSMSGBOXES", "/NORESTART", "/ATUALIZACAO=1")


class InstallKind(Enum):
    INSTALLED = "instalado"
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

    @property
    def portable(self) -> bool:
        return PORTABLE_PATTERN.fullmatch(self.file.name) is not None


def install_kind(frozen: bool | None = None, program_folder: Path | None = None) -> InstallKind:
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if not frozen:
        return InstallKind.SOURCE
    folder = program_folder if program_folder is not None else current_program_folder()
    return InstallKind.INSTALLED if (folder / UNINSTALLER_NAME).is_file() else InstallKind.PORTABLE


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
            or not (ASSET_PATTERN.fullmatch(name) or PORTABLE_PATTERN.fullmatch(name))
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


def installer_arguments(folder: Path) -> list[str]:
    return [*INSTALLER_ARGS, f"/LOG={folder / INSTALL_LOG_NAME}"]


def launch(installer: Path, popen: Callable = subprocess.Popen,
           startfile: Callable | None = getattr(os, "startfile", None)) -> None:
    arguments = installer_arguments(installer.parent)
    try:
        popen([str(installer), *arguments], close_fds=True)
        return
    except OSError as error:
        if getattr(error, "winerror", None) != ERROR_ELEVATION_REQUIRED or startfile is None:
            raise UpdateInstallError(type(error).__name__) from error
    try:
        startfile(str(installer), "open", subprocess.list2cmdline(arguments))
    except OSError as error:
        raise UpdateInstallError(type(error).__name__) from error
