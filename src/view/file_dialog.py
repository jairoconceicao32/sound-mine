from pathlib import Path

import wx

from src.models.audio_player import ACCEPTED_FORMATS
from src.translator.language import LANG_SUFFIX, N_, _, formatted

DIALOG_TITLE = N_("Abrir arquivo de áudio")
SAVE_TITLE = N_("Salvar arquivo de áudio")
INSTALL_TITLE = N_("Instalar tradução")


def audio_wildcard() -> str:
    patterns = ";".join(f"*{extension}" for extension in ACCEPTED_FORMATS)
    description = formatted("Arquivos de áudio ({padrões})", padrões=patterns)
    return f"{description}|{patterns}"


def choose_audio_file(parent: wx.Window, folder: Path | None = None) -> Path | None:
    default_dir = str(folder) if folder is not None and folder.is_dir() else ""
    with wx.FileDialog(parent, _(DIALOG_TITLE), defaultDir=default_dir, wildcard=audio_wildcard(),
                       style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())


def choose_save_file(parent: wx.Window, folder: Path, name: str, extension: str) -> Path | None:
    pattern = f"*.{extension}"
    description = formatted("Arquivo {formato} ({padrão})", formato=extension.upper(), padrão=pattern)
    wildcard = f"{description}|{pattern}"
    default_dir = str(folder) if folder.is_dir() else ""
    with wx.FileDialog(parent, _(SAVE_TITLE), defaultDir=default_dir, defaultFile=name, wildcard=wildcard,
                       style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dialog:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())


def choose_translation_file(parent: wx.Window) -> Path | None:
    pattern = f"*{LANG_SUFFIX}"
    description = formatted("Traduções do Sound Mine ({padrão})", padrão=pattern)
    with wx.FileDialog(parent, _(INSTALL_TITLE), wildcard=f"{description}|{pattern}",
                       style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
        if dialog.ShowModal() != wx.ID_OK:
            return None
        return Path(dialog.GetPath())
