import logging
import queue
import threading

logger = logging.getLogger(__name__)

_SILENCE = object()
_STOP = object()


def _create_sapi():
    import pythoncom
    pythoncom.CoInitialize()
    from accessible_output2.outputs.sapi5 import SAPI5
    return SAPI5()


class SapiWorker:
    def __init__(self, factory=_create_sapi) -> None:
        self._factory = factory
        self._queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="fala-sapi", daemon=True)
        self._thread.start()

    def speak(self, text: str, interrupt: bool = False) -> None:
        if interrupt:
            self._discard_pending()
        self._queue.put((text, interrupt))

    def silence(self) -> None:
        self._discard_pending()
        self._queue.put(_SILENCE)

    def close(self, timeout: float = 5.0) -> None:
        self._discard_pending()
        self._queue.put(_STOP)
        self._thread.join(timeout)

    def _discard_pending(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def _run(self) -> None:
        try:
            output = self._factory()
        except Exception:
            logger.exception("Não foi possível iniciar a voz do Windows.")
            output = None
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            if output is None:
                continue
            try:
                if item is _SILENCE:
                    output.silence()
                else:
                    text, interrupt = item
                    output.speak(text, interrupt=interrupt)
            except Exception as error:
                logger.warning("Falha ao falar pela voz do Windows (%s).", type(error).__name__)


class Speaker:
    def __init__(self, worker_factory=SapiWorker) -> None:
        self._output = None
        self._last = None
        self._sapi_class = None
        self._worker = None
        self._worker_factory = worker_factory
        try:
            from accessible_output2.outputs.auto import Auto
            from accessible_output2.outputs.sapi5 import SAPI5
            self._output = Auto()
            self._sapi_class = SAPI5
        except Exception:
            logger.exception("Não foi possível iniciar a fala pelo leitor de tela.")

    @property
    def available(self) -> bool:
        return self._output is not None

    @property
    def screen_reader_active(self) -> bool:
        if self._output is None:
            return False
        try:
            current = self._output.get_first_available_output()
        except Exception as error:
            logger.warning("Falha ao consultar o leitor de tela (%s).", type(error).__name__)
            return False
        return current is not None and not self._is_sapi(current)

    def speak(self, text: str, interrupt: bool = True) -> None:
        if self._output is None or not text:
            return
        try:
            current = self._output.get_first_available_output()
            if current is None:
                return
            if self._last is not None and self._last is not current:
                self._silence(self._target(self._last))
            self._last = current
            self._target(current).speak(text, interrupt=interrupt)
        except Exception as error:
            logger.warning("Falha ao falar pelo leitor de tela (%s).", type(error).__name__)

    def _target(self, output):
        if not self._is_sapi(output):
            return output
        if self._worker is None:
            self._worker = self._worker_factory()
        return self._worker

    def _is_sapi(self, output) -> bool:
        return self._sapi_class is not None and isinstance(output, self._sapi_class)

    @staticmethod
    def _silence(output) -> None:
        try:
            output.silence()
        except Exception as error:
            logger.warning("Falha ao interromper a fala anterior (%s).", type(error).__name__)
