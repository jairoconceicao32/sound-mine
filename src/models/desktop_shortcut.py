import ctypes
import os
import sys
import uuid
from ctypes import wintypes
from pathlib import Path

SHORTCUT_NAME = "Sound Mine.lnk"
MAX_PATH_CHARS = 32768
CLSCTX_INPROC_SERVER = 1
COINIT_APARTMENTTHREADED = 2
RPC_E_CHANGED_MODE = -2147417850
STGM_READ = 0
SLGP_RAWPATH = 4
CLSID_SHELL_LINK = "{00021401-0000-0000-C000-000000000046}"
IID_SHELL_LINK = "{000214F9-0000-0000-C000-000000000046}"
IID_PERSIST_FILE = "{0000010B-0000-0000-C000-000000000046}"
FOLDERID_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"

RELEASE = 2
QUERY_INTERFACE = 0
LINK_GET_PATH = 3
LINK_SET_DESCRIPTION = 7
LINK_SET_WORKING_DIRECTORY = 9
LINK_SET_ICON_LOCATION = 17
LINK_SET_PATH = 20
PERSIST_LOAD = 5
PERSIST_SAVE = 6


class ShortcutFailure(Exception):
    pass


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]


def _guid(text: str) -> _Guid:
    return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)


def is_supported() -> bool:
    return sys.platform == "win32"


def _require_windows() -> None:
    if not is_supported():
        raise ShortcutFailure("atalhos só são suportados no Windows")


def _method(pointer: ctypes.c_void_p, index: int, *argtypes):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    prototype = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    function = prototype(table[index])
    return lambda *args: function(pointer, *args)


def _release(pointer: ctypes.c_void_p) -> None:
    if pointer.value:
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[RELEASE])(pointer)


class _ShellLink:
    def __enter__(self) -> "_ShellLink":
        _require_windows()
        self._ole = ctypes.OleDLL("ole32")
        self._ole.CoUninitialize.restype = None
        self._initialized = False
        self.link = ctypes.c_void_p()
        self.persist = ctypes.c_void_p()
        try:
            self._ole.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
            self._initialized = True
        except OSError as error:
            if error.winerror != RPC_E_CHANGED_MODE:
                raise ShortcutFailure(f"falha ao iniciar o COM: {error}") from error
        try:
            clsid = _guid(CLSID_SHELL_LINK)
            iid = _guid(IID_SHELL_LINK)
            self._ole.CoCreateInstance(ctypes.byref(clsid), None, CLSCTX_INPROC_SERVER,
                                       ctypes.byref(iid), ctypes.byref(self.link))
            query = _method(self.link, QUERY_INTERFACE, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p))
            persist_iid = _guid(IID_PERSIST_FILE)
            query(ctypes.byref(persist_iid), ctypes.byref(self.persist))
        except OSError as error:
            self.__exit__(None, None, None)
            raise ShortcutFailure(f"falha ao preparar o atalho: {error}") from error
        return self

    def __exit__(self, *exc) -> None:
        _release(self.persist)
        _release(self.link)
        if self._initialized:
            self._initialized = False
            self._ole.CoUninitialize()

    def call(self, pointer: ctypes.c_void_p, index: int, argtypes: tuple, *args) -> None:
        _method(pointer, index, *argtypes)(*args)


def desktop_folder() -> Path:
    _require_windows()
    shell = ctypes.OleDLL("shell32")
    ole = ctypes.WinDLL("ole32")
    folder = _guid(FOLDERID_DESKTOP)
    buffer = ctypes.c_wchar_p()
    try:
        shell.SHGetKnownFolderPath(ctypes.byref(folder), 0, None, ctypes.byref(buffer))
        if not buffer.value:
            raise ShortcutFailure("a área de trabalho não foi encontrada")
        return Path(buffer.value)
    except OSError as error:
        raise ShortcutFailure(f"falha ao localizar a área de trabalho: {error}") from error
    finally:
        if buffer:
            ole.CoTaskMemFree(buffer)


def create_shortcut(link: Path, target: Path, description: str = "Sound Mine") -> None:
    if link.suffix.lower() != ".lnk":
        raise ShortcutFailure(f"nome de atalho inválido: {link.name!r}")
    if not target.is_file():
        raise ShortcutFailure(f"o programa não foi encontrado: {target}")
    with _ShellLink() as shell:
        try:
            text = (wintypes.LPCWSTR,)
            shell.call(shell.link, LINK_SET_PATH, text, str(target))
            shell.call(shell.link, LINK_SET_WORKING_DIRECTORY, text, str(target.parent))
            shell.call(shell.link, LINK_SET_DESCRIPTION, text, description)
            shell.call(shell.link, LINK_SET_ICON_LOCATION, (wintypes.LPCWSTR, ctypes.c_int), str(target), 0)
            shell.call(shell.persist, PERSIST_SAVE, (wintypes.LPCWSTR, wintypes.BOOL), str(link), True)
        except OSError as error:
            raise ShortcutFailure(f"falha ao gravar o atalho {link}: {error}") from error


def shortcut_target(link: Path) -> Path | None:
    if not link.is_file():
        return None
    with _ShellLink() as shell:
        buffer = ctypes.create_unicode_buffer(MAX_PATH_CHARS)
        try:
            shell.call(shell.persist, PERSIST_LOAD, (wintypes.LPCWSTR, wintypes.DWORD), str(link), STGM_READ)
            shell.call(shell.link, LINK_GET_PATH, (wintypes.LPWSTR, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD),
                       buffer, MAX_PATH_CHARS, None, SLGP_RAWPATH)
        except OSError as error:
            raise ShortcutFailure(f"falha ao ler o atalho {link}: {error}") from error
    return Path(buffer.value) if buffer.value else None


def same_path(first: Path, second: Path) -> bool:
    return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


def remove_if_points_to(link: Path, target: Path) -> bool:
    current = shortcut_target(link)
    if current is None or not same_path(current, target):
        return False
    try:
        link.unlink()
    except FileNotFoundError:
        return False
    except OSError as error:
        raise ShortcutFailure(f"falha ao apagar o atalho {link}: {error}") from error
    return True
