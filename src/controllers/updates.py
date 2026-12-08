import logging
import threading
import time
import weakref
from collections.abc import Callable
from enum import Enum
from pathlib import Path

import wx

from src.controllers.confirmation import NO, YES, Confirmation, ConfirmOption, yes_no
from src.models.app_log import operation as log_operation
from src.models.audio_save import SaveCanceled
from src.models.errors import CHECK_UPDATES, UPDATE_PROGRAM
from src.models.save_feedback import percent
from src.models.save_task import SaveTask
from src.models.update_check import (
    Asset,
    CheckFailure,
    Release,
    UpdateCheckError,
    available_update,
    parse_version,
)
from src.models.update_download import DownloadFailure, UpdateDownloadError, download, is_intact
from src.models.update_install import (
    InstallKind,
    Pending,
    PendingResult,
    UpdateInstallError,
    clear_folder,
    current_program_folder,
    has_marker,
    install_kind,
    launch,
    pending_result,
    read_pending,
    update_folder,
    write_pending,
)
from src.models.update_portable import (
    PortableFailure,
    PortableUpdateError,
    extract,
    is_writable,
    remove_backups,
    staging_folder,
    start_apply,
)
from src.translator.language import N_, _, formatted
from src.view.confirm_screen import ConfirmScreen
from src.view.notes_screen import NotesScreen
from src.view.save_screen import SaveScreen, TaskTexts

logger = logging.getLogger(__name__)

UPDATE_TITLE = N_("Atualização do Sound Mine")
CHECKING_TEXT = N_("Verificando atualizações.")
ALREADY_CHECKING_TEXT = N_("A verificação de atualizações já está em andamento.")
UP_TO_DATE_TEXT = N_("Você já está usando a versão mais recente do Sound Mine.")
OFFER_INSTALL = N_("Uma nova versão do programa está disponível para download. Deseja baixar e instalar agora?")
NOTES_OPTION = N_("Conferir novidades")
NOTES_TITLE = N_("Novidades da versão {versão}")
NO_NOTES_TEXT = N_("Nenhuma novidade foi informada para esta versão.")
NOTES_INDEX = 2
CLOSING_TEXT = N_(
    "Download concluído. O Sound Mine será fechado para instalar a versão {versão} "
    "e abrirá de novo ao terminar."
)
UPDATED_TEXT = N_("O programa foi atualizado.")
CLOSING_PORTABLE_TEXT = N_(
    "Download concluído. O Sound Mine será fechado para aplicar a nova versão e abrirá de novo ao terminar."
)
APPLY_FAILED_TEXT = N_("Não foi possível aplicar a nova versão. Nada foi alterado no Sound Mine.")
PORTABLE_DOWNLOAD_SHARE = 0.8
CHECK_SPEECH_GAP_MS = 1500
RETRY_TEXT = N_(
    "A atualização para a versão {versão} não foi concluída. Deseja tentar instalar novamente?"
)
DOWNLOAD_CANCELED_TEXT = N_("Download cancelado. Nada foi instalado.")
DOWNLOAD_TITLE = N_("Baixando a atualização")
DOWNLOADING_TEXT = N_("Baixando a atualização.")
DOWNLOAD_CANCELING_TEXT = N_("Cancelando o download.")
DOWNLOAD_CLOSE_REFUSED_TEXT = N_("Download em andamento. Aguarde o término ou pressione Esc para cancelar.")
DOWNLOAD_KEYS_TEXT = N_("Espaço: progresso   Esc: cancelar o download   F1: ajuda")
DOWNLOAD_HELP = (
    N_("Espaço: informa o andamento do download."),
    N_("Esc: cancela o download. Nada é instalado."),
    N_("F1: exibe esta ajuda."),
    "",
    N_("O andamento em porcentagem é informado apenas quando o download é demorado."),
    N_("O Sound Mine não pode ser fechado enquanto a atualização está sendo baixada."),
)
CHECK_MESSAGES = {
    CheckFailure.CONNECTION: N_(
        "Não foi possível verificar as atualizações. Confira a conexão com a internet e tente novamente."),
    CheckFailure.SERVICE: N_(
        "O serviço de atualizações não respondeu corretamente. Tente novamente mais tarde."),
    CheckFailure.INVALID: N_(
        "As informações da nova versão estão incompletas ou inválidas. Tente novamente mais tarde."),
}
DOWNLOAD_MESSAGES = {
    DownloadFailure.CONNECTION: N_(
        "O download da atualização foi interrompido. Confira a conexão com a internet e tente novamente."),
    DownloadFailure.SERVICE: N_(
        "O serviço de atualizações não respondeu corretamente. Tente novamente mais tarde."),
    DownloadFailure.INTEGRITY: N_(
        "O arquivo baixado está danificado e foi descartado. Nada foi instalado. Tente novamente."),
    DownloadFailure.DISK: N_(
        "Não foi possível gravar a atualização no computador. Confira o espaço livre no disco "
        "e tente novamente."),
}
DOWNLOAD_FAILED_TEXT = N_("Não foi possível baixar a atualização. Tente novamente.")
INSTALL_FAILED_TEXT = N_("Não foi possível iniciar a instalação da atualização. Nada foi alterado no Sound Mine.")
PORTABLE_MESSAGES = {
    PortableFailure.INVALID: N_(
        "O pacote da nova versão é inválido e foi descartado. Nada foi alterado no Sound Mine."),
    PortableFailure.DISK: N_(
        "Não foi possível gravar a atualização no computador. Confira o espaço livre no disco "
        "e tente novamente."),
    PortableFailure.APPLY: N_("Não foi possível aplicar a nova versão. Nada foi alterado no Sound Mine."),
}
PREPARE_TITLE = N_("Preparando a atualização")
PREPARING_TEXT = N_("Preparando a atualização.")
PREPARE_CANCELING_TEXT = N_("Cancelando a preparação da atualização.")
PREPARE_CLOSE_REFUSED_TEXT = N_(
    "Preparação da atualização em andamento. Aguarde o término ou pressione Esc para cancelar.")
PREPARE_KEYS_TEXT = N_("Espaço: progresso   Esc: cancelar   F1: ajuda")
PREPARE_HELP = (
    N_("Espaço: informa o andamento da preparação."),
    N_("Esc: cancela a preparação. Nada é alterado no Sound Mine."),
    N_("F1: exibe esta ajuda."),
)


def download_progress_text(fraction: float) -> str:
    return formatted("Baixando: {porcentagem} por cento.", porcentagem=percent(fraction))


def prepare_progress_text(fraction: float) -> str:
    return formatted("Preparando: {porcentagem} por cento.", porcentagem=percent(fraction))


DOWNLOAD_TEXTS = TaskTexts(DOWNLOAD_TITLE, DOWNLOADING_TEXT, DOWNLOAD_CANCELING_TEXT,
                           DOWNLOAD_CLOSE_REFUSED_TEXT, DOWNLOAD_KEYS_TEXT, DOWNLOAD_HELP,
                           download_progress_text)
PREPARE_TEXTS = TaskTexts(PREPARE_TITLE, PREPARING_TEXT, PREPARE_CANCELING_TEXT,
                          PREPARE_CLOSE_REFUSED_TEXT, PREPARE_KEYS_TEXT, PREPARE_HELP,
                          prepare_progress_text)


def run_in_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="sound-mine-update-check", daemon=True).start()


def call_later(delay_ms: int, action: Callable[[], None]) -> None:
    wx.CallLater(delay_ms, action)


def schedule_on_ui(action: Callable[[], None]) -> None:
    try:
        wx.CallAfter(action)
    except Exception:
        logger.warning("O programa foi fechado antes do fim da verificação de atualizações.")


class UpdateMode(Enum):
    INSTALLER = "instalador"
    PORTABLE = "portatil"


class Updates:
    def __init__(self, manager, installed: str,
                 check: Callable[[str], Release | None] = available_update,
                 kind: Callable[[], InstallKind] = install_kind,
                 folder: Callable[[], Path | None] = update_folder,
                 background: Callable[[Callable[[], None]], None] = run_in_thread,
                 schedule: Callable[[Callable[[], None]], None] = schedule_on_ui,
                 install: Callable[[Path], None] = launch,
                 program: Callable[[], Path] = current_program_folder,
                 writable: Callable[[Path], bool] = is_writable,
                 apply_portable: Callable[[Path, Path], None] = start_apply,
                 later: Callable[[int, Callable[[], None]], None] = call_later,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if parse_version(installed) is None:
            raise ValueError(f"Versão instalada inválida: {installed!r}")
        self._manager = manager
        self._installed = installed
        self._check = check
        self._kind = kind
        self._folder = folder
        self._background = background
        self._schedule = schedule
        self._install = install
        self._program = program
        self._writable = writable
        self._apply_portable = apply_portable
        self._later = later
        self._clock = clock
        self._check_started = 0.0
        self._menu = None
        self._started = False
        self._checking = False
        self._offer: Release | None = None

    @property
    def checking(self) -> bool:
        return self._checking

    def main_menu_shown(self) -> None:
        self._menu = self._manager.current
        if not self._started:
            self._started = True
            self._start()
            return
        if self._offer is not None:
            release, self._offer = self._offer, None
            self._offer_update(release)

    def check_now(self) -> None:
        if self._checking:
            self._manager.speaker.speak(_(ALREADY_CHECKING_TEXT))
            return
        self._manager.speaker.speak(_(CHECKING_TEXT))
        self._check_started = self._clock()
        self._run_check(manual=True)

    def _start(self) -> None:
        folder = self._folder()
        kind = self._kind()
        if kind is InstallKind.SOURCE:
            pass
        elif has_marker(folder):
            pending = read_pending(folder)
            if pending is not None and pending.portable == (kind is InstallKind.PORTABLE):
                self._resolve_pending(pending, folder)
                return
            clear_folder(folder)
        elif folder is not None and folder.exists():
            clear_folder(folder)
        if kind is InstallKind.PORTABLE:
            remove_backups(self._program())
        if not self._manager.settings.disable_update_check:
            self._run_check(manual=False)

    def _run_check(self, manual: bool) -> None:
        self._checking = True

        def work() -> None:
            try:
                release, error = self._check(self._installed), None
            except Exception as caught:
                release, error = None, caught
            self._schedule(lambda: self._checked(manual, release, error))

        self._background(work)

    def _on_main_menu(self) -> bool:
        return self._menu is not None and self._manager.current is self._menu

    def _checked(self, manual: bool, release: Release | None, error: BaseException | None) -> None:
        if manual:
            elapsed_ms = (self._clock() - self._check_started) * 1000
            delay_ms = round(CHECK_SPEECH_GAP_MS - elapsed_ms)
            if delay_ms > 0:
                self._later(delay_ms, lambda: self._deliver(manual, release, error))
                return
        self._deliver(manual, release, error)

    def _deliver(self, manual: bool, release: Release | None, error: BaseException | None) -> None:
        self._checking = False
        if error is not None:
            if not isinstance(error, UpdateCheckError):
                logger.error("Falha inesperada ao verificar atualizações.", exc_info=error)
            else:
                logger.warning("Falha ao verificar atualizações: %s", error)
            if manual:
                failure = error.failure if isinstance(error, UpdateCheckError) else CheckFailure.SERVICE
                self._manager.announcer.error(_(CHECK_MESSAGES[failure]), CHECK_UPDATES, error)
            return
        if release is None:
            if manual:
                self._manager.speaker.speak(_(UP_TO_DATE_TEXT), interrupt=False)
            return
        logger.info("Nova versão disponível: %s", release.version_text)
        if manual or self._on_main_menu():
            self._offer_update(release)
        else:
            self._offer = release

    def _mode(self, release: Release) -> UpdateMode | None:
        if self._folder() is None:
            return None
        kind = self._kind()
        if kind is InstallKind.INSTALLED:
            return UpdateMode.INSTALLER
        if kind is InstallKind.PORTABLE and release.portable is not None and self._writable(self._program()):
            return UpdateMode.PORTABLE
        return None

    def _confirm(self, question: str, values: dict, on_yes: Callable[[], None],
                 on_no: Callable[[], None] | None = None) -> None:
        manager = self._manager
        on_no = on_no or manager.pop
        confirmation = yes_no(UPDATE_TITLE, question, on_yes, on_no, on_no, values=values)
        manager.push(ConfirmScreen(manager.parent, manager, confirmation))

    def _offer_update(self, release: Release, initial_index: int = 0, replace: bool = False) -> None:
        manager = self._manager
        mode = self._mode(release)
        if mode is None:
            logger.info("A versão %s não pode ser instalada automaticamente nesta cópia do programa.",
                        release.version_text)
            return

        def accept() -> None:
            self._download(release, mode)

        def show_notes() -> None:
            self._schedule(lambda: self._show_notes(release))

        confirmation = Confirmation(
            title=UPDATE_TITLE,
            question=OFFER_INSTALL,
            options=(ConfirmOption(YES, accept), ConfirmOption(NO, manager.pop),
                     ConfirmOption(NOTES_OPTION, show_notes)),
            on_cancel=manager.pop,
            initial_index=initial_index,
        )
        screen = ConfirmScreen(manager.parent, manager, confirmation)
        if replace:
            manager.replace(screen)
        else:
            manager.push(screen)

    def _show_notes(self, release: Release) -> None:
        manager = self._manager

        def back() -> None:
            self._schedule(lambda: self._offer_update(release, NOTES_INDEX, replace=True))

        title = formatted(NOTES_TITLE, versão=release.version_text)
        notes = release.notes or _(NO_NOTES_TEXT)
        manager.replace(NotesScreen(manager.parent, manager, title, notes, back))

    def _run_task(self, work: Callable, texts: TaskTexts, on_success: Callable[[object], None],
                  folder: Path, replace: bool) -> None:
        manager = self._manager

        def finished(result: object, error: BaseException | None) -> None:
            screen = screen_ref()
            if screen is None or not screen:
                return
            screen.finish(error is None)
            manager.pop_through(screen)
            if isinstance(error, SaveCanceled):
                clear_folder(folder)
                manager.speaker.speak(_(DOWNLOAD_CANCELED_TEXT))
                return
            if error is not None:
                clear_folder(folder)
                manager.announcer.error(_(failure_message(error)), UPDATE_PROGRAM, error)
                return
            on_success(result)

        task = SaveTask(work, finished, self._schedule)
        screen = SaveScreen(manager.parent, manager, task, "", texts, show_bar=True)
        screen_ref = weakref.ref(screen)
        if replace:
            manager.replace(screen)
        else:
            manager.push(screen)
        task.start()

    def _download(self, release: Release, mode: UpdateMode) -> None:
        folder = self._folder()
        portable = mode is UpdateMode.PORTABLE
        asset = release.portable if portable else release.installer

        def work(report: Callable[[float], None]) -> Path:
            share = PORTABLE_DOWNLOAD_SHARE if portable else 1.0
            path = download(asset, folder, lambda fraction: report(fraction * share))
            if portable:
                extract(path, staging_folder(folder),
                        lambda fraction: report(share + fraction * (1.0 - share)))
            return path

        def downloaded(path: Path) -> None:
            self._prepare_apply(release.version_text, asset, path, folder, portable)

        self._run_task(work, DOWNLOAD_TEXTS, downloaded, folder, replace=True)

    def _prepare_apply(self, version: str, asset: Asset, path: Path, folder: Path, portable: bool) -> None:
        try:
            write_pending(folder, version, asset)
        except UpdateInstallError as error:
            clear_folder(folder)
            self._manager.announcer.error(_(INSTALL_FAILED_TEXT), UPDATE_PROGRAM, error)
            return
        if portable:
            self._manager.announcer.done(_(CLOSING_PORTABLE_TEXT))
            self._start_portable(folder)
            return
        self._manager.announcer.done(formatted(CLOSING_TEXT, versão=version))
        self._start_installer(path, asset.size, asset.sha256, folder)

    def _start_installer(self, installer: Path, size: int, sha256: str, folder: Path) -> None:
        manager = self._manager
        if not is_intact(installer, size, sha256):
            clear_folder(folder)
            manager.announcer.error(_(DOWNLOAD_MESSAGES[DownloadFailure.INTEGRITY]), UPDATE_PROGRAM)
            return
        with log_operation(UPDATE_PROGRAM):
            try:
                self._install(installer)
            except UpdateInstallError as error:
                clear_folder(folder)
                manager.announcer.error(_(INSTALL_FAILED_TEXT), UPDATE_PROGRAM, error)
                return
        logger.info("Instalador da atualização iniciado. O programa será fechado.")
        manager.close_now()

    def _start_portable(self, folder: Path) -> None:
        manager = self._manager
        with log_operation(UPDATE_PROGRAM):
            try:
                self._apply_portable(staging_folder(folder), self._program())
            except PortableUpdateError as error:
                clear_folder(folder)
                manager.announcer.error(_(APPLY_FAILED_TEXT), UPDATE_PROGRAM, error)
                return
        logger.info("Aplicação da nova versão iniciada. O programa será fechado.")
        manager.close_now()

    def _prepare_portable_again(self, pending: Pending, folder: Path) -> None:
        manager = self._manager
        if not is_intact(pending.file, pending.size, pending.sha256):
            clear_folder(folder)
            manager.announcer.error(_(DOWNLOAD_MESSAGES[DownloadFailure.INTEGRITY]), UPDATE_PROGRAM)
            return

        def work(report: Callable[[float], None]) -> None:
            extract(pending.file, staging_folder(folder), report)

        self._run_task(work, PREPARE_TEXTS, lambda result: self._start_portable(folder), folder, replace=False)

    def _resolve_pending(self, pending: Pending, folder: Path) -> None:
        installed = parse_version(self._installed)
        values = {"versão": pending.version_text}
        if pending_result(pending, installed) is PendingResult.SUCCESS:
            logger.info("Atualização para a versão %s concluída.", pending.version_text)
            if pending.portable:
                remove_backups(self._program())
            clear_folder(folder)
            self._manager.announcer.done(_(UPDATED_TEXT))
            return
        logger.warning("A atualização para a versão %s não foi concluída.", pending.version_text)

        def retry() -> None:
            self._manager.pop()
            if pending.portable:
                self._prepare_portable_again(pending, folder)
                return
            self._start_installer(pending.file, pending.size, pending.sha256, folder)

        self._confirm(RETRY_TEXT, values, retry)


def failure_message(error: BaseException) -> str:
    if isinstance(error, UpdateDownloadError):
        logger.warning("Falha ao baixar a atualização: %s", error)
        return DOWNLOAD_MESSAGES[error.failure]
    if isinstance(error, PortableUpdateError):
        logger.warning("Falha ao preparar a nova versão: %s", error)
        return PORTABLE_MESSAGES[error.failure]
    logger.error("Falha inesperada ao baixar a atualização.", exc_info=error)
    return DOWNLOAD_FAILED_TEXT
