import hashlib
import http.client
import os
import shutil
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from enum import Enum
from pathlib import Path

from src.models.update_check import USER_AGENT, Asset

DOWNLOAD_TIMEOUT_SECONDS = 30
CHUNK_BYTES = 64 * 1024
PART_SUFFIX = ".part"
FREE_SPACE_MARGIN_BYTES = 50 * 1024 * 1024


class DownloadFailure(Enum):
    CONNECTION = "conexao"
    SERVICE = "servico"
    INTEGRITY = "integridade"
    DISK = "disco"


class UpdateDownloadError(Exception):
    def __init__(self, failure: DownloadFailure, detail: str) -> None:
        super().__init__(f"{failure.value}: {detail}")
        self.failure = failure


class HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise UpdateDownloadError(DownloadFailure.SERVICE, "redirecionamento sem https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request: urllib.request.Request):
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context()), HttpsOnlyRedirect())
    return opener.open(request, timeout=DOWNLOAD_TIMEOUT_SECONDS)


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_intact(path: Path, size: int, sha256: str) -> bool:
    try:
        return path.is_file() and path.stat().st_size == size and file_digest(path) == sha256
    except OSError:
        return False


def prepare_folder(folder: Path) -> None:
    try:
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    except OSError as error:
        raise UpdateDownloadError(DownloadFailure.DISK, type(error).__name__) from error


def _check_space(folder: Path, size: int) -> None:
    try:
        free = shutil.disk_usage(folder).free
    except OSError as error:
        raise UpdateDownloadError(DownloadFailure.DISK, type(error).__name__) from error
    if free < size + FREE_SPACE_MARGIN_BYTES:
        raise UpdateDownloadError(DownloadFailure.DISK, "espaço insuficiente")


def _remove(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _receive(response, part: Path, asset: Asset, report: Callable[[float], None]) -> str:
    digest = hashlib.sha256()
    received = 0
    try:
        file = open(part, "wb")
    except OSError as error:
        raise UpdateDownloadError(DownloadFailure.DISK, type(error).__name__) from error
    with file:
        while True:
            try:
                chunk = response.read(CHUNK_BYTES)
            except (OSError, http.client.HTTPException) as error:
                raise UpdateDownloadError(DownloadFailure.CONNECTION, type(error).__name__) from error
            if not chunk:
                break
            received += len(chunk)
            if received > asset.size:
                raise UpdateDownloadError(DownloadFailure.INTEGRITY, "arquivo maior que o publicado")
            digest.update(chunk)
            try:
                file.write(chunk)
            except OSError as error:
                raise UpdateDownloadError(DownloadFailure.DISK, type(error).__name__) from error
            report(received / asset.size)
    if received != asset.size:
        raise UpdateDownloadError(DownloadFailure.CONNECTION, "download incompleto")
    return digest.hexdigest()


def download(asset: Asset, folder: Path, report: Callable[[float], None],
             opener: Callable = _open) -> Path:
    prepare_folder(folder)
    _check_space(folder, asset.size)
    target = folder / asset.name
    part = folder / (asset.name + PART_SUFFIX)
    request = urllib.request.Request(asset.download_url, headers={"User-Agent": USER_AGENT})
    try:
        try:
            response = opener(request)
        except UpdateDownloadError:
            raise
        except urllib.error.HTTPError as error:
            raise UpdateDownloadError(DownloadFailure.SERVICE, f"HTTP {error.code}") from error
        except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
            raise UpdateDownloadError(DownloadFailure.CONNECTION, type(error).__name__) from error
        with response:
            received = _receive(response, part, asset, report)
        if received != asset.sha256:
            raise UpdateDownloadError(DownloadFailure.INTEGRITY, "impressão digital diferente")
        try:
            os.replace(part, target)
        except OSError as error:
            raise UpdateDownloadError(DownloadFailure.DISK, type(error).__name__) from error
    except BaseException:
        _remove(part)
        raise
    return target
