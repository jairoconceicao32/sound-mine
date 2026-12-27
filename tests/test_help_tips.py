import unittest

import wx

from src.models.screen_manager import ScreenManager
from src.models.settings import Settings
from src.view.screen import Screen

_app: wx.App | None = None


def flush() -> None:
    for _ in range(10):
        wx.SafeYield(None, True)


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


class FakeSpeaker:
    screen_reader_active = True

    def speak(self, text: str, interrupt: bool = True) -> None:
        pass


class FakeSounds:
    def play(self, name: str, always: bool = False) -> None:
        pass

    def close(self) -> None:
        pass


class FakeAnnouncer:
    def __init__(self) -> None:
        self.dialogs: list[tuple[str, str]] = []

    def dialog(self, message: str, title: str, icon: int = wx.ICON_INFORMATION) -> None:
        self.dialogs.append((message, title))


class HelpScreen(Screen):
    @property
    def title(self) -> str:
        return "Menu principal"

    def help_lines(self) -> list[str]:
        return ["F1: exibe esta ajuda."]


class HelpTipsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.frame = wx.Frame(None)
        self.announcer = FakeAnnouncer()
        self.settings = Settings()
        self.manager = ScreenManager(self.frame, self.announcer, FakeSpeaker(), FakeSounds(),
                                     "Sound Mine", self.settings)
        self.manager.push(HelpScreen(self.manager.parent, self.manager))

    def tearDown(self) -> None:
        flush()
        if self.frame:
            self.frame.Destroy()
        flush()

    def press_f1(self) -> None:
        event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
        event.SetKeyCode(wx.WXK_F1)
        self.manager._on_char_hook(event)

    def test_tips_are_enabled_by_default(self):
        self.assertIs(Settings().disable_tips, False)

    def test_f1_shows_help_when_tips_are_enabled(self):
        self.press_f1()
        self.assertEqual(self.announcer.dialogs, [("F1: exibe esta ajuda.", "Ajuda - Menu principal")])

    def test_f1_does_nothing_when_tips_are_disabled(self):
        self.settings.disable_tips = True
        self.press_f1()
        self.assertEqual(self.announcer.dialogs, [])


if __name__ == "__main__":
    unittest.main()
