import sys
from collections.abc import Callable
from pathlib import Path

import wx

from src.controllers.confirmation import Confirmation, yes_no
from src.controllers.editor_exit import CANCELED_MESSAGE
from src.models.app_log import operation as log_operation
from src.models.errors import INSTALL_TRANSLATION, RESTORE_TRANSLATIONS, user_message
from src.models.update_install import current_program_folder
from src.translator.install import (
    NOTHING_INSTALLED,
    CheckedTranslation,
    TranslationInstallError,
    check_translation,
    install,
    installed_codes,
    is_installed,
    restore,
)
from src.translator.language import N_, _, formatted, reload_if_changed, user_lang_folder
from src.view.confirm_screen import ConfirmScreen
from src.view.file_dialog import INSTALL_TITLE, choose_translation_file

TRANSLATOR_EXE = "tradutor.exe"
RESTORE_TITLE = N_("Restaurar traduções originais")
REPLACE_QUESTION = N_("Já existe uma tradução instalada em {idioma}. Deseja substituir?")
RESTORE_QUESTION = N_("Deseja restaurar as traduções originais? As traduções instaladas serão apagadas.")

FolderSource = Callable[[], Path | None]
Chooser = Callable[[wx.Window], Path | None]


def translator_available(frozen: bool | None = None, folder: Path | None = None) -> bool:
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if not frozen:
        return True
    return ((folder or current_program_folder()) / TRANSLATOR_EXE).is_file()


def _ask(manager, confirmation: Confirmation) -> None:
    manager.push(ConfirmScreen(manager.parent, manager, confirmation))


def _confirmation(manager, title: str, question: str, on_yes: Callable[[], None],
                  values: dict[str, object] | None = None) -> Confirmation:
    def answered(action: Callable[[], None]) -> Callable[[], None]:
        def back() -> None:
            manager.pop()
            wx.CallAfter(action)
        return lambda: wx.CallAfter(back)

    def canceled() -> None:
        manager.speaker.speak(_(CANCELED_MESSAGE))

    return yes_no(title=title, question=question, on_yes=answered(on_yes), on_no=answered(canceled),
                  on_cancel=answered(canceled), default_yes=False, values=values)


def install_translation(manager, user_folder: FolderSource = user_lang_folder,
                        choose: Chooser = choose_translation_file) -> None:
    path = choose(manager.parent.GetTopLevelParent())
    if path is None:
        return
    with log_operation(INSTALL_TRANSLATION):
        try:
            checked = check_translation(path)
        except TranslationInstallError as error:
            manager.announcer.error(user_message(error), INSTALL_TRANSLATION, error)
            return
    folder = user_folder()
    if not is_installed(folder, checked.code):
        _install(manager, folder, checked)
        return
    _ask(manager, _confirmation(manager, INSTALL_TITLE, REPLACE_QUESTION,
                                lambda: _install(manager, folder, checked), {"idioma": checked.name}))


def _install(manager, folder: Path | None, checked: CheckedTranslation) -> None:
    with log_operation(INSTALL_TRANSLATION):
        try:
            install(folder, checked)
        except TranslationInstallError as error:
            manager.announcer.error(user_message(error), INSTALL_TRANSLATION, error)
            return
    reload_if_changed()
    manager.announcer.done(formatted("Tradução em {idioma} instalada.", idioma=checked.name))


def restore_translations(manager, user_folder: FolderSource = user_lang_folder) -> None:
    folder = user_folder()
    if not installed_codes(folder):
        with log_operation(RESTORE_TRANSLATIONS):
            manager.announcer.error(_(NOTHING_INSTALLED), RESTORE_TRANSLATIONS)
        return
    _ask(manager, _confirmation(manager, RESTORE_TITLE, RESTORE_QUESTION, lambda: _restore(manager, folder)))


def _restore(manager, folder: Path | None) -> None:
    with log_operation(RESTORE_TRANSLATIONS):
        try:
            restore(folder)
        except TranslationInstallError as error:
            reload_if_changed()
            manager.announcer.error(user_message(error), RESTORE_TRANSLATIONS, error)
            return
    reload_if_changed()
    manager.announcer.done(_("Traduções originais restauradas."))
