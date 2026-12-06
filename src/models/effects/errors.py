from src.models.errors import SoundMineError
from src.translator.language import N_

INTERNAL_ERROR = (N_("Não foi possível concluir o efeito por um erro interno."), N_("Tente novamente."))


class EffectError(SoundMineError):
    pass
