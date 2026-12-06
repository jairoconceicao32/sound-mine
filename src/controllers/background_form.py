import weakref
from collections.abc import Callable

from src.controllers.settings import ButtonField, NumberField, SettingsForm, SettingsTab
from src.translator.language import N_

MAIN_VOLUME_DEFAULT = 100
BACKGROUND_VOLUME_DEFAULT = 30


def build_background_form(title: str, apply: Callable[[int, int], None],
                          cancel: Callable[[], None]) -> SettingsForm:
    def confirm() -> None:
        current = form_ref()
        if current is None:
            return
        values = current.values
        apply(values["main_volume"], values["background_volume"])

    form = SettingsForm(
        title=title,
        tabs=[
            SettingsTab(N_("Volumes"), [
                NumberField("main_volume", N_("Volume do áudio original")),
                NumberField("background_volume", N_("Volume da música de fundo")),
            ]),
        ],
        buttons=[
            ButtonField(N_("Adicionar fundo sonoro"), confirm),
            ButtonField(N_("Cancelar"), cancel),
        ],
        values={
            "main_volume": MAIN_VOLUME_DEFAULT,
            "background_volume": BACKGROUND_VOLUME_DEFAULT,
        },
        show_tab_selector=False,
    )
    form_ref = weakref.ref(form)
    return form
