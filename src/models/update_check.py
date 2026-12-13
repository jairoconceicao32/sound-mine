import json
import re
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum

REPOSITORY = "jairoconceicao32/sound-mine"
RELEASES_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{REPOSITORY}/releases/download/"
USER_AGENT = "Sound-Mine-updater"
TIMEOUT_SECONDS = 10
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_PACKAGE_BYTES = 500 * 1024 * 1024
MAX_NOTES_CHARS = 20000

VERSION_PATTERN = re.compile(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})")
TAG_PATTERN = re.compile(r"v(\d{1,4}\.\d{1,4}\.\d{1,4})")
PORTABLE_NAME = "SoundMine.zip"
DIGEST_PATTERN = re.compile(r"sha256:([0-9a-f]{64})")
NOTES_MARKER = re.compile(r"\[([a-z]{2})\]")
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
    notes: str = ""

    @property
    def version_text(self) -> str:
        return version_text(self.version)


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


def _asset(assets: object, name: str, tag: str, label: str) -> Asset:
    if not isinstance(assets, list):
        raise _invalid("lista de arquivos ausente")
    found = [asset for asset in assets if isinstance(asset, Mapping) and asset.get("name") == name]
    if len(found) != 1:
        raise _invalid(f"{len(found)} arquivos de {label} na versão")
    asset = found[0]
    url = asset.get("browser_download_url")
    if url != f"{DOWNLOAD_PREFIX}{tag}/{name}":
        raise _invalid(f"endereço do {label} fora da versão publicada")
    size = asset.get("size")
    if type(size) is not int or not 0 < size <= MAX_PACKAGE_BYTES:
        raise _invalid(f"tamanho do {label} inválido")
    digest = asset.get("digest")
    digest_match = DIGEST_PATTERN.fullmatch(digest) if isinstance(digest, str) else None
    if digest_match is None:
        raise _invalid(f"impressão digital do {label} ausente")
    return Asset(asset["name"], url, size, digest_match[1])


def release_from(data: object) -> Release:
    if not isinstance(data, Mapping):
        raise _invalid("resposta não é um objeto")
    if data.get("draft") or data.get("prerelease"):
        raise _invalid("versão não publicada")
    tag = data.get("tag_name")
    match = TAG_PATTERN.fullmatch(tag) if isinstance(tag, str) else None
    if match is None:
        raise _invalid("marcação de versão fora do padrão")
    version = parse_version(match[1])
    assets = data.get("assets")
    package = _asset(assets, PORTABLE_NAME, tag, "portable")
    return Release(version, tag, package, _notes(data.get("body")))


def _notes(body: object) -> str:
    if not isinstance(body, str):
        return ""
    return body.replace("\r\n", "\n").replace("\r", "\n").strip()


def _sections(notes: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in notes.split("\n"):
        marker = NOTES_MARKER.fullmatch(line.strip())
        if marker is not None:
            current = sections.setdefault(marker[1], [])
        elif current is not None:
            current.append(line)
    return {code: "\n".join(lines).strip() for code, lines in sections.items()}


def notes_for(notes: str, language: str) -> str:
    sections = _sections(notes)
    if sections:
        text = sections.get(language) or sections.get(NOTES_FALLBACK) or ""
    else:
        text = notes
    return text[:MAX_NOTES_CHARS].rstrip()


def _read_limited(response, limit: int) -> bytes:
    body = response.read(limit + 1)
    if len(body) > limit:
        raise _invalid("resposta grande demais")
    return body


def _open(request: urllib.request.Request):
    return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context())


def fetch_latest(opener: Callable = _open) -> Release | None:
    request = urllib.request.Request(RELEASES_URL, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
    })
    try:
        with opener(request) as response:
            body = _read_limited(response, MAX_RESPONSE_BYTES)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise UpdateCheckError(CheckFailure.SERVICE, f"HTTP {error.code}") from error
    except (urllib.error.URLError, OSError) as error:
        raise UpdateCheckError(CheckFailure.CONNECTION, type(error).__name__) from error
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise _invalid("resposta não é JSON") from error
    return release_from(data)


def available_update(installed: str, fetch: Callable[[], Release | None] = fetch_latest) -> Release | None:
    current = parse_version(installed)
    if current is None:
        raise ValueError(f"Versão instalada inválida: {installed!r}")
    release = fetch()
    if release is None or not is_newer(release.version, current):
        return None
    return release
