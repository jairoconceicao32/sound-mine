import weakref
from collections.abc import Callable, Mapping, Sequence

from src.controllers.settings import ButtonField, NumberField, SettingsForm, SettingsTab
from src.models.effects.contract import EffectParameter, EffectSpec
from src.translator.language import N_

CONFIRM_LABEL = N_("Ouvir prévia")
CANCEL_LABEL = N_("Cancelar")


def build_effect_form(effect: EffectSpec, parameters: Sequence[EffectParameter],
                      confirm: Callable[[Mapping[str, int]], None],
                      cancel: Callable[[], None]) -> SettingsForm:
    def on_confirm() -> None:
        current = form_ref()
        if current is None:
            return
        values = current.values
        confirm({parameter.name: values[parameter.name] for parameter in parameters})

    form = SettingsForm(
        title=effect.label,
        tabs=[
            SettingsTab(effect.label, [
                NumberField(parameter.name, parameter.label, minimum=parameter.minimum,
                            maximum=parameter.maximum, step=parameter.step, big_step=parameter.big_step,
                            suffix=parameter.suffix, slider=parameter.slider,
                            signed=parameter.minimum < 0, native=parameter.minimum >= 0)
                for parameter in parameters
            ]),
        ],
        buttons=[
            ButtonField(CONFIRM_LABEL, on_confirm),
            ButtonField(CANCEL_LABEL, cancel),
        ],
        values={parameter.name: parameter.default for parameter in parameters},
        show_tab_selector=False,
    )
    form_ref = weakref.ref(form)
    return form
