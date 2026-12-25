import wx

from src.models.audio_player import VOLUME_STEP
from src.models.selection import MarkEvent, Selection
from src.translator.language import N_, _, formatted
from src.view.keys import Command, KeyCommand
from src.view.playback import END_TEXT, SEEK_SECONDS, WAITING_TEXT, PlaybackControl
from src.view.screen import Screen

MARK_KEY = "M"
DOUBLE_PRESS_MS = 500
REFRESH_MS = 100
PLAYER_KEYS_TEXT = N_(
    "Espaço: tocar ou pausar   Setas para os lados: 100 milissegundos   Home: início   End: fim   "
    "M: início e fim da seleção   M duas vezes: desfaz a seleção   F2: tempo   F3 e F4: volume   "
    "Esc: volta ao editor"
)


def spoken_time(seconds: float) -> str:
    hours, remainder = divmod(int(seconds), 3600)
    minutes, secs = divmod(remainder, 60)

    parts = []

    if hours:
        parts.append(formatted("{quantidade} hora" if hours == 1 else "{quantidade} horas", quantidade=hours))

    if minutes or hours:
        parts.append(formatted("{quantidade} minuto" if minutes == 1 else "{quantidade} minutos",
                               quantidade=minutes))

    if secs or not parts:
        parts.append(formatted("{quantidade} segundo" if secs == 1 else "{quantidade} segundos",
                               quantidade=secs))

    text = parts[0]
    for part in parts[1:]:
        text = formatted("{primeiro} e {segundo}", primeiro=text, segundo=part)
    return text


def selection_length(seconds: float) -> str:
    if seconds < 1:
        return _("menos de 1 segundo")
    return spoken_time(seconds)


def mark_message(event: MarkEvent, selection: Selection, rate: int) -> str:
    match event:
        case MarkEvent.STARTED:
            return formatted("Início da seleção em {tempo}.", tempo=spoken_time(selection.start / rate))
        case MarkEvent.RESTARTED:
            return formatted("Nova seleção iniciada em {tempo}.", tempo=spoken_time(selection.start / rate))
        case MarkEvent.COMPLETED:
            start, end = selection.frames
            return formatted("Fim da seleção em {tempo}. Trecho de {duração} selecionado.",
                             tempo=spoken_time(end / rate), duração=selection_length((end - start) / rate))
        case MarkEvent.SAME_POSITION:
            return _("O fim da seleção precisa ser diferente do início.")
        case MarkEvent.CANCELED:
            return _("Seleção desfeita.")
    return _("Não há seleção para desfazer.")


def clock_time(seconds: float) -> str:
    hours, remainder = divmod(int(seconds), 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


class PlayerScreen(Screen):
    def __init__(self, parent: wx.Window, manager, player) -> None:
        super().__init__(parent, manager)
        self._player = player
        self._control = PlaybackControl(manager, player)
        self._was_playing = False
        self._status = wx.StaticText(self, label="")
        self._output = wx.StaticText(self, label="")
        self._keys = wx.StaticText(self, label=_(PLAYER_KEYS_TEXT))
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(self._status, 0, wx.ALL, 10)
        sizer.Add(self._output, 0, wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self._keys, 0, wx.ALL, 10)
        self.SetSizer(sizer)
        self._timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_timer, self._timer)
        self._pending_mark: int | None = None
        self._mark_call: wx.CallLater | None = None

    @property
    def title(self) -> str:
        return _("Player")

    def on_activate(self) -> None:
        if self._control.play() and self._player.waiting:
            self.manager.speaker.speak(_(WAITING_TEXT))
        self._sync()
        self._timer.Start(REFRESH_MS)

    def output_changed(self) -> None:
        self._sync()

    def on_deactivate(self) -> None:
        if self.manager.current is not self:
            self._finish_mark()
            self._timer.Stop()

    def handle_command(self, command: KeyCommand) -> bool:
        match command.command:
            case Command.HELP:
                return False
            case Command.BACK:
                self._finish_mark()
                self._timer.Stop()
                self._player.pause()
                self.manager.pop()
                return True
            case Command.LETTER if command.char == MARK_KEY:
                if not command.repeat:
                    self._on_mark()
            case Command.TIME:
                self.manager.speaker.speak(formatted("{posição} de {duração}",
                                                     posição=spoken_time(self._player.position()),
                                                     duração=spoken_time(self._player.duration)))
            case Command.VOLUME_DOWN | Command.VOLUME_UP:
                step = VOLUME_STEP if command.command is Command.VOLUME_UP else -VOLUME_STEP
                volume = self._player.change_volume(step)
                self.manager.speaker.speak(formatted("Volume {volume}%", volume=volume))
            case _:
                self._control.handle(command)
        self._sync()
        return True

    def help_lines(self) -> list[str]:
        return [
            _("Player:"),
            _("Espaço: toca ou pausa o arquivo."),
            formatted("Seta para a esquerda: volta {milissegundos} milissegundos.", milissegundos=round(SEEK_SECONDS * 1000)),
            formatted("Seta para a direita: avança {milissegundos} milissegundos.", milissegundos=round(SEEK_SECONDS * 1000)),
            _("Home: vai para o início do som."),
            _("End: vai para o fim do som."),
            _("M: marca o início da seleção na posição atual. Pressionado de novo, marca o fim."),
            _("M duas vezes seguidas: desfaz a seleção."),
            _("A seleção é usada pelos efeitos e por Remover a seleção."),
            _("F2: informa o tempo de reprodução."),
            _("F3: diminui o volume."),
            _("F4: aumenta o volume."),
            _("Esc: pausa e volta ao editor."),
            _("F1: exibe esta ajuda."),
            "",
            _("Enquanto o player está aberto, o menu de edição fica bloqueado."),
        ]

    def _on_mark(self) -> None:
        if self._pending_mark is not None:
            self._cancel_mark_call()
            self._pending_mark = None
            event = self._player.cancel_selection()
            self.manager.speaker.speak(mark_message(event, self._player.selection, self._player.rate))
            return
        self._pending_mark = self._player.cursor_frame
        self._mark_call = wx.CallLater(DOUBLE_PRESS_MS, self._finish_mark)

    def _cancel_mark_call(self) -> None:
        if self._mark_call is not None:
            self._mark_call.Stop()
            self._mark_call = None

    def _finish_mark(self) -> None:
        self._cancel_mark_call()
        frame, self._pending_mark = self._pending_mark, None
        if frame is None or not self:
            return
        selection, event = self._player.mark(frame)
        self.manager.speaker.speak(mark_message(event, selection, self._player.rate))

    def _on_timer(self, event: wx.TimerEvent) -> None:
        was_playing = self._was_playing
        self._sync()
        if was_playing and not self._was_playing and self._player.position() >= self._player.duration:
            self.manager.speaker.speak(_(END_TEXT))

    def _sync(self) -> None:
        player = self._player
        self._was_playing = player.playing
        state = self._control.state_text(self._was_playing)
        text = formatted("{arquivo} - {estado} - {posição} de {duração} - Volume {volume}%",
                         arquivo=player.file_name, estado=state, posição=clock_time(player.position()),
                         duração=clock_time(player.duration), volume=player.volume)
        output = self.manager.output_status
        if self._status.GetLabel() != text or self._output.GetLabel() != output:
            self._status.SetLabel(text)
            self._output.SetLabel(output)
            self.Layout()
