import contextlib
import logging
import weakref
from collections.abc import Callable, Iterable, Mapping

import numpy as np
import wx

from src.controllers.confirmation import Confirmation, ConfirmOption
from src.controllers.editor_exit import CANCELED_MESSAGE
from src.controllers.effect_form import build_effect_form
from src.controllers.effect_preview import open_preview
from src.controllers.menu_model import LetterMode, Menu, MenuItem
from src.models.app_log import operation as log_operation
from src.models.audio_buffer import StorageError
from src.models.audio_edit import EditError
from src.models.audio_player import (
    REPEATED,
    REPEATED_PARTS,
    REPEATED_SAVED,
    SUBSTITUTION_NO_DATA,
    SUBSTITUTION_NONE,
    SUBSTITUTION_NOT_LAST,
    SUBSTITUTION_PARTIAL,
)
from src.models.audio_save import SaveCanceled
from src.models.effects import engine, progress, volume
from src.models.effects.catalog import EFFECTS, find_effect
from src.models.effects.contract import SOURCE_ASKED, SOURCE_SETTINGS, EffectSpec
from src.models.effects.errors import INTERNAL_ERROR, EffectError
from src.models.errors import APPLY_EFFECT, UNDO, user_message
from src.models.save_feedback import percent
from src.models.selection import INCOMPLETE, NOTHING_SELECTED
from src.models.save_task import SaveTask
from src.view.confirm_screen import ConfirmScreen
from src.view.save_screen import SaveScreen, TaskTexts
from src.translator.language import N_, _, formatted
from src.view.settings_screen import SettingsScreen

logger = logging.getLogger(__name__)

COMPUTE_SHARE = 0.95

TITLE = N_("Qual efeito")
QUESTION = N_("Qual sua opção?")
SUBSTITUTION_TITLE = N_("Substituir efeito")
UNDO_TITLE = N_("Efeito já aplicado em trechos")
UNDO_LABEL = N_("Desfazer")
CONTINUE_LABEL = N_("Continuar")
CANCEL_LABEL = N_("Cancelar")
VOLUME_ITEMS = (
    ("A", N_("Aumentar o volume"), volume.UP),
    ("D", N_("Diminuir o volume"), volume.DOWN),
)
EFFECT_TASK_TITLE = N_("Processando o efeito")
EFFECT_CANCELING_TEXT = N_("Cancelando o efeito.")
EFFECT_CLOSE_REFUSED_TEXT = N_("Efeito em processamento. Aguarde o término ou pressione Esc para cancelar.")
EFFECT_KEYS_TEXT = N_("Espaço: progresso   Esc: cancelar o efeito")
EFFECT_CANCELED_MESSAGE = N_("Efeito cancelado. O áudio não foi alterado.")
EFFECT_HELP = (
    N_("Espaço: informa o andamento do processamento."),
    N_("Esc: cancela o efeito. O áudio não é alterado."),
    N_("F1: exibe esta ajuda."),
    "",
    N_("O andamento em porcentagem é informado apenas quando o processamento é demorado."),
    N_("O Sound Mine não pode ser fechado enquanto o efeito é processado."),
)
UNAVAILABLE_ITEMS = (
    ("E", N_("Eco")),
    ("S", N_("Super eco")),
    ("R", N_("Reverberação")),
    ("X", N_("Super reverberação")),
)


def processing_text(label: str) -> str:
    return formatted("Processando o efeito {efeito}.", efeito=_(label))


def processing_progress_text(fraction: float) -> str:
    return formatted("Processando: {porcentagem} por cento.", porcentagem=percent(fraction))


def effect_texts(label: str) -> TaskTexts:
    return TaskTexts(EFFECT_TASK_TITLE, processing_text(label), EFFECT_CANCELING_TEXT,
                     EFFECT_CLOSE_REFUSED_TEXT, EFFECT_KEYS_TEXT, EFFECT_HELP, processing_progress_text)


def unavailable_message(label: str) -> str:
    return formatted("O efeito {efeito} ainda não está disponível.", efeito=_(label))


def already_applied_message(label: str) -> str:
    return formatted("O efeito {efeito} já foi aplicado neste áudio e não pode ser aplicado novamente. "
                     "Para aplicá-lo outra vez, desfaça a modificação.", efeito=_(label))


def already_applied_to_region_message(label: str) -> str:
    return formatted("O efeito {efeito} já foi aplicado neste trecho ou em parte dele e não pode ser aplicado novamente. "
                     "Para aplicá-lo outra vez, desfaça a modificação.", efeito=_(label))


def already_saved_message(label: str) -> str:
    return formatted("O efeito {efeito} já foi aplicado aqui, no todo ou em parte, e está na última versão salva. "
                     "Por isso, não pode ser desfeito nem aplicado novamente. "
                     "Você pode aplicá-lo em um trecho que ainda não tenha o efeito.", efeito=_(label))


def undo_question(label: str) -> str:
    return formatted("O efeito {efeito} já foi aplicado em trechos deste áudio. Para aplicá-lo no áudio inteiro, "
                     "é preciso desfazer as alterações e recuperar a última versão salva. "
                     "Todas as alterações feitas depois dela serão perdidas, inclusive cortes e outros efeitos. "
                     "Deseja desfazer?", efeito=_(label))


def undone_message(label: str) -> str:
    return formatted("Última versão salva recuperada. O efeito {efeito} já pode ser aplicado no áudio inteiro.",
                     efeito=_(label))


def conflict_question(previous: str, new: str) -> str:
    return formatted("Este áudio já possui o efeito {anterior} aplicado. "
                     "Para utilizar {novo}, será necessário substituir o efeito existente.",
                     anterior=_(previous), novo=_(new))


def not_last_error(previous: str, new: str) -> EffectError:
    return EffectError(formatted("O efeito {anterior} não pode ser substituído, porque o áudio foi alterado depois dele.",
                                 anterior=_(previous)),
                       formatted("Para aplicar {novo}, desfaça as alterações feitas depois do efeito {anterior}.",
                                 novo=_(new), anterior=_(previous)))


def partial_error(previous: str, new: str) -> EffectError:
    return EffectError(formatted("O efeito {anterior} já foi aplicado em parte deste trecho.", anterior=_(previous)),
                       formatted("Para substituí-lo por {novo}, selecione todo o trecho em que ele foi aplicado. "
                                 "Você também pode escolher um trecho sem ele.", novo=_(new)))


def no_data_error(previous: str) -> EffectError:
    return EffectError(formatted("Não há dados suficientes para substituir o efeito {anterior}.",
                                 anterior=_(previous)),
                       N_("O áudio foi mantido como está."))


def build_effects_menu(manager, player, effects: Iterable[EffectSpec] = EFFECTS,
                       ready: Callable[[Callable[[], None], str], Callable[[], None]] | None = None,
                       background: bool = False) -> Menu:
    effects = tuple(effects)

    def fail(error: Exception) -> None:
        manager.announcer.error(user_message(error), APPLY_EFFECT, error)

    @contextlib.contextmanager
    def stored(replacing: bool = False):
        with player.allocation(replacing):
            try:
                yield
            except StorageError as error:
                raise EffectError(error.reason, error.hint) from None

    def prepared(candidate, levels):
        with progress.stage(COMPUTE_SHARE, 1.0):
            try:
                return player.prepare_effect(candidate, levels, progress.report)
            except EditError as error:
                raise EffectError(error.reason, error.hint) from None

    def run_inline(label: str, compute: Callable[[], object], on_result: Callable[[object], None]) -> None:
        with log_operation(APPLY_EFFECT):
            try:
                result = compute()
            except EffectError as error:
                fail(error)
                return
        on_result(result)

    def run_in_background(label: str, compute: Callable[[], object],
                          on_result: Callable[[object], None]) -> None:
        def work(report: Callable[[float], None]) -> object:
            def relay(fraction: float) -> None:
                try:
                    report(fraction)
                except SaveCanceled:
                    raise progress.Canceled() from None

            with log_operation(APPLY_EFFECT), progress.reporting(relay):
                result = compute()
            report(1.0)
            return result

        def finished(result: object, error: BaseException | None) -> None:
            screen = screen_ref()
            if screen is None or not screen:
                return
            screen.finish(error is None)
            manager.pop_through(screen)
            if isinstance(error, (SaveCanceled, progress.Canceled)):
                manager.speaker.speak(_(EFFECT_CANCELED_MESSAGE))
                return
            if error is not None:
                if not isinstance(error, EffectError):
                    logger.error("Falha inesperada ao processar o efeito %s.", label, exc_info=error)
                    error = EffectError(*INTERNAL_ERROR)
                with log_operation(APPLY_EFFECT):
                    fail(error)
                return
            on_result(result)

        task = SaveTask(work, finished, wx.CallAfter)
        screen = SaveScreen(manager.parent, manager, task, "", effect_texts(label))
        screen_ref = weakref.ref(screen)
        manager.push(screen)
        task.start()

    run = run_in_background if background else run_inline

    def label_of(effect_id: str) -> str:
        effect = find_effect(effect_id, effects)
        return effect.label if effect is not None else effect_id

    def selection(length: int | None = None) -> tuple[int, int]:
        length = len(player.data) if length is None else length
        return engine.selection(length, player.selection.clamped(length))

    def adjust_volume(label: str, direction: str) -> None:
        with log_operation(APPLY_EFFECT):
            try:
                start, end = selection()
            except EffectError as error:
                fail(error)
                return
        data, levels, rate = player.data, player.levels, player.rate

        def compute():
            with progress.stage(0.0, COMPUTE_SHARE), stored():
                candidate, new_levels = volume.adjust(data, levels, rate, start, end, direction)
            return prepared(candidate, new_levels), new_levels

        def show(result) -> None:
            candidate, new_levels = result
            open_preview(manager, player, label, candidate, start, end, levels=new_levels)

        run(label, compute, show)

    def process(effect: EffectSpec, values: Mapping[str, int], base: np.ndarray, base_levels,
                on_result: Callable[[object], None], replacing: bool = False) -> None:
        with log_operation(APPLY_EFFECT):
            try:
                start, end = selection(len(base))
            except EffectError as error:
                fail(error)
                return
        rate = player.rate

        def compute():
            with progress.stage(0.0, COMPUTE_SHARE), stored(replacing):
                candidate, effect_end = engine.apply(effect, base, rate, start, end, values)
                levels = volume.extend_levels(base_levels, len(candidate))
            region = (0, len(candidate)) if (start, end) == (0, len(base)) else (start, end)
            return prepared(candidate, levels), start, effect_end, levels, region

        run(effect.label, compute, on_result)

    def run_effect(effect: EffectSpec, replacing: bool) -> None:
        base, base_levels = player.data, player.levels
        if replacing:
            try:
                base, base_levels = player.before_effect(effect.family)
            except EditError as error:
                with log_operation(APPLY_EFFECT):
                    fail(error)
                return

        def preview(result) -> None:
            candidate, start, end, levels, region = result
            open_preview(manager, player, effect.label, candidate, start, end, levels=levels,
                         family=effect.family, effect_id=effect.effect_id if effect.family else None,
                         replacing=replacing, region=region)

        values = {parameter.name: getattr(manager.settings, parameter.name)
                  for parameter in effect.parameters if parameter.source == SOURCE_SETTINGS}
        asked = [parameter for parameter in effect.parameters if parameter.source == SOURCE_ASKED]
        if not asked:
            process(effect, values, base, base_levels, preview, replacing)
            return

        def confirm(answers: Mapping[str, int]) -> None:
            def leave_form_then_preview(result) -> None:
                manager.pop()
                preview(result)

            process(effect, {**values, **answers}, base, base_levels, leave_form_then_preview,
                    replacing)

        form = build_effect_form(effect, asked, confirm, manager.pop)
        manager.push(SettingsScreen(manager.parent, manager, form))

    def ask_substitution(effect: EffectSpec, previous: str) -> None:
        def go_on() -> None:
            def next_step() -> None:
                manager.pop()
                run_effect(effect, replacing=True)
            wx.CallAfter(next_step)

        def cancel() -> None:
            def back() -> None:
                manager.pop()
                manager.speaker.speak(_(CANCELED_MESSAGE))
            wx.CallAfter(back)

        manager.push(ConfirmScreen(manager.parent, manager, Confirmation(
            title=SUBSTITUTION_TITLE,
            question=conflict_question(previous, effect.label),
            options=(ConfirmOption(CONTINUE_LABEL, go_on), ConfirmOption(CANCEL_LABEL, cancel)),
            on_cancel=cancel,
            initial_index=1,
        )))

    def ask_undo(effect: EffectSpec) -> None:
        def undo() -> None:
            with log_operation(UNDO):
                try:
                    player.undo()
                except EditError as error:
                    manager.announcer.error(user_message(error), UNDO, error)
                    wx.CallAfter(manager.pop)
                    return
            manager.announcer.done(undone_message(effect.label))
            wx.CallAfter(manager.pop)

        def cancel() -> None:
            def back() -> None:
                manager.pop()
                manager.speaker.speak(_(CANCELED_MESSAGE))
            wx.CallAfter(back)

        manager.push(ConfirmScreen(manager.parent, manager, Confirmation(
            title=UNDO_TITLE,
            question=undo_question(effect.label),
            options=(ConfirmOption(UNDO_LABEL, undo), ConfirmOption(CANCEL_LABEL, cancel)),
            on_cancel=cancel,
            initial_index=1,
        )))

    def start_effect(effect: EffectSpec) -> None:
        if effect.family is None:
            run_effect(effect, replacing=False)
            return
        with log_operation(APPLY_EFFECT):
            try:
                start, end = selection()
            except EffectError as error:
                fail(error)
                return
        state, previous_id = player.effect_conflict(effect.family, effect.effect_id, start, end)
        if state == SUBSTITUTION_NONE:
            run_effect(effect, replacing=False)
            return
        if state == REPEATED_PARTS:
            ask_undo(effect)
            return
        if state == REPEATED_SAVED:
            manager.speaker.speak(already_saved_message(effect.label))
            return
        if state == REPEATED:
            whole = (start, end) == (0, len(player.data))
            message = already_applied_message if whole else already_applied_to_region_message
            manager.speaker.speak(message(effect.label))
            return
        previous = label_of(previous_id)
        if state == SUBSTITUTION_NOT_LAST:
            with log_operation(APPLY_EFFECT):
                fail(not_last_error(previous, effect.label))
        elif state == SUBSTITUTION_NO_DATA:
            with log_operation(APPLY_EFFECT):
                fail(no_data_error(previous))
        elif state == SUBSTITUTION_PARTIAL:
            with log_operation(APPLY_EFFECT):
                fail(partial_error(previous, effect.label))
        else:
            ask_substitution(effect, previous)

    def volume_action(label: str, direction: str) -> Callable[[], None]:
        return lambda: adjust_volume(label, direction)

    def effect_action(effect: EffectSpec) -> Callable[[], None]:
        return lambda: start_effect(effect)

    def unavailable_action(label: str) -> Callable[[], None]:
        return lambda: manager.speaker.speak(unavailable_message(label))

    def selected_only(action: Callable[[], None]) -> Callable[[], None]:
        def run() -> None:
            chosen = player.selection
            if not chosen.complete:
                with log_operation(APPLY_EFFECT):
                    fail(EffectError(*(INCOMPLETE if chosen.incomplete else NOTHING_SELECTED)))
                return
            action()
        return run

    keys = {effect.key for effect in effects}
    def gated(action: Callable[[], None], label: str) -> Callable[[], None]:
        return action if ready is None else ready(action, label)

    def pair(key: str, label: str, action: Callable[[], None]) -> list[MenuItem]:
        return [MenuItem(key, label, gated(action, label)),
                MenuItem(key, label, gated(selected_only(action), label), shift=True)]

    items = [entry for key, label, direction in VOLUME_ITEMS for entry in pair(key, label, volume_action(label, direction))]
    items += [entry for effect in effects for entry in pair(effect.key, effect.label, effect_action(effect))]
    items += [MenuItem(key, label, unavailable_action(label))
              for key, label in UNAVAILABLE_ITEMS if key not in keys]
    return Menu(
        title=TITLE,
        question=QUESTION,
        items=items,
        letter_mode=LetterMode.ACTIVATE,
        has_help=True,
    )
