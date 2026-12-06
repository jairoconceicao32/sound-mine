import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass


class ListDefinitionError(ValueError):
    pass


@dataclass(frozen=True)
class ListItem:
    label: str
    action: Callable[[], None]

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise ListDefinitionError("Todo item da lista precisa de um rótulo.")
        if not callable(self.action):
            raise ListDefinitionError(f"O item {self.label!r} não tem uma ação válida.")


def _initial(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.strip()[:1])
    return decomposed[:1].upper()


class ListModel:
    def __init__(self, title: str, intro: Callable[[], str],
                 items: Callable[[], Sequence[ListItem]]) -> None:
        if not isinstance(title, str) or not title.strip():
            raise ListDefinitionError("Toda lista precisa de um título.")
        self.title = title
        self._intro = intro
        self._build = items
        self._items: tuple[ListItem, ...] = ()
        self.index = 0
        self.notice: str | None = None

    @property
    def items(self) -> tuple[ListItem, ...]:
        return self._items

    @property
    def intro(self) -> str:
        return self._intro()

    def refresh(self) -> None:
        self._items = tuple(self._build())
        if not self._items:
            raise ListDefinitionError(f"A lista {self.title!r} não tem itens.")
        self.index = max(0, min(self.index, len(self._items) - 1))

    def current(self) -> ListItem:
        return self._items[self.index]

    def move(self, step: int) -> bool:
        return self.select(self.index + step)

    def select(self, index: int) -> bool:
        if not 0 <= index < len(self._items) or index == self.index:
            return False
        self.index = index
        return True

    def take_notice(self) -> str | None:
        notice, self.notice = self.notice, None
        return notice

    def index_for_letter(self, letter: str | None) -> int | None:
        if not isinstance(letter, str) or len(letter) != 1:
            return None
        wanted = _initial(letter)
        total = len(self._items)
        for step in range(1, total + 1):
            index = (self.index + step) % total
            if _initial(self._items[index].label) == wanted:
                return index
        return None
