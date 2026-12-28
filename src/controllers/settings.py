from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from src.controllers.translations import install_translation, restore_translations, translator_available
from src.models.app_log import operation as log_operation
from src.models.errors import LOAD_SETTINGS, SAVE_SETTINGS, user_message
from src.models.settings import OPTIONS, RANGES
from src.models.settings_store import (
    SETTINGS_PATH,
    SettingsSaveError,
    load_message,
    load_settings,
    save_settings,
)
from src.translator.language import N_, _, formatted, language_text, set_language

DIGITS = "0123456789"
BLANK = N_("em branco")
CHECKED = N_("marcado")
UNCHECKED = N_("não marcado")
MILLISECONDS = N_("milissegundos")
MEGABYTES = N_("megabytes")


def translated_affix(text: str) -> str:
    core = text.strip()
    if not core:
        return text
    start = text.index(core)
    return f"{text[:start]}{_(core)}{text[start + len(core):]}"


class SettingsDefinitionError(ValueError):
    pass


@dataclass(frozen=True)
class OptionField:
    key: str
    label: str
    options: Sequence[str]
    texts: Mapping[str, str] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise SettingsDefinitionError("Todo campo precisa de um rótulo.")
        options = tuple(self.options)
        if not options:
            raise SettingsDefinitionError(f"O campo {self.label!r} não tem opções.")
        object.__setattr__(self, "options", options)


@dataclass(frozen=True)
class NumberField:
    key: str
    label: str
    minimum: int = 0
    maximum: int = 100
    step: int = 5
    big_step: int = 10
    suffix: str = "%"
    slider: bool = True
    zero_text: str | None = None
    signed: bool = False
    native: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise SettingsDefinitionError("Todo campo precisa de um rótulo.")
        if self.minimum >= self.maximum or (self.minimum < 0 and not self.slider) \
                or (not self.native and not self.slider):
            raise SettingsDefinitionError(f"Faixa inválida no campo {self.label!r}.")
        if self.step <= 0 or self.big_step <= 0:
            raise SettingsDefinitionError(f"Passo inválido no campo {self.label!r}.")


@dataclass(frozen=True)
class ToggleField:
    key: str
    label: str

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise SettingsDefinitionError("Todo campo precisa de um rótulo.")


@dataclass(frozen=True)
class TextField:
    key: str
    label: str
    max_length: int = 2000
    on_enter: Callable[[], None] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise SettingsDefinitionError("Todo campo precisa de um rótulo.")
        if self.max_length <= 0:
            raise SettingsDefinitionError(f"Tamanho inválido no campo {self.label!r}.")
        if self.on_enter is not None and not callable(self.on_enter):
            raise SettingsDefinitionError(f"O campo {self.label!r} não tem uma ação válida para o Enter.")


@dataclass(frozen=True)
class InfoField:
    label: str
    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise SettingsDefinitionError("Todo campo precisa de um rótulo.")


@dataclass(frozen=True)
class ButtonField:
    label: str
    action: Callable[[], None]

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise SettingsDefinitionError("Todo botão precisa de um rótulo.")
        if not callable(self.action):
            raise SettingsDefinitionError(f"O botão {self.label!r} não tem uma ação válida.")


@dataclass(frozen=True)
class TabField:
    label: str = N_("Guia")


TAB_FIELD = TabField()

InputField = OptionField | NumberField | ToggleField | TextField
TabFieldItem = InputField | InfoField | ButtonField
Field = TabField | OptionField | NumberField | ToggleField | TextField | InfoField | ButtonField


@dataclass(frozen=True)
class SettingsTab:
    name: str
    fields: Sequence[TabFieldItem]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise SettingsDefinitionError("Toda guia precisa de um nome.")
        fields = tuple(self.fields)
        if not fields:
            raise SettingsDefinitionError(f"A guia {self.name!r} não tem campos.")
        object.__setattr__(self, "fields", fields)


def _initial_value(field: InputField, value: str | int | bool | None) -> str | int | bool:
    if isinstance(field, ToggleField):
        return value if isinstance(value, bool) else False
    if isinstance(field, TextField):
        return value[:field.max_length] if isinstance(value, str) else ""
    if isinstance(field, NumberField):
        if isinstance(value, int) and not isinstance(value, bool) \
                and field.minimum <= value <= field.maximum:
            return value
        return field.minimum
    return value if value in field.options else field.options[0]


class SettingsForm:
    def __init__(self, title: str, tabs: Sequence[SettingsTab],
                 buttons: Sequence[ButtonField], values: dict[str, str | int | bool],
                 show_tab_selector: bool = True, on_copy: Callable[[], None] | None = None,
                 help_lines: Sequence[str] = ()) -> None:
        self.title = title
        self.show_tab_selector = show_tab_selector
        self.on_copy = on_copy
        self.help_lines = tuple(help_lines)
        self._tabs = tuple(tabs)
        if not self._tabs:
            raise SettingsDefinitionError(f"O formulário {title!r} não tem guias.")
        self._buttons = tuple(buttons)
        self._values: dict[str, str | int | bool] = {}
        for tab in self._tabs:
            for field in tab.fields:
                if isinstance(field, (InfoField, ButtonField)):
                    continue
                if field.key in self._values:
                    raise SettingsDefinitionError(f"Campo {field.key!r} repetido.")
                self._values[field.key] = _initial_value(field, values.get(field.key))
        self._tab_index = 0
        self._field_index = 0
        self._typing: str | None = None

    @property
    def values(self) -> dict[str, str | int | bool]:
        return dict(self._values)

    @property
    def tabs(self) -> tuple[SettingsTab, ...]:
        return self._tabs

    @property
    def buttons(self) -> tuple[ButtonField, ...]:
        return self._buttons

    @property
    def tab(self) -> SettingsTab:
        return self._tabs[self._tab_index]

    @property
    def tab_index(self) -> int:
        return self._tab_index

    @property
    def tab_count(self) -> int:
        return len(self._tabs)

    @property
    def fields(self) -> tuple[Field, ...]:
        if not self.show_tab_selector:
            return (*self.tab.fields, *self._buttons)
        return (TAB_FIELD, *self.tab.fields, *self._buttons)

    @property
    def field_index(self) -> int:
        return self._field_index

    @property
    def typing(self) -> str | None:
        return self._typing

    def current(self) -> Field:
        return self.fields[self._field_index]

    def value_of(self, field: TabField | TabFieldItem) -> str:
        if isinstance(field, TabField):
            return _(self.tab.name)
        if isinstance(field, InfoField):
            return field.text
        if isinstance(field, TextField):
            return self._values[field.key] or _(BLANK)
        if isinstance(field, ToggleField):
            return _(CHECKED) if self._values[field.key] else _(UNCHECKED)
        if isinstance(field, NumberField):
            value = self._values[field.key]
            if value == 0 and field.zero_text:
                return _(field.zero_text)
            number = f"{value:+d}" if field.signed and value else str(value)
            return f"{number}{translated_affix(field.suffix)}"
        value = self._values[field.key]
        if field.texts and value in field.texts:
            return field.texts[value]
        return _(value)

    def text_of(self, field: Field) -> str:
        if isinstance(field, ButtonField):
            return _(field.label)
        return f"{_(field.label)}: {self.value_of(field)}"

    @property
    def display_title(self) -> str:
        return _(self.title)

    @property
    def tab_message(self) -> str:
        return formatted("Guia {guia}  ({posição} de {total})", guia=_(self.tab.name),
                         posição=self._tab_index + 1, total=len(self._tabs))

    def next_field(self) -> bool:
        if self._field_index >= len(self.fields) - 1:
            return False
        self._typing = None
        self._field_index += 1
        return True

    def prev_field(self) -> bool:
        if self._field_index == 0:
            return False
        self._typing = None
        self._field_index -= 1
        return True

    def next_tab(self) -> bool:
        return self._select_tab(self._tab_index + 1)

    def prev_tab(self) -> bool:
        return self._select_tab(self._tab_index - 1)

    def change_value(self, step: int) -> bool:
        field = self.current()
        if isinstance(field, TabField):
            return self._select_tab(self._tab_index + step)
        if isinstance(field, NumberField):
            return self._set_number(field, self._values[field.key] - step * field.step)
        if not isinstance(field, OptionField):
            return False
        position = field.options.index(self._values[field.key]) + step
        if not 0 <= position < len(field.options):
            return False
        self._values[field.key] = field.options[position]
        return True

    def change_big(self, step: int) -> bool:
        field = self.current()
        if not isinstance(field, NumberField):
            return False
        return self._set_number(field, self._values[field.key] + step * field.big_step)

    def go_to_limit(self, maximum: bool) -> bool:
        field = self.current()
        if not isinstance(field, NumberField):
            return False
        return self._set_number(field, field.maximum if maximum else field.minimum)

    def type_digit(self, digit: str) -> bool:
        field = self.current()
        if not isinstance(field, NumberField) or len(digit) != 1 or digit not in DIGITS:
            return False
        typed = (self._typing or "") + digit
        if len(typed) > len(str(field.maximum)):
            return False
        self._typing = typed
        return True

    def erase(self) -> bool:
        if not self._typing:
            return False
        self._typing = self._typing[:-1]
        return True

    def set_toggle(self, checked: bool) -> bool:
        field = self.current()
        if not isinstance(field, ToggleField) or not isinstance(checked, bool):
            return False
        self._values[field.key] = checked
        return True

    def set_text(self, text: str) -> bool:
        field = self.current()
        if isinstance(field, TextField):
            text = text.strip()
            if len(text) > field.max_length or "\n" in text or "\r" in text:
                return False
            self._values[field.key] = text
            return True
        if not isinstance(field, NumberField):
            return False
        text = text.strip()
        digits = text[1:] if field.minimum < 0 and text.startswith("-") else text
        if not digits or len(digits) > len(str(max(abs(field.minimum), field.maximum))) \
                or any(char not in DIGITS for char in digits):
            return False
        value = int(text)
        if not field.minimum <= value <= field.maximum:
            return False
        self._typing = None
        self._values[field.key] = value
        return True

    def confirm_typing(self) -> bool:
        field = self.current()
        typed, self._typing = self._typing, None
        if not isinstance(field, NumberField) or not typed:
            return False
        value = int(typed)
        if not field.minimum <= value <= field.maximum:
            return False
        self._values[field.key] = value
        return True

    def cancel_typing(self) -> bool:
        if self._typing is None:
            return False
        self._typing = None
        return True

    def _set_number(self, field: NumberField, value: int) -> bool:
        if not field.slider:
            return False
        value = max(field.minimum, min(field.maximum, value))
        if value == self._values[field.key]:
            return False
        self._typing = None
        self._values[field.key] = value
        return True

    def _select_tab(self, index: int) -> bool:
        if not 0 <= index < len(self._tabs):
            return False
        self._typing = None
        self._tab_index = index
        self._field_index = 0
        return True


def load_startup_settings(manager, path: Path = SETTINGS_PATH) -> None:
    with log_operation(LOAD_SETTINGS):
        result = load_settings(path)
        manager.settings = result.settings
        set_language(result.settings.language)
        manager.sounds.enabled = not result.settings.disable_sounds
        message = load_message(result.status)
        if message is not None:
            manager.announcer.error(_(message), LOAD_SETTINGS)


def build_settings_form(manager, path: Path = SETTINGS_PATH,
                        for_translator: bool | None = None) -> SettingsForm:
    if for_translator is None:
        for_translator = translator_available()

    def save() -> None:
        manager.settings.language = form.values["language"]
        manager.settings.format = form.values["format"]
        manager.settings.channel = form.values["channel"]
        manager.settings.sample_rate = form.values["sample_rate"]
        manager.settings.echo_delay = form.values["echo_delay"]
        manager.settings.echo_percent = form.values["echo_percent"]
        manager.settings.reverb_percent = form.values["reverb_percent"]
        manager.settings.reverb_delay = form.values["reverb_delay"]
        manager.settings.memory_mb = form.values["memory_mb"]
        manager.settings.large_file_editing = form.values["large_file_editing"]
        manager.settings.disable_sounds = form.values["disable_sounds"]
        manager.settings.disable_tips = form.values["disable_tips"]
        manager.settings.disable_update_check = form.values["disable_update_check"]
        manager.sounds.enabled = not manager.settings.disable_sounds
        set_language(manager.settings.language)
        manager.pop()
        with log_operation(SAVE_SETTINGS):
            try:
                save_settings(manager.settings, path)
            except SettingsSaveError as error:
                manager.announcer.error(user_message(error), SAVE_SETTINGS, error)
                return
        manager.announcer.info(_("Configurações salvas."))

    translation_buttons = [
        ButtonField(N_("Instalar tradução"), lambda: install_translation(manager)),
        ButtonField(N_("Restaurar traduções originais"), lambda: restore_translations(manager)),
    ] if for_translator else []

    form = SettingsForm(
        title=N_("Configurações"),
        tabs=[
            SettingsTab(N_("Geral"), [
                OptionField("language", N_("Idioma"), OPTIONS["language"],
                            {code: language_text(code) for code in OPTIONS["language"]}),
                *translation_buttons,
                OptionField("format", N_("Formato de áudio que o arquivo será salvo"), OPTIONS["format"]),
                OptionField("channel", N_("Tipo de canal que o arquivo será salvo"), OPTIONS["channel"]),
                OptionField("sample_rate", N_("Taxa de amostragem que o áudio será salvo"),
                            OPTIONS["sample_rate"]),
                ToggleField("disable_sounds", N_("Desativar sons da interface")),
                ToggleField("disable_tips", N_("Desativar dicas do programa")),
                ToggleField("disable_update_check", N_("Desativar verificação automática de atualizações")),
            ]
            ),
            SettingsTab(N_("Efeitos de áudio"), [
                NumberField("echo_delay", N_("Milissegundos para o eco"),
                            minimum=RANGES["echo_delay"].minimum,
                            maximum=RANGES["echo_delay"].maximum,
                            suffix=f" {MILLISECONDS}", slider=False),
                NumberField("echo_percent", N_("Percentual do eco"),
                            minimum=RANGES["echo_percent"].minimum,
                            maximum=RANGES["echo_percent"].maximum),
                NumberField("reverb_delay", N_("Milissegundos para o reverbe"),
                            minimum=RANGES["reverb_delay"].minimum,
                            maximum=RANGES["reverb_delay"].maximum,
                            suffix=f" {MILLISECONDS}", slider=False),
                NumberField("reverb_percent", N_("Percentual do reverbe"),
                            minimum=RANGES["reverb_percent"].minimum,
                            maximum=RANGES["reverb_percent"].maximum),
            ]),
            SettingsTab(N_("Desempenho"), [
                NumberField("memory_mb", N_("Memória em megabytes"),
                            minimum=RANGES["memory_mb"].minimum,
                            maximum=RANGES["memory_mb"].maximum,
                            suffix=f" {MEGABYTES}", slider=False, zero_text=N_("Automático")),
                ToggleField("large_file_editing", N_("Permitir edição de arquivos grandes")),
            ])
        ],

        buttons=[
            ButtonField(N_("Salvar configurações"), save),
            ButtonField(N_("Cancelar"), manager.pop),
        ],
        values={
            "language": manager.settings.language,
            "format": manager.settings.format,
            "channel": manager.settings.channel,
            "sample_rate": manager.settings.sample_rate,
            "echo_delay": manager.settings.echo_delay,
            "echo_percent": manager.settings.echo_percent,
            "reverb_percent": manager.settings.reverb_percent,
            "reverb_delay": manager.settings.reverb_delay,
            "memory_mb": manager.settings.memory_mb,
            "large_file_editing": manager.settings.large_file_editing,
            "disable_sounds": manager.settings.disable_sounds,
            "disable_tips": manager.settings.disable_tips,
            "disable_update_check": manager.settings.disable_update_check,
        },
    )
    return form
