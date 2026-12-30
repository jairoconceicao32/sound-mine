import logging
import weakref
from collections.abc import Callable

import wx

from src.controllers.background_form import build_background_form
from src.controllers.confirmation import Confirmation, yes_no
from src.controllers.editor_exit import CANCELED_MESSAGE, EditorExit
from src.controllers.effects_menu import build_effects_menu, processing_progress_text
from src.controllers.menu_model import LetterMode, Menu, MenuItem
from src.models.app_log import operation as log_operation
from src.models import audio_edit
from src.models.audio_edit import AT_CURSOR, AT_END, AT_START, INTERNAL_ERROR, EditError
from src.models.audio_player import CORRUPTED_MESSAGE, AudioLoadError
from src.models.audio_save import SAVE_FAILED_HINT, SAVE_FAILED_MESSAGE, AudioSaveError, SaveCanceled
from src.models.effects.volume import original_levels
from src.models.errors import (ADD_AUDIO, ADD_BACKGROUND, OPEN_FILE, REMOVE, RUN_OPTION, SAVE, UNDO,
                               unexpected_option_message, user_message)
from src.models.load_feedback import LOADING_TEXT, loading_progress_text, run_loading
from src.models.save_task import SaveTask
from src.translator.language import N_, _, formatted
from src.view.confirm_screen import ConfirmScreen
from src.view.editor_screen import EditorScreen
from src.view.file_dialog import choose_audio_file, choose_save_file
from src.view.player_screen import PlayerScreen
from src.view.save_screen import SaveScreen, TaskTexts
from src.view.settings_screen import SettingsScreen

logger = logging.getLogger(__name__)

QUESTION = N_("Qual sua opção?")
SAVED_SUFFIX = "_editado"
SAVE_CANCELED_MESSAGE = N_("Salvamento cancelado. Nenhum arquivo foi alterado.")
LOADING_MESSAGE = N_("Carregando o arquivo. A opção será executada quando o carregamento terminar.")
ADD_LOADING_TITLE = N_("Carregando o arquivo")
ADD_LOADING_CANCELING_TEXT = N_("Cancelando o carregamento.")
ADD_LOADING_CLOSE_REFUSED_TEXT = N_("Carregamento em andamento. Aguarde o término ou pressione Esc para cancelar.")
ADD_LOADING_KEYS_TEXT = N_("Espaço: progresso   Esc: cancelar o carregamento")
ADD_LOADING_CANCELED_MESSAGE = N_("Carregamento cancelado. O áudio não foi alterado.")
ADD_LOADING_TEXTS = TaskTexts(ADD_LOADING_TITLE, LOADING_TEXT, ADD_LOADING_CANCELING_TEXT,
                              ADD_LOADING_CLOSE_REFUSED_TEXT, ADD_LOADING_KEYS_TEXT, (), loading_progress_text)

BACKGROUND_TITLE = N_("Adicionando o fundo sonoro")
BACKGROUND_WORKING_TEXT = N_("Adicionando o fundo sonoro.")
BACKGROUND_CANCELING_TEXT = N_("Cancelando o fundo sonoro.")
BACKGROUND_CLOSE_REFUSED_TEXT = N_("Fundo sonoro em processamento. Aguarde o término ou pressione Esc para cancelar.")
BACKGROUND_KEYS_TEXT = N_("Espaço: progresso   Esc: cancelar o fundo sonoro")
BACKGROUND_CANCELED_MESSAGE = N_("Fundo sonoro cancelado. O áudio foi mantido como está.")
BACKGROUND_TEXTS = TaskTexts(BACKGROUND_TITLE, BACKGROUND_WORKING_TEXT, BACKGROUND_CANCELING_TEXT,
                             BACKGROUND_CLOSE_REFUSED_TEXT, BACKGROUND_KEYS_TEXT, (), processing_progress_text)


def _editor_menu(title: str, items: list[MenuItem], intro: str | None = None) -> Menu:
    return Menu(
        title=title,
        intro=intro,
        question=QUESTION,
        items=items,
        letter_mode=LetterMode.ACTIVATE,
        has_help=True,
    )


def _position_items(action: Callable[[str, str], None]) -> list[MenuItem]:
    return [
        MenuItem("I", N_("No início"), lambda: action(AT_START, N_("no início"))),
        MenuItem("C", N_("No cursor"), lambda: action(AT_CURSOR, N_("no cursor"))),
        MenuItem("F", N_("No final"), lambda: action(AT_END, N_("no final"))),
    ]


def build_editor_menu(manager, player) -> Menu:
    pending: tuple[Callable[[], None], str, weakref.ref] | None = None
    listening = False

    def when_ready(action: Callable[[], None], label: str) -> Callable[[], None]:
        def run() -> None:
            nonlocal pending, listening
            if not player.loading:
                action()
                return
            pending = (action, label, weakref.ref(manager.current))
            manager.speaker.speak(_(LOADING_MESSAGE))
            if not listening:
                listening = True
                player.when_loaded(lambda error: wx.CallAfter(resume, error))
        return run

    def resume(error: AudioLoadError | None) -> None:
        nonlocal pending, listening
        waiting, pending, listening = pending, None, False
        if waiting is None or error is not None:
            return
        action, label, screen_ref = waiting
        screen = screen_ref()
        if screen is None or not screen or manager.current is not screen:
            return
        with log_operation(RUN_OPTION):
            try:
                action()
            except Exception:
                logger.exception("Erro ao executar a opção %r", label)
                manager.announcer.error(unexpected_option_message(_(label)), RUN_OPTION)
        manager.focus_window()

    def ready_items(items: list[MenuItem]) -> list[MenuItem]:
        return [MenuItem(item.key, item.label, when_ready(item.action, item.label), item.available)
                for item in items]

    def open_menu(menu: Menu) -> Callable[[], None]:
        return lambda: manager.push(EditorScreen(manager.parent, manager, menu, player))

    def done(text: str) -> None:
        manager.announcer.done(text)

    def fail(text: str, operation: str, error: BaseException | None = None) -> None:
        manager.announcer.error(text, operation, error)

    def play() -> None:
        manager.push(PlayerScreen(manager.parent, manager, player))

    def apply(edit, message: str, operation: str, levels=None) -> None:
        with log_operation(operation):
            try:
                player.edit(edit, levels)
            except EditError as error:
                fail(user_message(error), operation, error)
                return
        done(message)

    def remove_before() -> None:
        apply(lambda data, cursor, selection: audio_edit.remove_before(data, cursor),
              _("Trecho anterior removido."), REMOVE,
              lambda levels, cursor, selection: audio_edit.remove_before(levels, cursor)[0])

    def remove_after() -> None:
        apply(lambda data, cursor, selection: audio_edit.remove_after(data, cursor),
              _("Trecho posterior removido."), REMOVE,
              lambda levels, cursor, selection: audio_edit.remove_after(levels, cursor)[0])

    def remove_selection() -> None:
        apply(lambda data, cursor, selection: audio_edit.remove_selection(data, selection),
              _("Seleção removida."), REMOVE,
              lambda levels, cursor, selection: audio_edit.remove_selection(levels, selection)[0])

    def choose_and_load(operation: str, then: Callable[[object], None]) -> None:
        path = choose_audio_file(manager.parent.GetTopLevelParent())
        if path is None:
            return

        def work(report: Callable[[float], None]) -> object:
            return run_loading(player.compatible_loading(path), report)

        def finished(result: object, error: BaseException | None) -> None:
            screen = screen_ref()
            if screen is None or not screen:
                return
            screen.finish(error is None)
            manager.pop_through(screen)
            if isinstance(error, SaveCanceled):
                manager.speaker.speak(_(ADD_LOADING_CANCELED_MESSAGE))
                return
            if error is not None:
                if not isinstance(error, AudioLoadError):
                    logger.error("Falha inesperada ao carregar o arquivo para %s.", operation, exc_info=error)
                    error = AudioLoadError(CORRUPTED_MESSAGE)
                with log_operation(operation, path):
                    manager.announcer.error(user_message(error), operation, error)
                return
            then(result)

        task = SaveTask(work, finished, wx.CallAfter)
        screen = SaveScreen(manager.parent, manager, task, path.name, ADD_LOADING_TEXTS)
        screen_ref = weakref.ref(screen)
        manager.push(screen)
        task.start()

    def add_audio(where: str, text: str) -> None:
        def insert(other) -> None:
            apply(lambda data, cursor, selection: audio_edit.insert(
                      data, other, audio_edit.insert_position(data, where, cursor)),
                  formatted("Arquivo adicionado {posição}.", posição=_(text)), ADD_AUDIO,
                  lambda levels, cursor, selection: audio_edit.insert(
                      levels, original_levels(len(other)), audio_edit.insert_position(levels, where, cursor))[0])

        choose_and_load(ADD_AUDIO, insert)

    def add_background(where: str, text: str) -> None:
        choose_and_load(ADD_BACKGROUND, lambda other: show_background_form(other, where, text))

    def mix_in_background(mix, message: str) -> None:
        def work(report: Callable[[float], None]) -> object:
            with log_operation(ADD_BACKGROUND):
                return player.prepare_edit(mix, report)

        def finished(prepared: object, error: BaseException | None) -> None:
            screen = screen_ref()
            if screen is None or not screen:
                return
            if error is None:
                try:
                    player.apply_edit(prepared)
                except EditError as caught:
                    error = caught
            screen.finish(error is None)
            manager.pop_through(screen)
            if isinstance(error, SaveCanceled):
                manager.speaker.speak(_(BACKGROUND_CANCELED_MESSAGE))
                return
            if error is None:
                done(message)
            else:
                if not isinstance(error, EditError):
                    logger.error("Falha inesperada ao adicionar o fundo sonoro.", exc_info=error)
                    error = EditError(*INTERNAL_ERROR)
                with log_operation(ADD_BACKGROUND):
                    fail(user_message(error), ADD_BACKGROUND, error)
            manager.pop()

        task = SaveTask(work, finished, wx.CallAfter)
        screen = SaveScreen(manager.parent, manager, task, "", BACKGROUND_TEXTS)
        screen_ref = weakref.ref(screen)
        manager.push(screen)
        task.start()

    def show_background_form(other, where: str, text: str) -> None:
        def apply_volumes(main_volume: int, background_volume: int) -> None:
            def mix(data, cursor, selection):
                return audio_edit.overlay(data, other, audio_edit.background_start(data, other, where, cursor),
                                          main_volume, background_volume)

            mix_in_background(mix, formatted("Fundo sonoro adicionado {posição}.", posição=_(text)))

        form = build_background_form(formatted("Fundo sonoro {posição}", posição=_(text)),
                                     apply_volumes, manager.pop)
        manager.push(SettingsScreen(manager.parent, manager, form))

    def save() -> None:
        save_audio_file(manager, player)

    def open_undo() -> None:
        if not player.has_changes:
            with log_operation(UNDO):
                fail(_("Não há alterações para desfazer."), UNDO)
            return
        manager.push(ConfirmScreen(manager.parent, manager, yes_no(
            title=N_("Desfazer alterações"),
            question=N_("Desfazer alterações. Deseja recuperar a última versão salva do arquivo?"),
            on_yes=confirm_undo,
            on_no=lambda: cancel_confirmation(manager),
            on_cancel=lambda: cancel_confirmation(manager),
            default_yes=False,
        )))

    def confirm_undo() -> None:
        with log_operation(UNDO):
            try:
                player.undo()
            except EditError as error:
                fail(user_message(error), UNDO, error)
                wx.CallAfter(manager.pop)
                return
        done(_("Última versão salva recuperada."))
        wx.CallAfter(manager.pop)

    remove_menu = _editor_menu(N_("Remover"), ready_items([
        MenuItem("A", N_("Antes do cursor"), remove_before),
        MenuItem("D", N_("Depois do cursor"), remove_after),
        MenuItem("E", N_("Remover a seleção"), remove_selection),
    ]))
    add_menu = _editor_menu(N_("Adição de áudio"), ready_items(_position_items(add_audio)))
    background_menu = _editor_menu(N_("Fundo sonoro"), ready_items(_position_items(add_background)))
    efeitos_menu = build_effects_menu(manager, player, ready=when_ready, background=True)
    mix_menu = _editor_menu(N_("Misturar"), [
        MenuItem("A", N_("Adição de áudio"), open_menu(add_menu)),
        MenuItem("F", N_("Fundo sonoro"), open_menu(background_menu)),
    ])
    return _editor_menu(
        N_("Menu de edição"),
        [
            MenuItem("T", N_("Tocar arquivo"), play),
            MenuItem("e", N_("efeitos"), open_menu(efeitos_menu)),
            MenuItem("R", N_("Remover"), open_menu(remove_menu)),
            MenuItem("M", N_("Misturar"), open_menu(mix_menu)),
            MenuItem("D", N_("Desfazer"), open_undo),
            MenuItem("S", N_("Salvar"), save),
        ],
        intro=QUESTION,
    )


def save_audio_file(manager, player, on_done: Callable[[bool], None] | None = None) -> None:
    def report(saved: bool) -> None:
        if on_done is not None:
            on_done(saved)

    settings = manager.settings
    file_format = settings.format
    requested_rate = int(settings.sample_rate)
    stem = player.path.stem
    if not stem.endswith(SAVED_SUFFIX):
        stem += SAVED_SUFFIX
    name = f"{stem}.{file_format}"
    path = choose_save_file(manager.parent.GetTopLevelParent(), player.path.parent, name, file_format)
    if path is None:
        report(False)
        return

    def work(progress: Callable[[float], None]) -> int:
        with log_operation(SAVE, path, with_size=False):
            try:
                return player.save(path, file_format, settings.channel, requested_rate, progress)
            except (AudioSaveError, SaveCanceled):
                raise
            except Exception:
                logger.exception("Falha inesperada ao salvar o arquivo de áudio.")
                raise AudioSaveError(SAVE_FAILED_MESSAGE, SAVE_FAILED_HINT) from None

    def finished(saved_rate: int | None, error: BaseException | None) -> None:
        screen = screen_ref()
        if screen is None or not screen:
            return
        screen.finish(error is None)
        manager.pop_through(screen)
        if isinstance(error, SaveCanceled):
            manager.speaker.speak(_(SAVE_CANCELED_MESSAGE))
            report(False)
            return
        if error is not None:
            if not isinstance(error, AudioSaveError):
                error = AudioSaveError(SAVE_FAILED_MESSAGE, SAVE_FAILED_HINT)
            with log_operation(SAVE, path, with_size=False):
                manager.announcer.error(user_message(error), SAVE, error)
            report(False)
            return
        message = formatted("Arquivo salvo: {arquivo}.", arquivo=path.name)
        if saved_rate != requested_rate:
            message += " " + formatted("A taxa de amostragem foi de {taxa} Hz, a maior aceita pelo formato {formato}.",
                                       taxa=saved_rate, formato=file_format.upper())
        manager.announcer.done(message)
        report(True)

    task = SaveTask(work, finished, wx.CallAfter)
    screen = SaveScreen(manager.parent, manager, task, path.name)
    screen_ref = weakref.ref(screen)
    manager.push(screen)
    task.start()


def cancel_confirmation(manager, message: str = CANCELED_MESSAGE) -> None:
    def back() -> None:
        manager.pop()
        manager.speaker.speak(_(message))
    wx.CallAfter(back)


def open_editor(manager, player, replace: bool = False) -> None:
    def show(confirmation: Confirmation) -> ConfirmScreen:
        player.pause()
        confirm = ConfirmScreen(manager.parent, manager, confirmation)
        manager.push(confirm)
        return confirm

    editor_exit = EditorExit(
        has_changes=lambda: player.has_changes,
        save=lambda on_done: save_audio_file(manager, player, on_done),
        show=show,
        back=lambda message: cancel_confirmation(manager, message),
        schedule=wx.CallAfter,
    )

    def live_screen() -> EditorScreen | None:
        current = screen_ref()
        return current if current is not None and current else None

    def back_to_menu() -> None:
        current = live_screen()
        if current is not None:
            manager.pop_through(current)

    load_failure_shown = False

    def load_failed(error: AudioLoadError) -> None:
        nonlocal load_failure_shown
        current = live_screen()
        if load_failure_shown or current is None:
            return
        load_failure_shown = True
        with log_operation(OPEN_FILE, player.path):
            manager.announcer.error(user_message(error), OPEN_FILE, error)
        manager.pop_through(current)

    def load_finished(error: AudioLoadError | None) -> None:
        if live_screen() is None:
            return
        if error is not None:
            load_failed(error)
            return
        try:
            player.wait_loaded()
        except AudioLoadError as failure:
            load_failed(failure)

    screen = EditorScreen(manager.parent, manager, build_editor_menu(manager, player), player,
                          on_back=lambda: editor_exit.request(back_to_menu))
    screen_ref = weakref.ref(screen)
    close_guard = editor_exit.request
    manager.set_close_guard(close_guard)

    def on_destroy(event: wx.WindowDestroyEvent) -> None:
        if event.GetEventObject() is screen_ref():
            manager.clear_close_guard(close_guard)
            player.close()
        event.Skip()

    screen.Bind(wx.EVT_WINDOW_DESTROY, on_destroy)
    if replace:
        manager.replace(screen)
    else:
        manager.push(screen)
    player.watch_loads(lambda error: wx.CallAfter(load_finished, error))
