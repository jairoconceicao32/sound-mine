from collections.abc import Callable

from src.controllers.changes_menu import open_changes_menu
from src.controllers.editor_menu import open_editor
from src.controllers.menu_model import Menu, MenuItem
from src.controllers.settings import build_settings_form
from src.models.app_log import operation as log_operation
from src.models.audio_player import AudioLoadError, AudioPlayer
from src.models.errors import OPEN_FILE, user_message
from src.translator.language import N_
from src.view.file_dialog import choose_audio_file
from src.view.settings_screen import SettingsScreen


def build_main_menu(manager, check_updates: Callable[[], None] | None = None) -> Menu:
    def open_file() -> None:
        path = choose_audio_file(manager.parent.GetTopLevelParent())
        if path is None:
            return
        with log_operation(OPEN_FILE, path):
            try:
                player = AudioPlayer(path, manager.settings.memory_mb, manager.outputs,
                                     manager.settings.large_file_editing)
            except AudioLoadError as error:
                manager.announcer.error(user_message(error), OPEN_FILE, error)
                return
        open_editor(manager, player)

    def open_settings() -> None:
        manager.push(SettingsScreen(manager.parent, manager, build_settings_form(manager)))
    items = [
        MenuItem("A", N_("Abrir arquivo"), open_file),
        MenuItem("C", N_("Configurações"), open_settings),
        MenuItem("M", N_("Mudanças recentes"), lambda: open_changes_menu(manager)),
    ]
    if check_updates is not None:
        items.append(MenuItem("V", N_("Verificar atualizações"), check_updates))
    items.append(MenuItem("S", N_("Sair"), manager.close))
    return Menu(
        title=N_("Menu principal"),
        intro=N_(
            "Menu principal. Use as setas para cima e para baixo para navegar "
            "entre as opções do programa. Enter ativa uma opção."
        ),
        items=items,
    )
