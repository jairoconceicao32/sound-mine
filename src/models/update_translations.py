import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from src.models.update_check import (
    DOWNLOAD_PREFIX,
    CheckFailure,
    UpdateCheckError,
    fetch,
    open_https,
    read_json,
    valid_digest,
    valid_size,
)
from src.translator.catalog import MAX_FILE_BYTES, write_text
from src.translator.install import TranslationInstallError, check_text, install, installed_path
from src.translator.language import LANG_SUFFIX, TRANSLATED, user_lang_folder

CORRECTIONS_TAG = "traducoes"
STATE_NAME = "traducoes_baixadas.json"
MAX_MANIFEST_BYTES = 64 * 1024
MAX_STATE_BYTES = 4096
PUBLISHED = "publicado"
WRITTEN = "gravado"

logger = logging.getLogger(__name__)


def _invalid(detail: str) -> UpdateCheckError:
    return UpdateCheckError(CheckFailure.INVALID, detail)


@dataclass(frozen=True)
class Correction:
    code: str
    name: str
    size: int
    sha256: str

    @property
    def url(self) -> str:
        return f"{DOWNLOAD_PREFIX}{CORRECTIONS_TAG}/{self.name}"


@dataclass
class State:
    version: str
    files: dict[str, dict[str, str]] = field(default_factory=dict)


def manifest_name(version: str) -> str:
    return f"traducoes-{version}.json"


def manifest_url(version: str) -> str:
    return f"{DOWNLOAD_PREFIX}{CORRECTIONS_TAG}/{manifest_name(version)}"


def file_name(code: str, version: str) -> str:
    return f"{code}-{version}{LANG_SUFFIX}"


def corrections_from(data: object, version: str) -> list[Correction]:
    if not isinstance(data, Mapping) or data.get("versao") != version:
        raise _invalid("lista de traduções de outra versão")
    items = data.get("traducoes")
    if not isinstance(items, list):
        raise _invalid("lista de traduções ausente")
    corrections: dict[str, Correction] = {}
    for item in items:
        if not isinstance(item, Mapping):
            raise _invalid("tradução fora do padrão")
        code = item.get("idioma")
        if code not in TRANSLATED or code in corrections:
            raise _invalid("idioma da tradução inválido ou repetido")
        if item.get("nome") != file_name(code, version):
            raise _invalid("nome da tradução fora do padrão")
        size = item.get("tamanho")
        digest = item.get("sha256")
        if not valid_size(size, MAX_FILE_BYTES) or not valid_digest(digest):
            raise _invalid("tamanho ou impressão digital da tradução inválidos")
        corrections[code] = Correction(code, item["nome"], size, digest)
    return list(corrections.values())


def file_digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _state_path(folder: Path) -> Path:
    return folder / STATE_NAME


def read_state(folder: Path) -> State | None:
    path = _state_path(folder)
    try:
        with path.open("rb") as file:
            raw = file.read(MAX_STATE_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as error:
        logger.warning("Não foi possível ler as traduções baixadas (%s).", type(error).__name__)
        return None
    try:
        data = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_STATE_BYTES else None
    except (UnicodeDecodeError, ValueError):
        data = None
    files = data.get("arquivos") if isinstance(data, Mapping) else None
    version = data.get("versao") if isinstance(data, Mapping) else None
    if not isinstance(version, str) or not isinstance(files, Mapping):
        logger.warning("Registro de traduções baixadas inválido; ignorado.")
        return None
    state = State(version)
    for code, digests in files.items():
        if (code in TRANSLATED and isinstance(digests, Mapping)
                and valid_digest(digests.get(PUBLISHED)) and valid_digest(digests.get(WRITTEN))):
            state.files[code] = {PUBLISHED: digests[PUBLISHED], WRITTEN: digests[WRITTEN]}
    return state


def write_state(folder: Path, state: State) -> None:
    write_text(_state_path(folder), json.dumps({"versao": state.version, "arquivos": state.files}))


def forget_old(installed: str, folder: Path | None = None) -> None:
    folder = folder if folder is not None else user_lang_folder()
    if folder is None:
        return
    state = read_state(folder)
    if state is None or state.version == installed:
        return
    for code, digests in state.files.items():
        path = installed_path(folder, code)
        if file_digest(path) == digests[WRITTEN]:
            try:
                path.unlink()
            except OSError as error:
                logger.warning("Não foi possível apagar a tradução %s baixada para a versão %s (%s).",
                               code, state.version, type(error).__name__)
                continue
            logger.info("Tradução %s baixada para a versão %s apagada.", code, state.version)
    try:
        write_state(folder, State(installed))
    except OSError as error:
        logger.warning("Não foi possível gravar o registro de traduções baixadas (%s).", type(error).__name__)


def _apply(correction: Correction, folder: Path, state: State, opener: Callable) -> bool:
    known = state.files.get(correction.code, {})
    if known.get(PUBLISHED) == correction.sha256:
        return False
    current = file_digest(installed_path(folder, correction.code))
    if current is not None and current != known.get(WRITTEN):
        logger.info("Tradução %s instalada manualmente; correção publicada não aplicada.", correction.code)
        return False
    download = fetch(correction.url, correction.size, opener)
    if download is None:
        raise _invalid(f"tradução {correction.code} não encontrada")
    body = download.body
    if len(body) != correction.size or hashlib.sha256(body).hexdigest() != correction.sha256:
        raise _invalid(f"tradução {correction.code} diferente da publicada")
    try:
        checked = check_text(body.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise _invalid(f"tradução {correction.code} fora de UTF-8") from None
    if checked.code != correction.code:
        raise _invalid(f"tradução {correction.code} de outro idioma")
    install(folder, checked)
    written = file_digest(installed_path(folder, correction.code))
    if written is None:
        raise _invalid(f"tradução {correction.code} não gravada")
    state.files[correction.code] = {PUBLISHED: correction.sha256, WRITTEN: written}
    write_state(folder, state)
    logger.info("Tradução %s atualizada.", correction.code)
    return True


def update_translations(installed: str, folder: Path | None = None,
                        opener: Callable = open_https) -> list[str]:
    folder = folder if folder is not None else user_lang_folder()
    if folder is None:
        return []
    download = fetch(manifest_url(installed), MAX_MANIFEST_BYTES, opener)
    if download is None:
        return []
    corrections = corrections_from(read_json(download.body), installed)
    state = read_state(folder)
    if state is None or state.version != installed:
        state = State(installed)
    updated = []
    for correction in corrections:
        try:
            if _apply(correction, folder, state, opener):
                updated.append(correction.code)
        except (UpdateCheckError, TranslationInstallError, OSError) as error:
            logger.warning("Tradução %s não atualizada: %s", correction.code, error)
    return updated
