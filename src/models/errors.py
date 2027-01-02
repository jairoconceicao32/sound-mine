from collections.abc import Mapping

from src.translator.language import N_, _, formatted

OPEN_FILE = N_("abrir arquivo")
REMOVE = N_("remover trecho")
ADD_AUDIO = N_("adicionar áudio")
ADD_BACKGROUND = N_("adicionar fundo sonoro")
UNDO = N_("desfazer")
APPLY_EFFECT = N_("aplicar efeito")
SAVE = N_("salvar")
PLAY = N_("tocar arquivo")
RUN_OPTION = N_("executar a opção")
START_SPEECH = N_("iniciar a fala")
LOAD_SETTINGS = N_("carregar as configurações")
SAVE_SETTINGS = N_("salvar as configurações")
INSTALL_TRANSLATION = N_("instalar a tradução")
RESTORE_TRANSLATIONS = N_("restaurar as traduções originais")
CHECK_UPDATES = N_("verificar atualizações")
UPDATE_PROGRAM = N_("atualizar o programa")
CREATE_SHORTCUT = N_("criar o atalho")
READ_CHANGES = N_("ler as mudanças do programa")


class SoundMineError(Exception):
    def __init__(self, reason: str, hint: str | None = None,
                 values: Mapping[str, object] | None = None) -> None:
        self.values = dict(values or {})
        super().__init__(reason.format(**self.values) if self.values else reason)
        self.reason = reason
        self.hint = hint


MEMORY_HINT = N_("Aumente o valor de Memória em megabytes, em Configurações, guia Desempenho.")
AUTOMATIC_MEMORY_HINT = N_("Feche outros programas para liberar memória e abra o arquivo novamente.")
LARGE_FILES_HINT = N_("Marque a opção Permitir edição de arquivos grandes, em Configurações, guia Desempenho.")


def memory_hint(memory_mb: int, large_file_editing: bool = True) -> str:
    if memory_mb > 0:
        return MEMORY_HINT
    return AUTOMATIC_MEMORY_HINT if large_file_editing else LARGE_FILES_HINT


def _translated(text: str, values: Mapping[str, object]) -> str:
    return formatted(text, **values) if values else _(text)


def user_message(error: BaseException) -> str:
    if isinstance(error, SoundMineError):
        reason = _translated(error.reason, error.values)
        return f"{reason} {_translated(error.hint, error.values)}" if error.hint else reason
    return str(error)


def unexpected_option_message(label: str) -> str:
    return formatted("Ocorreu um erro inesperado na opção {opção}. Tente novamente.", opção=label)


def error_title(operation: str | None = None) -> str:
    if operation is None or not operation.strip():
        return _("Erro")
    return formatted("Erro ao {operação}", operação=_(operation.strip()))
