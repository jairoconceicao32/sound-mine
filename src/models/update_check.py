import json
import re
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum

REPOSITORY = "jairoconceicao32/sound-mine"
DOWNLOAD_PREFIX = f"https://github.com/{REPOSITORY}/releases/download/"
MANIFEST_NAME = "versao.json"
MANIFEST_URL = f"https://github.com/{REPOSITORY}/releases/latest/download/{MANIFEST_NAME}"
USER_AGENT = "Sound-Mine-updater"
TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_PACKAGE_BYTES = 500 * 1024 * 1024
MAX_NOTES_CHARS = 20000

VERSION_PATTERN = re.compile(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})")
PORTABLE_NAME = "SoundMine.zip"
DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")
LANGUAGE_PATTERN = re.compile(r"[a-z]{2}")
NOTES_FALLBACK = "pt"

Version = tuple[int, int, int]


class CheckFailure(Enum):
    CONNECTION = "conexao"
    SERVICE = "servico"
    INVALID = "invalida"


class UpdateCheckError(Exception):
    def __init__(self, failure: CheckFailure, detail: str) -> None:
        super().__init__(f"{failure.value}: {detail}")
        self.failure = failure


@dataclass(frozen=True)
class Asset:
    name: str
    download_url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Release:
    version: Version
    tag: str
    package: Asset
    notes: Mapping[str, str] = field(default_factory=dict)

    @property
    def version_text(self) -> str:
        return version_text(self.version)


@dataclass(frozen=True)
class Download:
    body: bytes
    visited: tuple[str, ...]


def parse_version(text: object) -> Version | None:
    if not isinstance(text, str):
        return None
    match = VERSION_PATTERN.fullmatch(text.strip())
    if match is None:
        return None
    return int(match[1]), int(match[2]), int(match[3])


def version_text(version: Version) -> str:
    return ".".join(str(part) for part in version)


def is_newer(available: Version, installed: Version) -> bool:
    return available > installed


def _invalid(detail: str) -> UpdateCheckError:
    return UpdateCheckError(CheckFailure.INVALID, detail)


def valid_size(value: object, limit: int) -> bool:
    return type(value) is int and 0 < value <= limit


def valid_digest(value: object) -> bool:
    return isinstance(value, str) and DIGEST_PATTERN.fullmatch(value) is not None


def _package(data: object, tag: str) -> Asset:
    if not isinstance(data, Mapping):
        raise _invalid("pacote ausente")
    if data.get("nome") != PORTABLE_NAME:
        raise _invalid("nome do pacote fora do padrão")
    size = data.get("tamanho")
    if not valid_size(size, MAX_PACKAGE_BYTES):
        raise _invalid("tamanho do pacote inválido")
    digest = data.get("sha256")
    if not valid_digest(digest):
        raise _invalid("impressão digital do pacote ausente")
    return Asset(PORTABLE_NAME, f"{DOWNLOAD_PREFIX}{tag}/{PORTABLE_NAME}", size, digest)


def _notes(data: object) -> dict[str, str]:
    if data is None:
        return {}
    if not isinstance(data, Mapping):
        raise _invalid("novidades fora do padrão")
    notes = {}
    for code, text in data.items():
        if not isinstance(code, str) or LANGUAGE_PATTERN.fullmatch(code) is None or not isinstance(text, str):
            raise _invalid("novidades fora do padrão")
        notes[code] = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return notes


def release_from(data: object) -> Release:
    if not isinstance(data, Mapping):
        raise _invalid("resposta não é um objeto")
    text = data.get("versao")
    version = parse_version(text) if isinstance(text, str) and text == text.strip() else None
    if version is None:
        raise _invalid("versão fora do padrão")
    tag = f"v{version_text(version)}"
    if data.get("tag") != tag:
        raise _invalid("marcação diferente da versão")
    return Release(version, tag, _package(data.get("pacote"), tag), _notes(data.get("novidades")))


def notes_for(notes: Mapping[str, str], language: str) -> str:
    text = notes.get(language) or notes.get(NOTES_FALLBACK) or ""
    return text[:MAX_NOTES_CHARS].rstrip()


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, visited: list[str]) -> None:
        self._visited = visited

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise UpdateCheckError(CheckFailure.SERVICE, "redirecionamento sem https")
        self._visited.append(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_https(request: urllib.request.Request, visited: list[str]):
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context()), _HttpsOnlyRedirect(visited))
    return opener.open(request, timeout=TIMEOUT_SECONDS)


def fetch(url: str, limit: int, opener: Callable = open_https) -> Download | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    visited = [url]
    try:
        with opener(request, visited) as response:
            body = response.read(limit + 1)
    except UpdateCheckError:
        raise
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise UpdateCheckError(CheckFailure.SERVICE, f"HTTP {error.code}") from error
    except (urllib.error.URLError, OSError) as error:
        raise UpdateCheckError(CheckFailure.CONNECTION, type(error).__name__) from error
    if len(body) > limit:
        raise _invalid("resposta grande demais")
    return Download(body, tuple(visited))


def read_json(body: bytes) -> object:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise _invalid("resposta não é JSON") from error


def fetch_latest(opener: Callable = open_https) -> Release | None:
    download = fetch(MANIFEST_URL, MAX_RESPONSE_BYTES, opener)
    if download is None:
        return None
    release = release_from(read_json(download.body))
    if f"{DOWNLOAD_PREFIX}{release.tag}/{MANIFEST_NAME}" not in download.visited:
        raise _invalid("versao.json fora da versão publicada")
    return release


def available_update(installed: str, fetch: Callable[[], Release | None] = fetch_latest) -> Release | None:
    current = parse_version(installed)
    if current is None:
        raise ValueError(f"Versão instalada inválida: {installed!r}")
    release = fetch()
    if release is None or not is_newer(release.version, current):
        return None
    return release
