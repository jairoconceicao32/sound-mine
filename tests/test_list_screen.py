import unittest

import wx

from src.controllers.list_model import ListDefinitionError, ListItem, ListModel
from src.view.keys import Command, KeyCommand
from src.view.list_screen import ListScreen
from tests.test_exit_flow import ScreenFlowCase, flush, setUpModule


def noop() -> None:
    pass


def make_model(labels: list[str], actions: dict | None = None) -> ListModel:
    actions = actions or {}
    return ListModel("Lista", lambda: "Escolha um item.",
                     lambda: [ListItem(label, actions.get(label, noop)) for label in labels])


class ListModelTests(unittest.TestCase):
    def setUp(self):
        self.model = make_model(["Abrir", "Árvore", "Bola", "Casa"])
        self.model.refresh()

    def test_move_and_select_stop_at_ends(self):
        self.assertFalse(self.model.move(-1))
        self.assertTrue(self.model.move(1))
        self.assertEqual(self.model.current().label, "Árvore")
        self.assertTrue(self.model.select(3))
        self.assertFalse(self.model.move(1))

    def test_letter_finds_next_item_ignoring_accents_and_wraps(self):
        self.assertEqual(self.model.index_for_letter("a"), 1)
        self.model.select(1)
        self.assertEqual(self.model.index_for_letter("A"), 0)
        self.assertEqual(self.model.index_for_letter("c"), 3)
        self.assertIsNone(self.model.index_for_letter("z"))
        self.assertIsNone(self.model.index_for_letter(None))

    def test_refresh_keeps_index_inside_list(self):
        labels = ["A", "B", "C"]
        model = make_model(labels)
        model.refresh()
        model.select(2)
        labels.pop()
        model.refresh()
        self.assertEqual(model.index, 1)

    def test_notice_is_taken_once(self):
        self.model.notice = "Fim da lista."
        self.assertEqual(self.model.take_notice(), "Fim da lista.")
        self.assertIsNone(self.model.take_notice())

    def test_rejects_empty_list_and_invalid_items(self):
        with self.assertRaises(ListDefinitionError):
            make_model([]).refresh()
        with self.assertRaises(ListDefinitionError):
            ListItem(" ", noop)
        with self.assertRaises(ListDefinitionError):
            ListItem("X", None)
        with self.assertRaises(ListDefinitionError):
            ListModel("", lambda: "", lambda: [])


class ListScreenTests(ScreenFlowCase):
    def open_list(self, labels: list[str], actions: dict | None = None) -> ListScreen:
        screen = ListScreen(self.manager.parent, self.manager, make_model(labels, actions))
        self.manager.push(screen)
        return screen

    def press(self, screen: ListScreen, command: Command, char: str | None = None) -> None:
        self.assertTrue(screen.handle_command(KeyCommand(command, char)))

    def test_opening_speaks_intro_then_item(self):
        self.open_list(["Abrir", "Sair"])
        self.assertEqual(self.log[-2:], ["fala: Escolha um item.", "fala: Abrir"])

    def test_notice_is_spoken_first(self):
        model = make_model(["Abrir"])
        model.notice = "Fim da lista."
        self.manager.push(ListScreen(self.manager.parent, self.manager, model))
        self.assertEqual(self.log[-3:], ["fala: Fim da lista.", "fala: Escolha um item.", "fala: Abrir"])

    def test_navigation_keys(self):
        screen = self.open_list(["Abrir", "Bola", "Casa"])
        self.log.clear()
        self.press(screen, Command.END)
        self.press(screen, Command.HOME)
        self.press(screen, Command.DOWN)
        self.press(screen, Command.LETTER, "C")
        self.assertEqual(self.log, ["fala: Casa", "fala: Abrir", "fala: Bola", "fala: Casa"])
        self.assertEqual(screen.model.index, 2)

    def test_enter_runs_item_and_refreshes(self):
        ran = []
        screen = self.open_list(["Abrir", "Sair"], {"Sair": lambda: ran.append("sair")})
        self.press(screen, Command.DOWN)
        self.press(screen, Command.ACTIVATE)
        self.assertEqual(ran, ["sair"])

    def test_error_in_item_is_reported(self):
        def fail() -> None:
            raise RuntimeError("falha")

        screen = self.open_list(["Abrir"], {"Abrir": fail})
        with self.assertLogs("src.view.list_screen", "ERROR"):
            self.press(screen, Command.ACTIVATE)
        self.assertTrue(any(line.startswith("erro [executar a opção]") for line in self.log))

    def test_escape_returns_to_previous_screen(self):
        self.open_list(["Abrir"])
        self.manager._on_char_hook(FakeKey(wx.WXK_ESCAPE))
        flush()
        self.assertIs(self.manager.current, self.main_menu)

    def test_help_lists_keys(self):
        screen = self.open_list(["Abrir"])
        self.assertIn("Home e End: vão para o primeiro e para o último item.", screen.help_lines())


class FakeKey:
    def __init__(self, code: int) -> None:
        self._code = code

    def GetKeyCode(self) -> int:
        return self._code

    def AltDown(self) -> bool:
        return False

    def ControlDown(self) -> bool:
        return False

    def ShiftDown(self) -> bool:
        return False

    def HasModifiers(self) -> bool:
        return False

    def GetUnicodeKey(self) -> int:
        return wx.WXK_NONE

    def Skip(self) -> None:
        pass


if __name__ == "__main__":
    unittest.main()
