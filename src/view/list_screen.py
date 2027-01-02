import logging

import wx

from src.controllers.list_model import ListModel
from src.models.app_log import operation as log_operation
from src.models.errors import RUN_OPTION, unexpected_option_message
from src.translator.language import _
from src.view.keys import Command, KeyCommand
from src.view.menu_view import MenuView
from src.view.screen import Screen

logger = logging.getLogger(__name__)


class ListScreen(Screen):
    def __init__(self, parent: wx.Window, manager, model: ListModel, main_menu: bool = False) -> None:
        super().__init__(parent, manager)
        self._model = model
        self._main_menu = main_menu
        self._view = MenuView(self)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self._view, 1, wx.EXPAND)
        self.SetSizer(sizer)

    @property
    def title(self) -> str:
        return self._model.title

    @property
    def model(self) -> ListModel:
        return self._model

    def on_activate(self) -> None:
        self._model.refresh()
        notice = self._model.take_notice()
        intro = self._model.intro
        self._view.show_message(intro)
        self._show_item()
        if notice:
            self.manager.speaker.speak(notice)
        self.manager.speaker.speak(intro, interrupt=not notice)
        self.manager.speaker.speak(self._model.current().label, interrupt=False)

    def handle_command(self, command: KeyCommand) -> bool:
        match command.command:
            case Command.UP:
                self._go(self._model.index - 1)
            case Command.DOWN:
                self._go(self._model.index + 1)
            case Command.HOME:
                self._go(0)
            case Command.END:
                self._go(len(self._model.items) - 1)
            case Command.LETTER:
                index = self._model.index_for_letter(command.char)
                if index is not None:
                    self._go(index)
            case Command.ACTIVATE:
                self._activate()
            case Command.BLOCKED:
                pass
            case _:
                return False
        return True

    def focus_text(self) -> str | None:
        if self._main_menu or not self._model.items:
            return None
        return self._model.current().label

    def help_lines(self) -> list[str]:
        return [
            self._model.intro,
            "",
            _("Setas para cima e para baixo: navegam pela lista."),
            _("Home e End: vão para o primeiro e para o último item."),
            _("Letra: vai para o próximo item que começa com essa letra, sem abrir."),
            _("Enter: abre o item selecionado."),
            _("Esc: volta à tela anterior."),
            _("F1: exibe esta ajuda."),
        ]

    def _go(self, index: int) -> None:
        if not 0 <= index < len(self._model.items):
            self.manager.sounds.play("border")
            return
        if self._model.select(index):
            self.manager.sounds.play("navigation")
        elif index in (0, len(self._model.items) - 1):
            self.manager.sounds.play("border")
        self._show_item()
        self.manager.speaker.speak(self._model.current().label)

    def _show_item(self) -> None:
        self._view.show_item(self._model.current().label, self._model.index, len(self._model.items))

    def _activate(self) -> None:
        item = self._model.current()
        self.manager.sounds.play("confirme")
        with log_operation(RUN_OPTION):
            try:
                item.action()
            except Exception:
                logger.exception("Erro ao executar o item %r da lista %r", item.label, self.title)
                self.manager.announcer.error(unexpected_option_message(item.label), RUN_OPTION)
        self.manager.focus_window()
        if self.manager.current is self:
            self._model.refresh()
            self._show_item()
