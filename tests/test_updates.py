import hashlib
import io
import logging
import tempfile
import threading
import zipfile
from pathlib import Path
from unittest import mock

import wx

from src.controllers import updates as updates_module
from src.controllers.main_menu import build_main_menu
from src.controllers.updates import (
    ALREADY_CHECKING_TEXT,
    APPLY_FAILED_TEXT,
    CHECK_MESSAGES,
    CHECKING_TEXT,
    CLOSING_PORTABLE_TEXT,
    DOWNLOAD_CANCELED_TEXT,
    DOWNLOAD_MESSAGES,
    NO_NOTES_TEXT,
    NOTES_OPTION,
    OFFER_INSTALL,
    PORTABLE_DOWNLOAD_SHARE,
    PORTABLE_MESSAGES,
    UPDATED_TEXT,
    UP_TO_DATE_TEXT,
    Updates,
)
from src.models.audio_save import SaveCanceled
from src.models.errors import CHECK_UPDATES, UPDATE_PROGRAM
from src.models.update_check import Asset, CheckFailure, Release, UpdateCheckError
from src.models.update_download import DownloadFailure, UpdateDownloadError
from src.models.update_install import MARKER_NAME, InstallKind, UpdateInstallError, write_pending
from src.models.update_portable import PortableFailure, PortableUpdateError, backups
from src.view.notes_screen import NotesScreen
from src.view.save_screen import SaveScreen
from tests.test_exit_flow import FakeAnnouncer, MainMenu, ScreenFlowCase, flush
from tests.test_save_screen import wait_until
from tests.test_update_portable import NEW_FILES, make_program

_app: wx.App | None = None

NAME = "SoundMine.zip"


def zip_payload() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Sound Mine/", b"")
        for name, data in NEW_FILES.items():
            archive.writestr(name, data)
    return buffer.getvalue()


PAYLOAD = zip_payload()


def setUpModule() -> None:
    global _app
    _app = wx.GetApp() or wx.App(False)


def release(version=(0, 2, 0), notes: str = "", data: bytes = PAYLOAD) -> Release:
    text = ".".join(map(str, version))
    name = "SoundMine.zip"
    return Release(version, f"v{text}", Asset(
        name, f"https://github.com/jairoconceicao32/sound-mine/releases/download/v{text}/{name}",
        len(data), hashlib.sha256(data).hexdigest()), {"pt": notes} if notes else {})


class UpdateSettings:
    disable_tips = False
    disable_update_check = False


class InfoAnnouncer(FakeAnnouncer):
    def info(self, message: str) -> None:
        self._log.append(f"info: {message}")


class UpdatesCase(ScreenFlowCase):
    def setUp(self) -> None:
        super().setUp()
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.manager.announcer = InfoAnnouncer(self.log)
        self.manager.settings = UpdateSettings()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "Sound Mine" / "atualizacao"
        self.kind = InstallKind.PORTABLE
        self.program = make_program(self.folder.parent.parent / "portatil", "antigo")
        self.writable = True
        self.applied: list[tuple[Path, Path]] = []
        self.apply_error: BaseException | None = None
        self.result: Release | None = None
        self.error: BaseException | None = None
        self.checks = 0
        self.now = 100.0
        self.delays: list[int] = []
        self.translation_codes: list[str] = []
        self.translation_error: BaseException | None = None
        self.translation_checks: list[str] = []
        self.forgotten: list[str] = []
        self.reloads = 0

    def translations(self, installed: str) -> list[str]:
        self.translation_checks.append(installed)
        if self.translation_error is not None:
            raise self.translation_error
        return self.translation_codes

    def reload(self) -> bool:
        self.reloads += 1
        return True

    def later(self, delay_ms: int, action) -> None:
        self.delays.append(delay_ms)
        action()

    def check(self, installed: str) -> Release | None:
        self.checks += 1
        if self.error is not None:
            raise self.error
        return self.result

    def apply_portable(self, staging: Path, program: Path) -> None:
        if self.apply_error is not None:
            raise self.apply_error
        self.applied.append((staging, program))

    def updates(self, installed: str = "0.1.0", background=None) -> Updates:
        return Updates(self.manager, installed, check=self.check, kind=lambda: self.kind,
                       folder=lambda: self.folder, background=background or (lambda work: work()),
                       schedule=wx.CallAfter,
                       program=lambda: self.program, writable=lambda folder: self.writable,
                       apply_portable=self.apply_portable, later=self.later, clock=lambda: self.now,
                       translations=self.translations, forget_translations=self.forgotten.append,
                       reload=self.reload)

    def start(self, updates: Updates) -> None:
        updates.main_menu_shown()
        flush()

    def closed(self) -> bool:
        flush()
        return self.program_closed()


class CheckTests(UpdatesCase):
    def test_automatic_check_offers_new_version_on_main_menu(self):
        self.result = release()
        self.start(self.updates())
        self.assertEqual(self.checks, 1)
        self.confirmation()
        self.assertIn(f"fala: {OFFER_INSTALL}", self.log)

    def test_automatic_check_can_be_disabled(self):
        self.manager.settings.disable_update_check = True
        self.result = release()
        self.start(self.updates())
        self.assertEqual(self.checks, 0)
        self.assertIs(self.manager.current, self.main_menu)

    def test_automatic_check_failure_is_silent(self):
        self.error = UpdateCheckError(CheckFailure.CONNECTION, "sem rede")
        self.start(self.updates())
        self.assertIs(self.manager.current, self.main_menu)
        self.assertFalse([line for line in self.log if line.startswith(("erro", "fala", "info"))])

    def test_automatic_check_without_update_is_silent(self):
        self.start(self.updates())
        self.assertIs(self.manager.current, self.main_menu)
        self.assertNotIn(f"fala: {UP_TO_DATE_TEXT}", self.log)
        self.assertEqual(self.delays, [])

    def test_offer_waits_for_main_menu(self):
        works = []
        updates = self.updates(background=works.append)
        self.result = release()
        self.start(updates)
        other = MainMenu(self.manager.parent, self.manager)
        self.manager.push(other)
        works[0]()
        flush()
        self.assertIs(self.manager.current, other)
        self.manager.pop()
        updates.main_menu_shown()
        flush()
        self.confirmation()

    def test_manual_check_without_update(self):
        self.manager.settings.disable_update_check = True
        updates = self.updates()
        self.start(updates)
        updates.check_now()
        flush()
        self.assertIn(f"fala: {CHECKING_TEXT}", self.log)
        self.assertIn(f"fala: {UP_TO_DATE_TEXT}", self.log)
        self.assertLess(self.log.index(f"fala: {CHECKING_TEXT}"), self.log.index(f"fala: {UP_TO_DATE_TEXT}"))
        self.assertEqual(self.delays, [1500])

    def test_manual_check_failures_are_reported(self):
        self.manager.settings.disable_update_check = True
        updates = self.updates()
        self.start(updates)
        for failure in CheckFailure:
            with self.subTest(failure=failure):
                self.log.clear()
                self.error = UpdateCheckError(failure, "x")
                updates.check_now()
                flush()
                self.assertIn(f"erro [{CHECK_UPDATES}]: {CHECK_MESSAGES[failure]}", self.log)

    def test_manual_check_while_checking(self):
        self.manager.settings.disable_update_check = True
        works = []
        updates = self.updates(background=works.append)
        self.start(updates)
        updates.check_now()
        updates.check_now()
        self.assertIn(f"fala: {ALREADY_CHECKING_TEXT}", self.log)
        self.assertEqual(len(works), 1)

    def test_manual_check_offers_new_version(self):
        self.manager.settings.disable_update_check = True
        updates = self.updates()
        self.start(updates)
        self.result = release()
        updates.check_now()
        flush()
        self.confirmation()

    def test_main_menu_has_check_option(self):
        called = []
        menu = build_main_menu(self.manager, lambda: called.append(True))
        item = next(item for item in menu.items if item.label == "Verificar atualizações")
        self.assertEqual(item.key, "V")
        item.action()
        self.assertEqual(called, [True])

    def test_invalid_program_version_is_refused(self):
        with self.assertRaises(ValueError):
            Updates(self.manager, "0.1.0 DEV")


class TranslationTests(UpdatesCase):
    def use_language(self, code: str) -> None:
        patcher = mock.patch.object(updates_module, "current_language", return_value=code)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_check_looks_for_corrections_of_installed_version(self):
        self.start(self.updates("1.1.2"))
        self.assertEqual(self.translation_checks, ["1.1.2"])

    def test_old_corrections_are_forgotten_on_start(self):
        self.manager.settings.disable_update_check = True
        self.start(self.updates("1.1.2"))
        self.assertEqual(self.forgotten, ["1.1.2"])
        self.assertEqual(self.translation_checks, [])

    def test_copy_running_from_source_does_not_touch_translations(self):
        self.kind = InstallKind.SOURCE
        updates = self.updates()
        self.start(updates)
        updates.check_now()
        flush()
        self.assertEqual(self.forgotten, [])
        self.assertEqual(self.translation_checks, [])

    def test_correction_of_current_language_is_announced(self):
        self.use_language("en")
        self.translation_codes = ["en", "es"]
        self.start(self.updates())
        self.assertEqual(self.reloads, 1)
        self.assertIn(f"fala: {updates_module.TRANSLATION_UPDATED_TEXT}", self.log)

    def test_correction_of_other_language_is_silent(self):
        self.use_language("en")
        self.translation_codes = ["es"]
        self.start(self.updates())
        self.assertEqual(self.reloads, 1)
        self.assertNotIn(f"fala: {updates_module.TRANSLATION_UPDATED_TEXT}", self.log)

    def test_announcement_comes_after_offer(self):
        self.use_language("en")
        self.translation_codes = ["en"]
        self.result = release()
        self.start(self.updates())
        self.confirmation()
        self.assertLess(self.log.index(f"fala: {OFFER_INSTALL}"),
                        self.log.index(f"fala: {updates_module.TRANSLATION_UPDATED_TEXT}"))

    def test_translation_failure_does_not_affect_program_check(self):
        self.manager.settings.disable_update_check = True
        self.translation_error = UpdateCheckError(CheckFailure.CONNECTION, "sem rede")
        updates = self.updates()
        self.start(updates)
        updates.check_now()
        flush()
        self.assertIn(f"fala: {UP_TO_DATE_TEXT}", self.log)
        self.assertFalse([line for line in self.log if line.startswith("erro")])

    def test_unexpected_translation_failure_is_contained(self):
        self.translation_error = RuntimeError("falha")
        self.result = release()
        self.start(self.updates())
        self.confirmation()


class PortableTests(UpdatesCase):
    def test_copy_running_from_source_gets_no_offer(self):
        self.kind = InstallKind.SOURCE
        self.result = release()
        updates = self.updates()
        self.start(updates)
        updates.check_now()
        flush()
        self.assertNotIn(f"fala: {OFFER_INSTALL}", self.log)
        self.assertEqual(self.applied, [])
        self.assertFalse(self.folder.exists())
        self.assertIs(self.manager.current, self.main_menu)


class DownloadFlowTests(UpdatesCase):
    def fake_download(self, outcome=None, wait: threading.Event | None = None):
        def download(found: Release, folder: Path, report) -> Path:
            folder.mkdir(parents=True, exist_ok=True)
            report(0.5)
            if wait is not None:
                wait.wait(5)
                report(0.9)
            if outcome is not None:
                raise outcome
            path = folder / found.name
            path.write_bytes(PAYLOAD)
            return path
        patcher = mock.patch.object(updates_module, "download", side_effect=download)
        patcher.start()
        self.addCleanup(patcher.stop)

    def accept(self) -> None:
        self.result = release()
        self.start(self.updates())
        self.choose("Sim")

    def test_download_screen_shows_progress_bar_and_blocks_closing(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.fake_download(wait=gate)
        self.accept()
        self.assertTrue(wait_until(lambda: isinstance(self.manager.current, SaveScreen)))
        screen = self.manager.current
        self.assertIsNotNone(screen._bar)
        expected = 0.5 * PORTABLE_DOWNLOAD_SHARE
        self.assertTrue(wait_until(lambda: screen._sync() or screen._bar.fraction == expected))
        self.assertTrue(screen.refuses_close())
        gate.set()
        self.assertTrue(wait_until(lambda: self.applied))

    def test_cancel_with_escape(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.fake_download(outcome=SaveCanceled(), wait=gate)
        self.accept()
        self.assertTrue(wait_until(lambda: isinstance(self.manager.current, SaveScreen)))
        self.press(wx.WXK_ESCAPE)
        gate.set()
        self.assertTrue(wait_until(lambda: f"fala: {DOWNLOAD_CANCELED_TEXT}" in self.log))
        self.assertEqual(self.applied, [])
        self.assertFalse(self.folder.exists())
        self.assertFalse(self.closed())

    def test_download_failures_are_reported_and_nothing_is_installed(self):
        for failure in DownloadFailure:
            with self.subTest(failure=failure):
                self.log.clear()
                with mock.patch.object(updates_module, "download",
                                       side_effect=UpdateDownloadError(failure, "x")):
                    self.result = release()
                    updates = self.updates()
                    self.start(updates)
                    self.choose("Sim")
                    message = f"erro [{UPDATE_PROGRAM}]: {DOWNLOAD_MESSAGES[failure]}"
                    self.assertTrue(wait_until(lambda: message in self.log))
                self.assertEqual(self.applied, [])
                self.assertFalse(self.folder.exists())
                self.assertFalse(self.closed())
                self.assertIs(self.manager.current, self.main_menu)

    def test_marker_write_failure_keeps_program_open(self):
        self.fake_download()
        patcher = mock.patch.object(updates_module, "write_pending",
                                    side_effect=UpdateInstallError("PermissionError"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.accept()
        message = f"erro [{UPDATE_PROGRAM}]: {APPLY_FAILED_TEXT}"
        self.assertTrue(wait_until(lambda: message in self.log))
        self.assertEqual(self.applied, [])
        self.assertFalse(self.folder.exists())
        self.assertFalse(self.closed())

    def test_declining_keeps_everything(self):
        self.fake_download()
        self.result = release()
        self.start(self.updates())
        self.choose("Não")
        flush()
        self.assertIs(self.manager.current, self.main_menu)
        self.assertEqual(self.applied, [])


class PendingTests(UpdatesCase):
    def prepare(self, payload: bytes = PAYLOAD) -> None:
        self.folder.mkdir(parents=True)
        (self.folder / NAME).write_bytes(payload)
        write_pending(self.folder, "0.2.0", release().package)

    def test_success_is_announced_and_files_removed(self):
        self.prepare()
        self.start(self.updates("0.2.0"))
        self.assertIn(f"concluído: {UPDATED_TEXT}", self.log)
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.checks, 0)

    def test_failure_declined_keeps_package(self):
        self.prepare()
        self.start(self.updates("0.1.0"))
        self.choose("Não")
        flush()
        self.assertTrue((self.folder / NAME).exists())
        self.assertTrue((self.folder / MARKER_NAME).exists())
        self.assertEqual(self.applied, [])

    def test_invalid_marker_is_cleaned(self):
        self.folder.mkdir(parents=True)
        (self.folder / MARKER_NAME).write_text("lixo")
        self.start(self.updates())
        self.assertFalse(self.folder.exists())

    def test_leftover_files_without_marker_are_cleaned(self):
        self.folder.mkdir(parents=True)
        (self.folder / (NAME + ".part")).write_bytes(b"x")
        self.start(self.updates())
        self.assertFalse(self.folder.exists())

    def test_old_installer_marker_is_discarded(self):
        self.folder.mkdir(parents=True)
        old = Asset("SoundMine-0.2.0-setup.exe", "https://github.com/x", len(PAYLOAD),
                    hashlib.sha256(PAYLOAD).hexdigest())
        (self.folder / old.name).write_bytes(PAYLOAD)
        write_pending(self.folder, "0.2.0", old)
        self.start(self.updates("0.1.0"))
        self.assertEqual(self.applied, [])
        self.assertFalse(self.folder.exists())
        self.assertIs(self.manager.current, self.main_menu)


class NotesTests(UpdatesCase):
    def open_notes(self, notes: str = "- Correção do salvamento\n- Novo efeito") -> NotesScreen:
        self.result = release(notes=notes)
        self.start(self.updates())
        self.choose(NOTES_OPTION)
        flush()
        screen = self.manager.current
        self.assertIsInstance(screen, NotesScreen)
        return screen

    def test_offer_has_notes_option(self):
        self.result = release()
        self.start(self.updates())
        self.assertEqual(self.confirmation().selected, "Sim")
        self.assertIn(NOTES_OPTION, self.confirmation()._confirmation.labels)

    def test_notes_show_release_text(self):
        screen = self.open_notes()
        self.assertEqual(screen.text, "- Correção do salvamento\n- Novo efeito")
        self.assertEqual(screen.title, "Novidades da versão 0.2.0")
        self.assertIs(screen.focus_target(), screen._text)

    def test_release_without_notes(self):
        screen = self.open_notes("")
        self.assertEqual(screen.text, NO_NOTES_TEXT)

    def test_close_button_returns_to_offer(self):
        screen = self.open_notes()
        self.press(wx.WXK_TAB)
        self.assertTrue(screen.focused_close)
        self.press(wx.WXK_RETURN)
        flush()
        confirmation = self.confirmation()
        self.assertEqual(confirmation.selected, NOTES_OPTION)
        self.assertIn(f"fala: {OFFER_INSTALL}", self.log)

    def test_escape_returns_to_offer_and_update_still_works(self):
        patcher = mock.patch.object(updates_module, "download", side_effect=self.fake_download)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.open_notes()
        self.press(wx.WXK_ESCAPE)
        flush()
        self.letter("S")
        self.assertEqual(self.confirmation().selected, "Sim")
        self.press(wx.WXK_RETURN)
        self.assertTrue(wait_until(lambda: self.applied))

    def test_text_keys_go_to_the_text_field(self):
        screen = self.open_notes()
        from src.view.keys import Command, KeyCommand
        for command in (Command.UP, Command.DOWN, Command.HOME, Command.END, Command.PAGE_DOWN):
            self.assertTrue(screen.passes_key(KeyCommand(command)))
        self.assertFalse(screen.passes_key(KeyCommand(Command.BACK)))

    def fake_download(self, found, folder, report):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / found.name
        path.write_bytes(PAYLOAD)
        return path


class SettingsTests(UpdatesCase):
    def test_setting_defaults_to_automatic_check(self):
        from src.models.settings import Settings, settings_from
        self.assertFalse(Settings().disable_update_check)
        settings, corrected = settings_from({"disable_tips": True})
        self.assertFalse(settings.disable_update_check)
        settings, corrected = settings_from({"disable_update_check": True})
        self.assertTrue(settings.disable_update_check)

    def test_settings_form_has_the_option(self):
        from src.controllers.settings import build_settings_form
        from src.models.settings import Settings
        self.manager.settings = Settings(disable_update_check=True)
        form = build_settings_form(self.manager, Path(tempfile.gettempdir()) / "nao_usado.dat")
        self.assertTrue(form.values["disable_update_check"])
        keys = [getattr(field, "key", None) for tab in form.tabs for field in tab.fields]
        self.assertIn("disable_update_check", keys)


class PortableFlowTests(UpdatesCase):
    def serve(self, data: bytes | None = None) -> None:
        payload = PAYLOAD if data is None else data

        def fake(asset, folder, report):
            folder.mkdir(parents=True, exist_ok=True)
            report(0.5)
            path = folder / asset.name
            path.write_bytes(payload)
            return path

        patcher = mock.patch.object(updates_module, "download", side_effect=fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def accept(self, data: bytes | None = None) -> None:
        self.serve(data)
        self.result = release()
        self.start(self.updates())
        self.assertIn(f"fala: {OFFER_INSTALL}", self.log)
        self.choose("Sim")

    def test_portable_copy_downloads_extracts_and_applies(self):
        self.accept()
        self.assertTrue(wait_until(lambda: self.applied))
        staging, program = self.applied[0]
        self.assertEqual(program, self.program)
        self.assertEqual((staging / "Sound Mine.exe").read_bytes(), b"novo exe")
        self.assertIn(f"concluído: {CLOSING_PORTABLE_TEXT}", self.log)
        self.assertTrue((self.folder / MARKER_NAME).exists())
        self.assertTrue(wait_until(self.program_closed))
        self.assertEqual((self.program / "Sound Mine.exe").read_bytes(), b"antigo exe")

    def test_read_only_folder_gets_no_offer(self):
        self.writable = False
        self.result = release()
        self.start(self.updates())
        self.assertNotIn(f"fala: {OFFER_INSTALL}", self.log)
        self.assertIs(self.manager.current, self.main_menu)

    def test_invalid_package_changes_nothing(self):
        self.accept(b"nao e zip")
        message = f"erro [{UPDATE_PROGRAM}]: {PORTABLE_MESSAGES[PortableFailure.INVALID]}"
        self.assertTrue(wait_until(lambda: message in self.log))
        self.assertEqual(self.applied, [])
        self.assertFalse(self.folder.exists())
        self.assertFalse(self.closed())

    def test_apply_start_failure_keeps_program_open(self):
        self.apply_error = PortableUpdateError(PortableFailure.APPLY, "x")
        self.accept()
        message = f"erro [{UPDATE_PROGRAM}]: {APPLY_FAILED_TEXT}"
        self.assertTrue(wait_until(lambda: message in self.log))
        self.assertFalse(self.folder.exists())
        self.assertFalse(self.closed())

    def prepare_pending(self, data: bytes | None = None) -> None:
        self.folder.mkdir(parents=True)
        asset = release().package
        (self.folder / asset.name).write_bytes(PAYLOAD if data is None else data)
        write_pending(self.folder, "0.2.0", asset)

    def test_success_removes_backups_and_announces(self):
        self.prepare_pending()
        exe_backup, internal_backup, docs_backup = backups(self.program)
        exe_backup.write_bytes(b"x")
        internal_backup.mkdir()
        docs_backup.mkdir()
        self.start(self.updates("0.2.0"))
        self.assertIn(f"concluído: {UPDATED_TEXT}", self.log)
        self.assertFalse(any(path.exists() for path in backups(self.program)))
        self.assertFalse(self.folder.exists())

    def test_failure_retry_extracts_again_and_applies(self):
        self.prepare_pending()
        self.start(self.updates("0.1.0"))
        self.choose("Sim")
        self.assertTrue(wait_until(lambda: self.applied))
        self.assertTrue(wait_until(self.program_closed))

    def test_failure_retry_with_damaged_package_is_refused(self):
        self.prepare_pending(b"alterado")
        self.start(self.updates("0.1.0"))
        self.choose("Sim")
        flush()
        self.assertEqual(self.applied, [])
        self.assertIn(f"erro [{UPDATE_PROGRAM}]: {DOWNLOAD_MESSAGES[DownloadFailure.INTEGRITY]}", self.log)
        self.assertFalse(self.closed())

    def test_stale_backups_are_removed_on_start(self):
        backups(self.program)[0].write_bytes(b"velho")
        self.start(self.updates())
        self.assertFalse(backups(self.program)[0].exists())


class SourceTests(UpdatesCase):
    def test_running_from_source_never_touches_update_folder(self):
        self.kind = InstallKind.SOURCE
        self.folder.mkdir(parents=True)
        (self.folder / NAME).write_bytes(PAYLOAD)
        write_pending(self.folder, "0.2.0", release().package)
        self.start(self.updates())
        self.assertTrue((self.folder / MARKER_NAME).exists())
        self.assertTrue((self.folder / NAME).exists())


class SpeechGapTests(UpdatesCase):
    def test_slow_answer_is_not_delayed(self):
        self.manager.settings.disable_update_check = True
        works = []
        updates = self.updates(background=works.append)
        self.start(updates)
        updates.check_now()
        self.now += 2.0
        works[0]()
        flush()
        self.assertEqual(self.delays, [])
        self.assertIn(f"fala: {UP_TO_DATE_TEXT}", self.log)

    def test_fast_new_version_waits_before_offer(self):
        self.manager.settings.disable_update_check = True
        works = []
        updates = self.updates(background=works.append)
        self.start(updates)
        self.result = release()
        updates.check_now()
        self.now += 0.4
        works[0]()
        flush()
        self.assertEqual(self.delays, [1100])
        self.confirmation()

    def test_up_to_date_speech_does_not_interrupt(self):
        spoken = []
        self.manager.speaker.speak = lambda text, interrupt=True: spoken.append((text, interrupt))
        self.manager.settings.disable_update_check = True
        updates = self.updates()
        self.start(updates)
        updates.check_now()
        flush()
        self.assertIn((UP_TO_DATE_TEXT, False), spoken)
