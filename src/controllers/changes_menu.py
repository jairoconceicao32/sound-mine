import wx

from src.controllers.list_model import ListItem, ListModel
from src.controllers.menu_model import Menu, MenuItem
from src.models.changelog import ChangelogError, VersionChanges, read_changelog
from src.models.errors import READ_CHANGES, user_message
from src.translator.language import N_, _, current_language, formatted
from src.view.list_screen import ListScreen
from src.view.menu_screen import MenuScreen
from src.view.notes_screen import NotesScreen

CHANGES_TITLE = N_("Mudanças recentes")
HISTORY_TITLE = N_("Histórico de mudanças")
CLOSE_HELP = N_("Esc ou o botão Fechar: volta à tela anterior.")


def open_changes_menu(manager) -> None:
    manager.push(MenuScreen(manager.parent, manager, build_changes_menu(manager)))


def build_changes_menu(manager) -> Menu:
    return Menu(
        title=CHANGES_TITLE,
        intro=N_(
            "Mudanças recentes. Use as setas para cima e para baixo para navegar "
            "entre as opções. Enter ativa uma opção."
        ),
        items=[
            MenuItem("U", N_("Última versão"), lambda: _open_latest(manager)),
            MenuItem("H", N_("Histórico de mudanças"), lambda: _open_history(manager)),
        ],
        has_help=True,
    )


def _load(manager) -> tuple[VersionChanges, ...]:
    try:
        return read_changelog(current_language())
    except ChangelogError as error:
        manager.announcer.error(user_message(error), READ_CHANGES, error)
        return ()


def _open_latest(manager) -> None:
    changes = _load(manager)
    if changes:
        _open_version(manager, changes[0])


def _open_history(manager) -> None:
    changes = _load(manager)
    if not changes:
        return

    def intro() -> str:
        if manager.settings.disable_tips:
            return _(HISTORY_TITLE)
        return _("Histórico de mudanças. Use as setas para cima e para baixo para escolher a versão. "
                 "Enter abre as mudanças da versão.")

    def items() -> list[ListItem]:
        return [ListItem(formatted("Versão {versão}", versão=change.version),
                         lambda change=change: _open_version(manager, change))
                for change in changes]

    manager.push(ListScreen(manager.parent, manager, ListModel(_(HISTORY_TITLE), intro, items)))


def _open_version(manager, change: VersionChanges) -> None:
    def close() -> None:
        if screen and manager.current is screen:
            manager.pop()

    title = formatted("Mudanças da versão {versão}", versão=change.version)
    screen = NotesScreen(manager.parent, manager, title, change.text,
                         lambda: wx.CallAfter(close), CLOSE_HELP)
    manager.push(screen)
