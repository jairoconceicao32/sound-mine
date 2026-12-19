import wx

from src.models.audio_player import VOLUME_STEP
from src.translator.language import N_, _, formatted
from src.view.keys import Command, KeyCommand
from src.view.playback import END_TEXT, SEEK_SECONDS, WAITING_TEXT, PlaybackControl
from src.view.screen import Screen

MARK_KEY = "M"
REFRESH_MS = 100
PLAYER_KEYS_TEXT = N_(
    "Espaço: tocar ou pausar   Setas para os lados: 100 milissegundos   "
    "Home: início   End: fim   M: memorizar ponto   F2: tempo   F3 e F4: volume   Esc: volta ao editor"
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
            self._timer.Stop()

    def handle_command(self, command: KeyCommand) -> bool:
        match command.command:
            case Command.HELP:
                return False
            case Command.BACK:
                self._timer.Stop()
                self._player.pause()
                self.manager.pop()
                return True
            case Command.LETTER if command.char == MARK_KEY:
                position = self._player.mark()
                self.manager.speaker.speak(formatted("Ponto memorizado em {tempo}", tempo=spoken_time(position)))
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
            _("M: memoriza a posição atual, usada em Remover entre o cursor e o ponto memorizado."),
            _("F2: informa o tempo de reprodução."),
            _("F3: diminui o volume."),
            _("F4: aumenta o volume."),
            _("Esc: pausa e volta ao editor."),
            _("F1: exibe esta ajuda."),
            "",
            _("Enquanto o player está aberto, o menu de edição fica bloqueado."),
        ]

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
