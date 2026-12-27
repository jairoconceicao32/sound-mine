import unittest
from unittest import mock

import wx

from src.controllers.list_model import ListItem, ListModel
from src.controllers.menu_model import Menu, MenuItem
from src.controllers.settings import build_settings_form
from src.models.screen_manager import ScreenManager
from src.models.settings import Settings
from src.view.keys import Command, KeyCommand
from src.view.list_screen import ListScreen
from src.view.menu_screen import MenuScreen
from src.view.screen import Screen
from src.view.settings_screen import ANNOUNCE_DELAY_MS, SettingsScreen
from tests.test_help_tips import FakeAnnouncer, FakeSounds, FakeSpeaker, flush

TITLE = "Sound Mine teste"

_app: wx.App | None = None


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


class BrokenScreen(Screen):
    @property
    def title(self) -> str:
        return "Tela"

    def focus_text(self) -> str | None:
        raise RuntimeError("falha")


class FocusTextTest(unittest.TestCase):
    def setUp(self) -> None:
        self.frame = wx.Frame(None, title=TITLE)
        self.manager = ScreenManager(self.frame, FakeAnnouncer(), FakeSpeaker(), FakeSounds(),
                                     TITLE, Settings())

    def tearDown(self) -> None:
        if self.manager.current is not None:
            self.manager.current.on_deactivate()
        flush()
        self.frame.Destroy()
        flush()

    def push_menu(self) -> MenuScreen:
        items = [MenuItem("A", "Abrir arquivo", lambda: None), MenuItem("S", "Sair", lambda: None)]
        screen = MenuScreen(self.manager.parent, self.manager, Menu("Menu principal", items))
        self.manager.push(screen)
        return screen

    def exposed(self) -> tuple[str, int]:
        accessible = self.manager._focus_sink.GetAccessible()
        return accessible.GetName(0)[1], accessible.GetRole(0)[1]

    def assert_title(self) -> None:
        self.assertEqual(self.exposed(), (TITLE, wx.ROLE_SYSTEM_APPLICATION))

    def test_without_screen_exposes_title(self):
        self.assert_title()

    def test_menu_exposes_title_on_every_option(self):
        menu = self.push_menu()
        self.assert_title()
        menu.handle_command(KeyCommand(Command.DOWN))
        self.assert_title()

    def test_settings_expose_current_item(self):
        self.push_menu()
        form = build_settings_form(self.manager)
        screen = SettingsScreen(self.manager.parent, self.manager, form)
        self.manager.push(screen)
        self.assertEqual(self.exposed(), (form.text_of(form.current()), wx.ROLE_SYSTEM_LISTITEM))
        first = self.exposed()[0]
        screen.handle_command(KeyCommand(Command.DOWN))
        self.assertNotEqual(self.exposed()[0], first)
        self.assertEqual(self.exposed()[0], form.text_of(form.current()))
        screen.handle_command(KeyCommand(Command.NEXT_FIELD))
        self.assertEqual(self.exposed()[0], form.text_of(form.current()))
        self.manager.pop()
        self.assert_title()

    def move_back_from_button(self, reader: bool) -> tuple[SettingsScreen, mock.Mock, mock.Mock]:
        self.push_menu()
        screen = SettingsScreen(self.manager.parent, self.manager, build_settings_form(self.manager))
        self.manager.push(screen)
        screen.handle_command(KeyCommand(Command.NEXT_FIELD))
        screen.handle_command(KeyCommand(Command.NEXT_FIELD))
        self.manager.speaker = mock.Mock(screen_reader_active=reader)
        with mock.patch("src.view.settings_screen.wx.CallLater") as later:
            screen.handle_command(KeyCommand(Command.PREV_FIELD))
        return screen, self.manager.speaker, later

    def test_screen_reader_announces_field_after_native_control_alone(self):
        screen, speaker, later = self.move_back_from_button(reader=True)
        self.assertTrue(self.exposed()[0].startswith("Idioma: "))
        later.assert_not_called()
        speaker.speak.assert_not_called()
        screen.handle_command(KeyCommand(Command.PREV_FIELD))
        speaker.speak.assert_called_once_with("Guia: Geral")

    def test_program_speaks_field_after_native_control_without_screen_reader(self):
        screen, speaker, later = self.move_back_from_button(reader=False)
        later.assert_called_once_with(ANNOUNCE_DELAY_MS, screen._speak_current)

    def push_list(self, main_menu: bool = False) -> ListScreen:
        items = [ListItem("Menu principal: completa", lambda: None), ListItem("Voltar", lambda: None)]
        model = ListModel("Lista", lambda: "Escolha.", lambda: items)
        screen = ListScreen(self.manager.parent, self.manager, model, main_menu=main_menu)
        self.manager.push(screen)
        return screen

    def test_translator_main_list_exposes_title(self):
        screen = self.push_list(main_menu=True)
        screen.handle_command(KeyCommand(Command.DOWN))
        self.assert_title()

    def test_translator_list_exposes_current_item(self):
        screen = self.push_list()
        self.assertEqual(self.exposed(), ("Menu principal: completa", wx.ROLE_SYSTEM_LISTITEM))
        screen.handle_command(KeyCommand(Command.DOWN))
        self.assertEqual(self.exposed()[0], "Voltar")

    def test_failure_exposes_title(self):
        self.manager.push(BrokenScreen(self.manager.parent, self.manager))
        with self.assertLogs("src.view.screen", "ERROR"):
            self.assert_title()


if __name__ == "__main__":
    unittest.main()
