import logging
import sys
from collections.abc import Callable
from pathlib import Path

from src.controllers.confirmation import yes_no
from src.models.desktop_shortcut import (
    SHORTCUT_NAME,
    ShortcutFailure,
    create_shortcut,
    desktop_folder,
    remove_if_points_to,
    same_path,
)
from src.models.errors import CREATE_SHORTCUT
from src.models.shortcut_record import ShortcutRecordError, read_folder, record_path, write_folder
from src.translator.language import N_, _
from src.view.confirm_screen import ConfirmScreen

logger = logging.getLogger(__name__)

SHORTCUT_TITLE = N_("Atalho na área de trabalho")
SHORTCUT_QUESTION = N_("Deseja criar um atalho do Sound Mine na área de trabalho?")
SHORTCUT_CREATED = N_("Atalho criado na área de trabalho.")
SHORTCUT_FAILED = N_("Não foi possível criar o atalho na área de trabalho.")


class ShortcutOffer:
    def __init__(self, manager, frozen: bool | None = None, program: Path | None = None,
                 record: Path | None = None, desktop: Callable[[], Path] = desktop_folder) -> None:
        self._manager = manager
        self._frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
        self._program = program or Path(sys.executable)
        self._record = record if record is not None else record_path()
        self._desktop = desktop

    def run(self, on_done: Callable[[], None]) -> None:
        if not self._frozen or self._record is None:
            on_done()
            return
        folder = self._program.parent
        previous = self._previous_folder()
        if previous is not None and same_path(previous, folder):
            on_done()
            return
        try:
            link = self._desktop() / SHORTCUT_NAME
        except ShortcutFailure as error:
            logger.warning("Atalho não oferecido: %s", error)
            on_done()
            return
        if previous is not None:
            self._remove_old(link, previous / self._program.name)
        self._ask(link, folder, on_done)

    def _previous_folder(self) -> Path | None:
        try:
            return read_folder(self._record)
        except ShortcutRecordError as error:
            logger.warning("%s", error)
            return None

    def _remove_old(self, link: Path, old_program: Path) -> None:
        try:
            if remove_if_points_to(link, old_program):
                logger.info("Atalho antigo apagado da área de trabalho: %s", link)
        except ShortcutFailure as error:
            logger.warning("Atalho antigo não apagado: %s", error)

    def _ask(self, link: Path, folder: Path, on_done: Callable[[], None]) -> None:
        manager = self._manager

        def finish() -> None:
            try:
                write_folder(self._record, folder)
            except ShortcutRecordError as error:
                logger.warning("%s", error)
            on_done()

        def accept() -> None:
            try:
                create_shortcut(link, self._program)
            except ShortcutFailure as error:
                logger.warning("%s", error)
                manager.announcer.error(_(SHORTCUT_FAILED), CREATE_SHORTCUT, error)
            else:
                logger.info("Atalho criado na área de trabalho: %s", link)
                manager.announcer.done(_(SHORTCUT_CREATED))
            finish()

        confirmation = yes_no(SHORTCUT_TITLE, SHORTCUT_QUESTION, accept, finish, finish)
        manager.replace(ConfirmScreen(manager.parent, manager, confirmation))
