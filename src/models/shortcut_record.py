import os
import tempfile
from pathlib import Path

FILE_NAME = "shortcut.txt"
MAX_FILE_BYTES = 64 * 1024


class ShortcutRecordError(Exception):
    pass


def record_path(environ=os.environ) -> Path | None:
    base = environ.get("APPDATA")
    return Path(base) / "Sound Mine" / FILE_NAME if base else None


def read_folder(path: Path) -> Path | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ShortcutRecordError(f"registro do atalho grande demais: {path}")
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise ShortcutRecordError(f"falha ao ler o registro do atalho {path}: {error}") from error
    if not text or "\n" in text or not Path(text).is_absolute():
        raise ShortcutRecordError(f"registro do atalho inválido: {path}")
    return Path(text)


def write_folder(path: Path, folder: Path) -> None:
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".shortcut-", suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            file.write(str(folder))
        os.replace(temporary, path)
        temporary = None
    except OSError as error:
        raise ShortcutRecordError(f"falha ao gravar o registro do atalho {path}: {error}") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
