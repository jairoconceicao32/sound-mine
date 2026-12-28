import shutil
import sys
from collections.abc import Callable
from pathlib import Path

import wx

from src.controllers.confirmation import yes_no
from src.controllers.list_model import ListItem, ListModel
from src.controllers.settings import ButtonField, InfoField, SettingsForm, SettingsTab, TextField
from src.models.app_log import setup_logging
from src.models.audio_output import OutputCoordinator
from src.models.errors import START_SPEECH
from src.models.screen_manager import ScreenManager
from src.models.settings import Settings
from src.translator.catalog import CATALOG_NAME, MAX_LINE_CHARS, CatalogPhrase, CatalogSection, escape
from src.translator.language import LANG_SUFFIX, LANGUAGE_NAMES, PROGRAM_LANG_FOLDER, PROJECT_ROOT, TRANSLATED
from src.translator.phrases import PROGRAM_PHRASES, PhraseListError, read_phrases
from src.translator.session import SessionError, TranslationSession, load_catalog
from src.translator.sync import SOURCE_FOLDER, extract, report_lines, synchronize, synchronize_with
from src.view.announcer import Announcer
from src.view.confirm_screen import ConfirmScreen
from src.view.interface_sounds import InterfaceSounds
from src.view.list_screen import ListScreen
from src.view.settings_screen import SettingsScreen
from src.view.speaker import Speaker

EDITOR_TITLE = "Editor de traduções"
OPEN_TRANSLATION = "abrir a tradução"
SAVE_TRANSLATION = "salvar a tradução"
SYNCHRONIZE = "sincronizar as frases"
PREPARE_FOLDER = "preparar a pasta de traduções"
WORK_FOLDER_NAME = "traducoes"
WRITE_FAILED_MESSAGE = "Não foi possível gravar os arquivos de tradução."
PHRASES_FAILED_MESSAGE = "A lista de frases do editor não pôde ser lida. Nada foi alterado."
TRANSLATION_FIELD = "translation"
END_OF_LIST = "Fim da lista."
NO_MORE_PENDING = "Não há mais frases pendentes nesta lista."
FIRST_PHRASE = "Esta é a primeira frase."
COPIED_MESSAGE = "Original copiado."
COPY_FAILED_MESSAGE = "Não foi possível copiar o original."
PHRASE_HELP = (
    "Tab e Shift+Tab: passam pelos campos e botões.",
    "Enter na caixa de tradução: salva e vai para a próxima frase.",
    "Esc na caixa de tradução: desfaz a edição; um segundo Esc volta à lista sem gravar.",
    "Ctrl+Shift+C: copia a frase original, sem a dica, para a área de transferência.",
    "F1: exibe esta ajuda.",
)

Move = Callable[[TranslationSession, list[CatalogPhrase], int], tuple[int | None, str | None]]


def next_phrase(session: TranslationSession, phrases: list[CatalogPhrase],
                index: int) -> tuple[int | None, str | None]:
    if index + 1 < len(phrases):
        return index + 1, None
    return None, END_OF_LIST


def next_pending(session: TranslationSession, phrases: list[CatalogPhrase],
                 index: int) -> tuple[int | None, str | None]:
    for position in range(index + 1, len(phrases)):
        if not session.translation(phrases[position].text):
            return position, None
    return None, NO_MORE_PENDING


def previous_phrase(session: TranslationSession, phrases: list[CatalogPhrase],
                    index: int) -> tuple[int | None, str | None]:
    if index == 0:
        return index, FIRST_PHRASE
    return index - 1, None


def phrase_label(session: TranslationSession, phrase: CatalogPhrase) -> str:
    return f"{phrase.text}: {session.translation(phrase.text) or 'pendente'}"


def pending_label(name: str, pending: int, total: int) -> str:
    if total == 0:
        return f"{name}: nenhuma frase"
    if pending == 0:
        return f"{name}: completa"
    return f"{name}: {pending} pendentes de {total}"


def max_translation_length(text: str) -> int:
    return max(1, MAX_LINE_CHARS - len(escape(text)) - 1)


class TranslationEditor:
    def __init__(self, manager: ScreenManager, lang_folder: Path = PROGRAM_LANG_FOLDER,
                 source_folder: Path = SOURCE_FOLDER, root: Path = PROJECT_ROOT,
                 phrases_path: Path = PROGRAM_PHRASES) -> None:
        self.manager = manager
        self._lang_folder = lang_folder
        self._source_folder = source_folder
        self._root = root
        self._phrases_path = phrases_path
        self._code_info: tuple[list[list[str]], dict[str, str]] | None = None

    def start(self) -> None:
        self.manager.push(ListScreen(self.manager.parent, self.manager, self._main_list(), main_menu=True))

    def has_source(self) -> bool:
        return self._source_folder.is_dir()

    def can_synchronize(self) -> bool:
        return self.has_source() or self._phrases_path.is_file()

    def session(self, code: str) -> TranslationSession:
        menus, letters = self._menus_and_letters()
        return TranslationSession(code, load_catalog(self._lang_folder), self._lang_folder, menus, letters)

    def _menus_and_letters(self) -> tuple[list[list[str]], dict[str, str]]:
        if self._code_info is None:
            if self.has_source():
                extraction = extract(self._source_folder, self._root)
                self._code_info = (extraction.menus, extraction.letters)
            else:
                try:
                    extraction = read_phrases(self._phrases_path).extraction
                    self._code_info = (extraction.menus, extraction.letters)
                except PhraseListError:
                    self._code_info = ([], {})
        return self._code_info

    def _main_list(self) -> ListModel:
        def items() -> list[ListItem]:
            found = [ListItem(self._language_label(code), lambda code=code: self._open_language(code))
                     for code in TRANSLATED]
            if self.can_synchronize():
                found.append(ListItem("Sincronizar frases com o programa", self._synchronize))
            found.append(ListItem("Sair", self.manager.close))
            return found

        return ListModel(f"{EDITOR_TITLE} do Sound Mine",
                         lambda: f"{EDITOR_TITLE} do Sound Mine. Escolha o idioma.", items)

    def _language_label(self, code: str) -> str:
        name = LANGUAGE_NAMES[code]
        try:
            session = self.session(code)
        except SessionError:
            return f"{name}: indisponível"
        return pending_label(session.name, session.pending_count(), len(session.all_phrases()))

    def _open_language(self, code: str) -> None:
        try:
            session = self.session(code)
        except SessionError as error:
            self.manager.announcer.error(str(error), OPEN_TRANSLATION)
            return
        self.manager.push(ListScreen(self.manager.parent, self.manager, self._language_list(session)))

    def _language_list(self, session: TranslationSession) -> ListModel:
        def intro() -> str:
            return (f"Traduzindo para {session.name}. {session.pending_count()} frases pendentes "
                    f"de {len(session.all_phrases())}. Escolha uma seção.")

        def items() -> list[ListItem]:
            found = []
            pending = session.pending_count()
            if pending:
                found.append(ListItem(f"Traduzir todas as pendentes: {pending}",
                                      lambda: self._translate_pending(session)))
            for section in session.sections():
                label = pending_label(section.title, session.pending_count(section.phrases),
                                      len(section.phrases))
                found.append(ListItem(label, lambda section=section: self._open_section(session, section)))
            found.append(ListItem("Voltar", self.manager.pop))
            return found

        return ListModel(f"Traduzindo para {session.name}", intro, items)

    def _translate_pending(self, session: TranslationSession) -> None:
        phrases = session.pending_phrases()
        if phrases:
            self.edit(session, phrases, 0, "Pendentes")

    def _open_section(self, session: TranslationSession, section: CatalogSection) -> None:
        phrases = list(section.phrases)
        holder: list[ListModel] = []

        def intro() -> str:
            return f"{pending_label(section.title, session.pending_count(phrases), len(phrases))}."

        def items() -> list[ListItem]:
            found = [ListItem(phrase_label(session, phrase),
                              lambda index=index: self.edit(session, phrases, index, section.title, holder[0]))
                     for index, phrase in enumerate(phrases)]
            found.append(ListItem("Voltar", self.manager.pop))
            return found

        model = ListModel(section.title, intro, items)
        holder.append(model)
        self.manager.push(ListScreen(self.manager.parent, self.manager, model))

    def edit(self, session: TranslationSession, phrases: list[CatalogPhrase], index: int,
             list_title: str, list_model: ListModel | None = None) -> SettingsScreen:
        phrase = phrases[index]
        screen: list[SettingsScreen] = []

        def back() -> None:
            if list_model is not None:
                list_model.index = index
            self.manager.pop_through(screen[0])

        def submit(move: Move) -> None:
            value = form.values[TRANSLATION_FIELD]
            check = session.check(phrase.text, value)
            if check.error:
                self.manager.speaker.speak(check.error)
                return
            if check.warning:
                def cancel() -> None:
                    self.manager.pop()

                self.manager.push(ConfirmScreen(self.manager.parent, self.manager, yes_no(
                    "Confirmar tradução", check.warning, lambda: finish(move, value), cancel, cancel,
                    default_yes=False)))
                return
            finish(move, value)

        def finish(move: Move, value: str) -> None:
            try:
                session.save(phrase.text, value)
            except SessionError as error:
                while self.manager.current is not screen[0]:
                    self.manager.pop()
                self.manager.announcer.error(str(error), SAVE_TRANSLATION)
                return
            target, notice = move(session, phrases, index)
            if target == index:
                while self.manager.current is not screen[0]:
                    self.manager.pop()
                self.manager.speaker.speak(notice or "")
                return
            if list_model is not None:
                list_model.index = index if target is None else target
                list_model.notice = notice
            self.manager.pop_through(screen[0])
            if target is not None:
                self.edit(session, phrases, target, list_title, list_model)
            elif list_model is None and notice:
                self.manager.speaker.speak(notice)

        def copy_original() -> None:
            if copy_to_clipboard(phrase.text):
                self.manager.speaker.speak(COPIED_MESSAGE)
            else:
                self.manager.speaker.speak(COPY_FAILED_MESSAGE)

        form = SettingsForm(
            title=f"{list_title}, frase {index + 1} de {len(phrases)}",
            tabs=[SettingsTab("Frase", [
                InfoField("Original em português",
                          f"{phrase.text} Dica: {phrase.hint}" if phrase.hint else phrase.text),
                TextField(TRANSLATION_FIELD, f"Tradução para {session.name}",
                          max_translation_length(phrase.text), lambda: submit(next_phrase)),
            ])],
            buttons=[
                ButtonField("Salvar e próxima", lambda: submit(next_phrase)),
                ButtonField("Salvar e próxima pendente", lambda: submit(next_pending)),
                ButtonField("Salvar e anterior", lambda: submit(previous_phrase)),
                ButtonField("Voltar para a lista", back),
                ButtonField("Copiar original", copy_original),
            ],
            values={TRANSLATION_FIELD: session.translation(phrase.text)},
            show_tab_selector=False,
            on_copy=copy_original,
            help_lines=PHRASE_HELP,
        )
        screen.append(SettingsScreen(self.manager.parent, self.manager, form))
        self.manager.push(screen[0])
        return screen[0]

    def _synchronize(self) -> None:
        try:
            if self.has_source():
                report = synchronize(self._source_folder, self._lang_folder, self._root)
            else:
                phrases = read_phrases(self._phrases_path)
                report = synchronize_with(phrases.catalog, phrases.extraction, self._lang_folder)
        except PhraseListError as error:
            self.manager.announcer.error(PHRASES_FAILED_MESSAGE, SYNCHRONIZE, error)
            return
        except OSError as error:
            self.manager.announcer.error(WRITE_FAILED_MESSAGE, SYNCHRONIZE, error)
            return
        self._code_info = None
        self.manager.announcer.dialog("\n".join(report_lines(report)), "Sincronização")


def copy_to_clipboard(text: str) -> bool:
    clipboard = wx.TheClipboard
    if not clipboard.Open():
        return False
    try:
        copied = clipboard.SetData(wx.TextDataObject(text))
    finally:
        clipboard.Close()
    if copied:
        clipboard.Flush()
    return copied


def prepare_work_folder(work_folder: Path, program_folder: Path = PROGRAM_LANG_FOLDER,
                        phrases_path: Path = PROGRAM_PHRASES) -> None:
    if (work_folder / CATALOG_NAME).is_file():
        return
    phrases = read_phrases(phrases_path)
    work_folder.mkdir(parents=True, exist_ok=True)
    for code in TRANSLATED:
        source = program_folder / f"{code}{LANG_SUFFIX}"
        target = work_folder / source.name
        if source.is_file() and not target.exists():
            shutil.copyfile(source, target)
    synchronize_with(phrases.catalog, phrases.extraction, work_folder)


def main(version: str) -> None:
    app = wx.App(False)
    title = f"{EDITOR_TITLE} - {version}"
    frame = wx.Frame(None, title=title, size=(500, 400))
    speaker = Speaker()
    setup_logging(version, speaker.available)
    outputs = OutputCoordinator()
    sounds = InterfaceSounds(outputs=outputs)
    announcer = Announcer(frame, speaker, title)
    manager = ScreenManager(frame, announcer, speaker, sounds, title, Settings(), outputs)
    frame.Centre()
    frame.Show()
    if not speaker.available:
        announcer.error(
            "A fala pelo leitor de tela não está disponível. "
            "Instale as dependências com: python -m pip install -r requirements.txt",
            START_SPEECH,
        )
    lang_folder = PROGRAM_LANG_FOLDER
    if getattr(sys, "frozen", False):
        lang_folder = Path(sys.executable).resolve().parent / WORK_FOLDER_NAME
        try:
            prepare_work_folder(lang_folder)
        except PhraseListError as error:
            announcer.error(PHRASES_FAILED_MESSAGE, PREPARE_FOLDER, error)
        except OSError as error:
            announcer.error(WRITE_FAILED_MESSAGE, PREPARE_FOLDER, error)
    TranslationEditor(manager, lang_folder).start()
    app.MainLoop()
