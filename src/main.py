import wx

from src.controllers.main_menu import build_main_menu
from src.controllers.settings import load_startup_settings
from src.models.app_log import setup_logging
from src.models.audio_output import OutputCoordinator
from src.models.errors import START_SPEECH
from src.models.screen_manager import ScreenManager
from src.models.settings import Settings
from src.translator.language import reload_if_changed
from src.view.announcer import Announcer
from src.view.interface_sounds import InterfaceSounds
from src.view.menu_screen import MenuScreen
from src.view.speaker import Speaker
from src.view.startup_screen import StartupScreen

TRANSLATION_CHECK_MS = 2000


def main(version: str):
    app = wx.App(False)
    frame = wx.Frame(None, title=version, size=(500, 400))
    speaker = Speaker()
    setup_logging(version, speaker.available)
    outputs = OutputCoordinator()
    sounds = InterfaceSounds(outputs=outputs)
    announcer = Announcer(frame, speaker, version)
    manager = ScreenManager(frame, announcer, speaker, sounds, version, Settings(), outputs)

    frame.Centre()
    frame.Show()
    if not speaker.available:
        announcer.error(
            "A fala pelo leitor de tela não está disponível. "
            "Instale as dependências com: python -m pip install -r requirements.txt",
            START_SPEECH,
        )
    load_startup_settings(manager)
    translation_timer = wx.Timer(frame)
    frame.Bind(wx.EVT_TIMER, lambda event: reload_if_changed(), translation_timer)
    translation_timer.Start(TRANSLATION_CHECK_MS)

    def open_main_menu() -> None:
        manager.replace(MenuScreen(manager.parent, manager, build_main_menu(manager)))

    manager.push(StartupScreen(manager.parent, manager, open_main_menu))

    app.MainLoop()
