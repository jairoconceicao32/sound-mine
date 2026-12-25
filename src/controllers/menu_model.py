import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum

from src.translator.catalog import LETTER_PREFIX
from src.translator.language import _, current_language, formatted, translation_of

logger = logging.getLogger(__name__)


class LetterMode(Enum):
    SELECT = "select"
    ACTIVATE = "activate"


class MenuDefinitionError(ValueError):
    pass


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str
    action: Callable[[], None]
    available: Callable[[], bool] | None = None
    shift: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise MenuDefinitionError("Toda opção de menu precisa de um rótulo.")
        if not isinstance(self.key, str) or len(self.key) != 1 or not self.key.isalnum():
            raise MenuDefinitionError(
                f"Letra inválida para a opção {self.label!r}: {self.key!r}. "
                "Use uma única letra ou dígito."
            )
        if not callable(self.action):
            raise MenuDefinitionError(f"A opção {self.label!r} não tem uma ação válida.")
        if type(self.shift) is not bool:
            raise MenuDefinitionError(f"O uso de Shift na opção {self.label!r} deve ser verdadeiro ou falso.")
        object.__setattr__(self, "key", self.key.upper())

    @property
    def display_text(self) -> str:
        return f"{self.key} - {self.label}"

    def is_available(self) -> bool:
        if self.available is None:
            return True
        try:
            return bool(self.available())
        except Exception:
            return False


@dataclass(frozen=True)
class Menu:
    title: str
    items: Sequence[MenuItem]
    letter_mode: LetterMode = LetterMode.SELECT
    intro: str | None = None
    has_help: bool = False
    question: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.title, str) or not self.title.strip():
            raise MenuDefinitionError("Todo menu precisa de um título.")

        items = tuple(self.items)
        if not items:
            raise MenuDefinitionError(f"O menu {self.title!r} não tem opções.")

        used: dict[tuple[str, bool], str] = {}
        for item in items:
            if (item.key, item.shift) in used:
                raise MenuDefinitionError(
                    f"Letra {item.key!r} repetida no menu {self.title!r}: "
                    f"{used[item.key, item.shift]!r} e {item.label!r}."
                )
            used[item.key, item.shift] = item.label

        object.__setattr__(self, "items", items)

    @property
    def display_title(self) -> str:
        return _(self.title)

    @property
    def opening_message(self) -> str:
        if self.intro and self.intro.strip():
            return _(self.intro)
        if self.question and self.question.strip():
            return f"{self.display_title}. {_(self.question)}"
        return self.display_title

    def visible_items(self) -> list[MenuItem]:
        return [item for item in self.items if item.is_available()]

    def item_label(self, item: MenuItem) -> str:
        if item.shift:
            return formatted("{opção} no trecho selecionado", opção=_(item.label))
        return _(item.label)

    def item_key(self, item: MenuItem) -> str:
        return self.letters().get(item.label, item.key)

    def letters(self) -> dict[str, str]:
        translated = {item.label: _translated_letter(item) for item in self.items}
        if len(set(translated.values())) == len(translated):
            return translated
        warning = (current_language(), self.title)
        if warning not in _warned_menus:
            _warned_menus.add(warning)
            logger.warning("Letras de atalho repetidas na tradução %s do menu %r; usadas as letras originais.",
                           *warning)
        return {item.label: item.key for item in self.items}

    def item_text(self, item: MenuItem) -> str:
        if self.letter_mode is LetterMode.ACTIVATE:
            key = formatted("Shift + {letra}", letra=self.item_key(item)) if item.shift else self.item_key(item)
            return f"{key} - {self.item_label(item)}"
        return self.item_label(item)


_warned_menus: set[tuple[str, str]] = set()


def _translated_letter(item: MenuItem) -> str:
    letter = translation_of(f"{LETTER_PREFIX}{item.label}")
    if letter and len(letter) == 1 and letter.isalnum():
        return letter.upper()
    return item.key
