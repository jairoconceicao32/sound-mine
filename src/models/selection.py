from dataclasses import dataclass
from enum import Enum, auto

from src.translator.language import N_

INCOMPLETE = (N_("A seleção está incompleta."),
              N_("No player, marque o fim do trecho com M ou desfaça a seleção pressionando M duas vezes."))
NOTHING_SELECTED = (N_("Não há trecho selecionado."),
                    N_("No player, pressione M no início e depois no fim do trecho."))


class SelectionError(ValueError):
    pass


class MarkEvent(Enum):
    STARTED = auto()
    RESTARTED = auto()
    COMPLETED = auto()
    SAME_POSITION = auto()
    CANCELED = auto()
    NOTHING_TO_CANCEL = auto()


@dataclass(frozen=True)
class Selection:
    start: int | None = None
    end: int | None = None

    def __post_init__(self) -> None:
        for value in (self.start, self.end):
            if value is not None and (type(value) is not int or value < 0):
                raise SelectionError("posição de seleção inválida")
        if self.start is None and self.end is not None:
            raise SelectionError("seleção sem início")
        if self.end is not None and self.end == self.start:
            raise SelectionError("seleção vazia")

    @property
    def empty(self) -> bool:
        return self.start is None

    @property
    def incomplete(self) -> bool:
        return self.start is not None and self.end is None

    @property
    def complete(self) -> bool:
        return self.end is not None

    @property
    def frames(self) -> tuple[int, int] | None:
        if not self.complete:
            return None
        return min(self.start, self.end), max(self.start, self.end)

    def press(self, position: int) -> tuple["Selection", MarkEvent]:
        if self.empty:
            return Selection(position), MarkEvent.STARTED
        if self.complete:
            return Selection(position), MarkEvent.RESTARTED
        if position == self.start:
            return self, MarkEvent.SAME_POSITION
        low, high = sorted((self.start, position))
        return Selection(low, high), MarkEvent.COMPLETED

    def cancel(self) -> tuple["Selection", MarkEvent]:
        if self.empty:
            return self, MarkEvent.NOTHING_TO_CANCEL
        return Selection(), MarkEvent.CANCELED

    def clamped(self, length: int) -> "Selection":
        if self.empty:
            return self
        start = min(self.start, length)
        if self.end is None:
            return Selection(start)
        end = min(self.end, length)
        return Selection(start) if start == end else Selection(start, end)
