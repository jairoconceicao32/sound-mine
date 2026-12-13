import logging
from collections.abc import Callable
from dataclasses import dataclass

import wx

from src.models.save_feedback import SaveFeedback, progress_text
from src.translator.language import N_, _
from src.view.keys import Command, KeyCommand
from src.view.progress_bar import ProgressBar
from src.view.screen import Screen

logger = logging.getLogger(__name__)

REFRESH_MS = 250
SAVE_TITLE = N_("Salvando o arquivo")
SAVING_TEXT = N_("Salvando o arquivo.")
CANCELING_TEXT = N_("Cancelando o salvamento.")
CLOSE_REFUSED_TEXT = N_("Salvamento em andamento. Aguarde o término ou pressione Esc para cancelar.")
SAVE_KEYS_TEXT = N_("Espaço: progresso   Esc: cancelar o salvamento")
HELP_KEY_TEXT = N_("F1: ajuda")
SAVE_HELP = (
    N_("Espaço: informa o andamento do salvamento."),
    N_("Esc: cancela o salvamento. O arquivo de destino não é alterado."),
    N_("F1: exibe esta ajuda."),
    "",
    N_("O andamento em porcentagem é informado apenas quando o salvamento é demorado."),
    N_("O Sound Mine não pode ser fechado enquanto o arquivo está sendo salvo."),
)


@dataclass(frozen=True)
class TaskTexts:
    title: str
    working: str
    canceling: str
    close_refused: str
    keys: str
    help: tuple[str, ...]
    progress: Callable[[float], str]


SAVE_TEXTS = TaskTexts(SAVE_TITLE, SAVING_TEXT, CANCELING_TEXT, CLOSE_REFUSED_TEXT, SAVE_KEYS_TEXT,
                       SAVE_HELP, progress_text)


class SaveScreen(Screen):
    def __init__(self, parent: wx.Window, manager, task, file_name: str,
                 texts: TaskTexts = SAVE_TEXTS, show_bar: bool = False) -> None:
        super().__init__(parent, manager)
        self._task = task
        self._texts = texts
        self._file_name = file_name
        self._opened = False
        self._feedback = SaveFeedback(
            beep=lambda factor: manager.sounds.play_pitched("navigation", factor),
            announce=lambda text: manager.speaker.speak(text, interrupt=False),
            confirm=lambda: manager.sounds.play("confirme", always=True),
            describe=texts.progress,
        )
        self._status = wx.StaticText(self, label=f"{_(texts.title)}: {file_name}".rstrip(": "))
        self._keys = wx.StaticText(self, label=self.keys_text)
        self._bar = ProgressBar(self) if show_bar else None
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self._status, 0, wx.ALL, 10)
        if self._bar is not None:
            sizer.Add(self._bar, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self._keys, 0, wx.ALL, 10)
        self.SetSizer(sizer)
        self._timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_timer, self._timer)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy)

    @property
    def keys_text(self) -> str:
        if self.manager.settings.disable_tips:
            return _(self._texts.keys)
        return f"{_(self._texts.keys)}   {_(HELP_KEY_TEXT)}"

    @property
    def title(self) -> str:
        return _(self._texts.title)

    def on_activate(self) -> None:
        if not self._opened:
            self._opened = True
            self.manager.speaker.speak(_(self._texts.working))
        self._timer.Start(REFRESH_MS)

    def on_deactivate(self) -> None:
        if self.manager.current is not self:
            self._timer.Stop()

    def status_text(self) -> str:
        if self._task.canceling:
            return _(self._texts.canceling)
        if self._task.shows_progress:
            return self._texts.progress(self._task.progress)
        return _(self._texts.working)

    def finish(self, saved: bool) -> None:
        self._timer.Stop()
        self._safely(self._feedback.finish, saved)

    def refuses_close(self) -> bool:
        if not self._task.running:
            return False
        self.manager.speaker.speak(_(self._texts.close_refused))
        return True

    def handle_command(self, command: KeyCommand) -> bool:
        match command.command:
            case Command.HELP:
                return False
            case Command.SPACE:
                self.manager.speaker.speak(self.status_text())
            case Command.BACK:
                if self._task.running and not self._task.canceling:
                    self._task.cancel()
                    self.manager.speaker.speak(_(self._texts.canceling))
        self._sync()
        return True

    def help_lines(self) -> list[str]:
        if not self._texts.help:
            return []
        return [f"{_(self._texts.title)}:", *(_(line) if line else line for line in self._texts.help)]

    def _on_timer(self, event: wx.TimerEvent) -> None:
        task = self._task
        if not task.canceling:
            self._safely(self._feedback.update, task.shows_progress, task.elapsed, task.progress)
        self._sync()

    @staticmethod
    def _safely(action, *args) -> None:
        try:
            action(*args)
        except Exception:
            logger.exception("Falha no retorno sonoro da tarefa em andamento.")

    def _sync(self) -> None:
        if self._bar is not None:
            self._bar.set_fraction(self._task.progress)
        text = f"{self.status_text()} {self._file_name}".rstrip()
        if self._status.GetLabel() != text:
            self._status.SetLabel(text)
            self.Layout()

    def _on_destroy(self, event: wx.WindowDestroyEvent) -> None:
        if event.GetEventObject() is self:
            self._timer.Stop()
            self._feedback.finish(False)
            self._task.cancel()
        event.Skip()
