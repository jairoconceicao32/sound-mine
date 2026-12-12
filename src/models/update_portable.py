import ctypes
import logging
import os
import shutil
import stat
import subprocess
import sys
import time
import zipfile
from collections.abc import Callable
from enum import Enum
from pathlib import Path, PurePosixPath

PROGRAM_EXE = "Sound Mine.exe"
INTERNAL = "_internal"
DOCS = "docs"
TOP_FOLDER = "Sound Mine"
STAGING_NAME = "nova_versao"
BACKUP_SUFFIX = ".antigo"
APPLY_FLAG = "--aplicar-atualizacao"
APPLY_LOG_NAME = "aplicacao.log"
MAX_FILES = 10000
MAX_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024
COPY_CHUNK_BYTES = 1024 * 1024
FREE_SPACE_MARGIN_BYTES = 50 * 1024 * 1024
EXIT_WAIT_SECONDS = 60
RENAME_ATTEMPTS = 20
RENAME_PAUSE_SECONDS = 0.5
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0

logger = logging.getLogger(__name__)


class PortableFailure(Enum):
    INVALID = "invalido"
    DISK = "disco"
    APPLY = "aplicacao"


class PortableUpdateError(Exception):
    def __init__(self, failure: PortableFailure, detail: str) -> None:
        super().__init__(f"{failure.value}: {detail}")
        self.failure = failure


def _invalid(detail: str) -> PortableUpdateError:
    return PortableUpdateError(PortableFailure.INVALID, detail)


def is_writable(folder: Path) -> bool:
    probe = folder / f".sound_mine_teste_{os.getpid()}"
    try:
        probe.write_bytes(b"")
        probe.unlink()
    except OSError:
        return False
    return True


def staging_folder(update_folder: Path) -> Path:
    return update_folder / STAGING_NAME


def _relative_name(info: zipfile.ZipInfo) -> PurePosixPath | None:
    name = info.filename.replace("\\", "/")
    if not name or name.startswith("/") or ":" in name:
        raise _invalid(f"caminho absoluto no pacote: {name!r}")
    parts = PurePosixPath(name).parts
    if any(part in ("", ".", "..") for part in parts):
        raise _invalid(f"caminho inválido no pacote: {name!r}")
    if parts[0] != TOP_FOLDER:
        raise _invalid(f"arquivo fora da pasta {TOP_FOLDER}: {name!r}")
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise _invalid(f"atalho no pacote: {name!r}")
    if len(parts) == 1:
        return None
    return PurePosixPath(*parts[1:])


def _plan(archive: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, PurePosixPath]]:
    members = archive.infolist()
    if len(members) > MAX_FILES:
        raise _invalid("arquivos demais no pacote")
    plan = []
    total = 0
    for info in members:
        relative = _relative_name(info)
        if relative is None:
            continue
        if not info.is_dir():
            total += info.file_size
            if total > MAX_UNPACKED_BYTES:
                raise _invalid("pacote grande demais")
        plan.append((info, relative))
    files = {str(relative) for info, relative in plan if not info.is_dir()}
    if PROGRAM_EXE not in files:
        raise _invalid("programa ausente no pacote")
    if not any(name.startswith(INTERNAL + "/") for name in files):
        raise _invalid("pasta _internal ausente no pacote")
    return plan


def extract(package: Path, staging: Path, report: Callable[[float], None]) -> None:
    try:
        archive = zipfile.ZipFile(package)
    except (OSError, zipfile.BadZipFile) as error:
        raise _invalid(type(error).__name__) from error
    with archive:
        plan = _plan(archive)
        total = sum(info.file_size for info, relative in plan if not info.is_dir()) or 1
        try:
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(parents=True)
            free = shutil.disk_usage(staging).free
        except OSError as error:
            raise PortableUpdateError(PortableFailure.DISK, type(error).__name__) from error
        if free < total + FREE_SPACE_MARGIN_BYTES:
            raise PortableUpdateError(PortableFailure.DISK, "espaço insuficiente")
        root = staging.resolve()
        done = 0
        try:
            for info, relative in plan:
                target = staging.joinpath(*relative.parts)
                if root not in target.resolve().parents:
                    raise _invalid(f"caminho fora da pasta de preparação: {relative}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, open(target, "wb") as destination:
                    while chunk := source.read(COPY_CHUNK_BYTES):
                        destination.write(chunk)
                        done += len(chunk)
                        report(min(done / total, 1.0))
        except PortableUpdateError:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        except (zipfile.BadZipFile, EOFError) as error:
            shutil.rmtree(staging, ignore_errors=True)
            raise _invalid(type(error).__name__) from error
        except OSError as error:
            shutil.rmtree(staging, ignore_errors=True)
            raise PortableUpdateError(PortableFailure.DISK, type(error).__name__) from error
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise


def is_program_folder(folder: Path) -> bool:
    return (folder / PROGRAM_EXE).is_file() and (folder / INTERNAL).is_dir()


def backups(program: Path) -> tuple[Path, Path, Path]:
    return (program / (PROGRAM_EXE + BACKUP_SUFFIX), program / (INTERNAL + BACKUP_SUFFIX),
            program / (DOCS + BACKUP_SUFFIX))


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def _rename(source: Path, target: Path, attempts: int, pause: float) -> None:
    for attempt in range(attempts):
        try:
            source.rename(target)
            return
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(pause)


def recover(program: Path) -> None:
    exe_backup, internal_backup, docs_backup = backups(program)
    if not (program / PROGRAM_EXE).is_file() and exe_backup.is_file():
        exe_backup.rename(program / PROGRAM_EXE)
    if not (program / INTERNAL).is_dir() and internal_backup.is_dir():
        internal_backup.rename(program / INTERNAL)
    if not (program / DOCS).exists() and docs_backup.is_dir():
        docs_backup.rename(program / DOCS)


def remove_backups(program: Path) -> bool:
    try:
        for path in backups(program):
            _remove(path)
    except OSError:
        return False
    return True


def apply(staging: Path, program: Path, attempts: int = RENAME_ATTEMPTS,
          pause: float = RENAME_PAUSE_SECONDS) -> None:
    if not is_program_folder(staging):
        raise PortableUpdateError(PortableFailure.APPLY, "nova versão incompleta")
    recover(program)
    if not is_program_folder(program):
        raise PortableUpdateError(PortableFailure.APPLY, "pasta do programa não reconhecida")
    exe_backup, internal_backup, docs_backup = backups(program)
    new_docs = (staging / DOCS).is_dir()
    had_docs = (program / DOCS).exists()
    moves = [(program / PROGRAM_EXE, exe_backup), (program / INTERNAL, internal_backup)]
    if new_docs and had_docs:
        moves.append((program / DOCS, docs_backup))
    moved = []
    try:
        for path in backups(program):
            _remove(path)
        for current, backup in moves:
            _rename(current, backup, attempts, pause)
            moved.append(current)
        shutil.copytree(staging / INTERNAL, program / INTERNAL)
        if new_docs:
            shutil.copytree(staging / DOCS, program / DOCS)
        shutil.copy2(staging / PROGRAM_EXE, program / PROGRAM_EXE)
    except OSError as error:
        logger.exception("Falha ao aplicar a nova versão. Restaurando a versão anterior.")
        if new_docs and not had_docs:
            moved.append(program / DOCS)
        for current in moved:
            try:
                _remove(current)
            except OSError:
                logger.exception("Falha ao remover a cópia incompleta de %s.", current.name)
        try:
            recover(program)
        except OSError:
            logger.exception("Falha ao restaurar a versão anterior.")
        raise PortableUpdateError(PortableFailure.APPLY, type(error).__name__) from error


def wait_for_exit(pid: int, timeout: float = EXIT_WAIT_SECONDS) -> bool:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return True
    try:
        return kernel32.WaitForSingleObject(handle, int(timeout * 1000)) == WAIT_OBJECT_0
    finally:
        kernel32.CloseHandle(handle)


def apply_arguments(staging: Path, program: Path, pid: int | None = None) -> list[str]:
    return [str(staging / PROGRAM_EXE), APPLY_FLAG, str(os.getpid() if pid is None else pid),
            str(staging), str(program)]


def start_apply(staging: Path, program: Path, popen: Callable = subprocess.Popen) -> None:
    if not is_program_folder(staging):
        raise PortableUpdateError(PortableFailure.APPLY, "nova versão incompleta")
    try:
        popen(apply_arguments(staging, program), close_fds=True, cwd=str(staging.parent))
    except OSError as error:
        raise PortableUpdateError(PortableFailure.APPLY, type(error).__name__) from error


def is_apply_request(argv: list[str]) -> bool:
    return len(argv) > 1 and argv[1] == APPLY_FLAG


def apply_main(argv: list[str], wait: Callable[[int], bool] = wait_for_exit,
               popen: Callable = subprocess.Popen) -> int:
    if len(argv) != 5 or not argv[2].isdigit():
        return 2
    pid, staging, program = int(argv[2]), Path(argv[3]), Path(argv[4])
    if staging.name != STAGING_NAME:
        return 2
    handler = logging.FileHandler(staging.parent / APPLY_LOG_NAME, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        return _apply_and_open(pid, staging, program, wait, popen)
    finally:
        logger.removeHandler(handler)
        handler.close()


def _apply_and_open(pid: int, staging: Path, program: Path, wait: Callable[[int], bool],
                    popen: Callable) -> int:
    result = 0
    if not wait(pid):
        logger.error("O Sound Mine anterior não fechou a tempo.")
        result = 1
    else:
        try:
            apply(staging, program)
            logger.info("Nova versão aplicada em %s.", program)
        except PortableUpdateError as error:
            logger.error("Atualização não aplicada: %s", error)
            result = 1
    try:
        popen([str(program / PROGRAM_EXE)], close_fds=True, cwd=str(program))
    except OSError:
        logger.exception("Não foi possível abrir o Sound Mine depois da atualização.")
        result = 1
    return result


def run_apply_if_requested(argv: list[str] = sys.argv) -> bool:
    if not is_apply_request(argv):
        return False
    sys.exit(apply_main(argv))
