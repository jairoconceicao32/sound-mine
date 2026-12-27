import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

import wx

from src.view.keys import KeyCommand

if TYPE_CHECKING:
    from src.models.screen_manager import ScreenManager


logger = logging.getLogger(__name__)


class NoFocusPanel(wx.Panel):
    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("name", "")
        super().__init__(*args, **kwargs)

    def AcceptsFocus(self) -> bool:
        return False

    def AcceptsFocusFromKeyboard(self) -> bool:
        return False


class FocusAccessible(wx.Accessible):
    def __init__(self, window: wx.Window, describe: Callable[[], str | None]) -> None:
        super().__init__(window)
        self._describe = describe

    def _text(self) -> str | None:
        try:
            return self._describe() or None
        except Exception:
            logger.exception("Falha ao informar o item atual ao leitor de tela.")
            return None

    def GetName(self, childId: int) -> tuple[int, str]:
        return wx.ACC_OK, self._text() or wx.GetTopLevelParent(self.GetWindow()).GetTitle()

    def GetRole(self, childId: int) -> tuple[int, int]:
        return wx.ACC_OK, wx.ROLE_SYSTEM_APPLICATION if self._text() is None else wx.ROLE_SYSTEM_LISTITEM


class FocusSink(wx.Panel):
    def __init__(self, parent: wx.Window, describe: Callable[[], str | None]) -> None:
        super().__init__(parent, size=(1, 1), style=wx.WANTS_CHARS, name="")
        self._accessible = FocusAccessible(self, describe)
        self.SetAccessible(self._accessible)

    def AcceptsFocusFromKeyboard(self) -> bool:
        return False


class Screen(NoFocusPanel):
    def __init__(self, parent: wx.Window, manager: "ScreenManager") -> None:
        super().__init__(parent)
        self.manager = manager

    @property
    def title(self) -> str:
        raise NotImplementedError

    def on_activate(self) -> None:
        pass

    def on_deactivate(self) -> None:
        pass

    def handle_command(self, command: KeyCommand) -> bool:
        return False

    def passes_key(self, command: KeyCommand) -> bool:
        return False

    def refuses_close(self) -> bool:
        return False

    def focus_target(self) -> wx.Window | None:
        return None

    def focus_text(self) -> str | None:
        return None

    def help_lines(self) -> list[str]:
        return []

    def output_changed(self) -> None:
        pass
