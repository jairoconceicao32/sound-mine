import contextlib
import contextvars
from collections.abc import Callable, Iterator

class Canceled(Exception):
    pass


_callback: contextvars.ContextVar[Callable[[float], None] | None] = contextvars.ContextVar(
    "effect_progress", default=None)


def report(fraction: float) -> None:
    callback = _callback.get()
    if callback is not None:
        callback(min(max(fraction, 0.0), 1.0))


@contextlib.contextmanager
def reporting(callback: Callable[[float], None] | None) -> Iterator[None]:
    token = _callback.set(callback)
    try:
        yield
    finally:
        _callback.reset(token)


@contextlib.contextmanager
def stage(start: float, end: float) -> Iterator[None]:
    outer = _callback.get()
    if outer is None:
        yield
        return
    with reporting(lambda fraction: outer(start + (end - start) * fraction)):
        yield
