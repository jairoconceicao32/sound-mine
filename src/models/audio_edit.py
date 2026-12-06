import numpy as np

from src.models.errors import SoundMineError
from src.translator.language import N_


class EditError(SoundMineError, ValueError):
    pass


INTERNAL_ERROR = (N_("Não foi possível concluir a edição por um erro interno."), N_("Tente novamente."))
EMPTY_RESULT = (N_("A remoção deixaria o áudio vazio."), N_("Escolha um trecho menor."))
NO_AUDIO = (N_("O arquivo escolhido não tem áudio."), N_("Escolha outro arquivo."))
VOLUME_MIN = 0
VOLUME_MAX = 100
AT_START = "start"
AT_CURSOR = "cursor"
AT_END = "end"
BLOCK_FRAMES = 1 << 18


def _constant(part: np.ndarray) -> bool:
    return part.ndim >= 1 and part.strides[0] == 0


def _joined(parts: tuple[np.ndarray, ...]) -> np.ndarray:
    filled = [part for part in parts if len(part)]
    if filled and all(_constant(part) for part in filled):
        first = filled[0][0]
        if all(np.array_equal(part[0], first) for part in filled[1:]):
            return np.broadcast_to(first, (sum(len(part) for part in parts), *first.shape))
    return np.concatenate(parts)


def _same_channels(first: np.ndarray, second: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if first.ndim != 2 or second.ndim != 2 or first.shape[1] == second.shape[1]:
        return first, second
    channels = max(first.shape[1], second.shape[1])
    return (np.broadcast_to(first, (len(first), channels)),
            np.broadcast_to(second, (len(second), channels)))


def _check_cursor(data: np.ndarray, cursor: int) -> None:
    if not 0 <= cursor <= len(data):
        raise EditError(*INTERNAL_ERROR)


def remove_before(data: np.ndarray, cursor: int) -> tuple[np.ndarray, int]:
    _check_cursor(data, cursor)
    if cursor == 0:
        raise EditError(N_("Não há trecho antes do cursor, porque ele está no início do áudio."),
                        N_("No player, posicione o cursor depois do trecho que deseja remover."))
    if cursor == len(data):
        raise EditError(*EMPTY_RESULT)
    return data[cursor:], 0


def remove_after(data: np.ndarray, cursor: int) -> tuple[np.ndarray, int]:
    _check_cursor(data, cursor)
    if cursor == len(data):
        raise EditError(N_("Não há trecho depois do cursor, porque ele está no final do áudio."),
                        N_("No player, posicione o cursor antes do trecho que deseja remover."))
    if cursor == 0:
        raise EditError(*EMPTY_RESULT)
    return data[:cursor], cursor


def remove_between(data: np.ndarray, cursor: int, marked: int | None) -> tuple[np.ndarray, int]:
    _check_cursor(data, cursor)
    if marked is None:
        raise EditError(N_("Não há um ponto memorizado."), N_("No player, pressione M para memorizar um ponto."))
    _check_cursor(data, marked)
    if marked == cursor:
        raise EditError(N_("O cursor está no ponto memorizado, então não há trecho entre os dois."),
                        N_("No player, mova o cursor ou memorize outro ponto."))
    start, end = sorted((cursor, marked))
    if start == 0 and end == len(data):
        raise EditError(*EMPTY_RESULT)
    return _joined((data[:start], data[end:])), start


def insert(data: np.ndarray, other: np.ndarray, position: int) -> tuple[np.ndarray, int]:
    _check_cursor(data, position)
    if len(other) == 0:
        raise EditError(*NO_AUDIO)
    data, other = _same_channels(data, other)
    return _joined((data[:position], other, data[position:])), position


def overlay(data: np.ndarray, other: np.ndarray, start: int,
            main_volume: int, background_volume: int) -> tuple[np.ndarray, int]:
    _check_cursor(data, start)
    if len(other) == 0:
        raise EditError(*NO_AUDIO)
    if not (VOLUME_MIN <= main_volume <= VOLUME_MAX and VOLUME_MIN <= background_volume <= VOLUME_MAX):
        raise EditError(*INTERNAL_ERROR)
    if start == len(data):
        raise EditError(N_("O cursor está no final do áudio, então não há onde colocar o fundo sonoro."),
                        N_('Escolha "No início" ou mova o cursor no player.'))
    end = min(len(data), start + len(other))
    main_gain = main_volume / VOLUME_MAX
    background_gain = background_volume / VOLUME_MAX
    if data.shape[1] < other.shape[1]:
        result = np.empty((len(data), other.shape[1]), dtype=np.float32)
        result[:] = data
    else:
        result = data.copy()
    for offset in range(start, end, BLOCK_FRAMES):
        stop = min(offset + BLOCK_FRAMES, end)
        block = result[offset:stop]
        block *= main_gain
        block += other[offset - start:stop - start] * background_gain
        np.clip(block, -1.0, 1.0, out=block)
    return result, start


def background_start(data: np.ndarray, other: np.ndarray, where: str, cursor: int) -> int:
    if where == AT_START:
        return 0
    if where == AT_CURSOR:
        return cursor
    return max(0, len(data) - len(other))


def insert_position(data: np.ndarray, where: str, cursor: int) -> int:
    if where == AT_START:
        return 0
    if where == AT_CURSOR:
        return cursor
    return len(data)
