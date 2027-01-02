from collections.abc import Callable

import wx

from src.translator.language import N_, _
from src.view.keys import Command, KeyCommand
from src.view.screen import Screen

CLOSE_LABEL = N_("Fechar")
NOTES_HELP = (
    N_("Setas, Home, End, Page Up e Page Down: leem o texto das novidades."),
    N_("Tab: alterna entre o texto e o botão Fechar."),
)
UPDATE_CLOSE_HELP = N_("Esc ou o botão Fechar: volta para a atualização.")
HELP_KEY_HELP = N_("F1: exibe esta ajuda.")
_TEXT_KEYS = {
    Command.UP,
    Command.DOWN,
    Command.LEFT,
    Command.RIGHT,
    Command.HOME,
    Command.END,
    Command.PAGE_UP,
    Command.PAGE_DOWN,
    Command.LETTER,
    Command.SPACE,
    Command.BLOCKED,
    Command.COPY,
}


class NotesScreen(Screen):
    def __init__(self, parent: wx.Window, manager, title: str, notes: str,
                 on_close: Callable[[], None], close_help: str = UPDATE_CLOSE_HELP) -> None:
        super().__init__(parent, manager)
        self._title = title
        self._on_close = on_close
        self._close_help = close_help
        self._closed = False
        label = wx.StaticText(self, label=title)
        self._text = wx.TextCtrl(self, value=notes, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        self._close = wx.Button(self, label=_(CLOSE_LABEL))
        self._close.Bind(wx.EVT_BUTTON, lambda event: self._finish())
        self._focused: wx.Window = self._text
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(label, 0, wx.ALL, 10)
        sizer.Add(self._text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self._close, 0, wx.ALL, 10)
        self.SetSizer(sizer)

    @property
    def title(self) -> str:
        return self._title

    @property
    def text(self) -> str:
        return self._text.GetValue()

    @property
    def focused_close(self) -> bool:
        return self._focused is self._close

    def on_activate(self) -> None:
        self._text.SetInsertionPoint(0)

    def focus_target(self) -> wx.Window | None:
        return self._focused

    def passes_key(self, command: KeyCommand) -> bool:
        if self._focused is self._text:
            return command.command in _TEXT_KEYS
        return command.command is Command.SPACE

    def handle_command(self, command: KeyCommand) -> bool:
        match command.command:
            case Command.NEXT_FIELD | Command.PREV_FIELD:
                self._focused = self._close if self._focused is self._text else self._text
                self.manager.focus_now()
            case Command.ACTIVATE:
                if self._focused is self._close:
                    self._finish()
            case Command.BACK:
                self._finish()
            case Command.HELP:
                return False
        return True

    def help_lines(self) -> list[str]:
        return [f"{self._title}:", *(_(line) for line in (*NOTES_HELP, self._close_help, HELP_KEY_HELP))]

    def _finish(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._on_close()
