import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.controllers import shortcut_offer
from src.controllers.shortcut_offer import (
    SHORTCUT_CREATED,
    SHORTCUT_FAILED,
    SHORTCUT_QUESTION,
    ShortcutOffer,
)
from src.models.desktop_shortcut import SHORTCUT_NAME, create_shortcut, same_path, shortcut_target
from src.models.shortcut_record import ShortcutRecordError, read_folder, record_path, write_folder


class FakeAnnouncer:
    def __init__(self):
        self.done_messages = []
        self.errors = []

    def done(self, message):
        self.done_messages.append(message)

    def error(self, message, operation=None, error=None):
        self.errors.append((message, operation))


class FakeManager:
    def __init__(self):
        self.parent = None
        self.announcer = FakeAnnouncer()
        self.confirmation = None

    def replace(self, screen):
        self.confirmation = screen.confirmation


class FakeConfirmScreen:
    def __init__(self, parent, manager, confirmation):
        self.confirmation = confirmation


class ShortcutRecordTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.path = self.folder / "Sound Mine" / "shortcut.txt"

    def test_missing_record_is_none(self):
        self.assertIsNone(read_folder(self.path))

    def test_written_folder_is_read_back(self):
        write_folder(self.path, Path("C:/Programas/Sound Mine"))
        self.assertEqual(read_folder(self.path), Path("C:/Programas/Sound Mine"))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_relative_folder_is_invalid(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("pasta", encoding="utf-8")
        with self.assertRaises(ShortcutRecordError):
            read_folder(self.path)

    def test_large_record_is_invalid(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("C:/" + "a" * 70000, encoding="utf-8")
        with self.assertRaises(ShortcutRecordError):
            read_folder(self.path)

    def test_record_path_uses_appdata(self):
        self.assertEqual(record_path({"APPDATA": "C:/Dados"}), Path("C:/Dados/Sound Mine/shortcut.txt"))
        self.assertIsNone(record_path({}))


@unittest.skipUnless(sys.platform == "win32", "atalhos só existem no Windows")
class ShortcutOfferTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.desktop = self.folder / "desktop"
        self.desktop.mkdir()
        self.link = self.desktop / SHORTCUT_NAME
        self.record = self.folder / "dados" / "shortcut.txt"
        self.program = self.make_program("nova")
        self.manager = FakeManager()
        self.done = []
        patcher = mock.patch.object(shortcut_offer, "ConfirmScreen", FakeConfirmScreen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make_program(self, name):
        program = self.folder / name / "Sound Mine.exe"
        program.parent.mkdir()
        program.write_bytes(b"MZ")
        return program

    def offer(self, frozen=True):
        return ShortcutOffer(self.manager, frozen=frozen, program=self.program,
                             record=self.record, desktop=lambda: self.desktop)

    def run_offer(self, frozen=True):
        self.offer(frozen).run(lambda: self.done.append(True))

    def answer(self, index):
        self.manager.confirmation.action(index)()

    def test_source_mode_does_not_ask(self):
        self.run_offer(frozen=False)
        self.assertIsNone(self.manager.confirmation)
        self.assertEqual(self.done, [True])
        self.assertFalse(self.record.exists())

    def test_first_run_asks_with_yes_selected(self):
        self.run_offer()
        self.assertEqual(self.manager.confirmation.question, SHORTCUT_QUESTION)
        self.assertEqual(self.manager.confirmation.initial_index, 0)
        self.assertTrue(self.manager.confirmation.escape_cancels)
        self.assertEqual(self.done, [])

    def test_yes_creates_shortcut_and_records_folder(self):
        self.run_offer()
        self.answer(0)
        self.assertTrue(same_path(shortcut_target(self.link), self.program))
        self.assertEqual(self.manager.announcer.done_messages, [SHORTCUT_CREATED])
        self.assertTrue(same_path(read_folder(self.record), self.program.parent))
        self.assertEqual(self.done, [True])

    def test_no_records_folder_without_shortcut(self):
        self.run_offer()
        self.answer(1)
        self.assertFalse(self.link.exists())
        self.assertTrue(same_path(read_folder(self.record), self.program.parent))
        self.assertEqual(self.done, [True])

    def test_escape_works_as_no(self):
        self.run_offer()
        self.manager.confirmation.on_cancel()
        self.assertFalse(self.link.exists())
        self.assertTrue(self.record.exists())
        self.assertEqual(self.done, [True])

    def test_same_folder_does_not_ask_again(self):
        write_folder(self.record, self.program.parent)
        self.run_offer()
        self.assertIsNone(self.manager.confirmation)
        self.assertEqual(self.done, [True])

    def test_moved_program_removes_old_shortcut_and_asks(self):
        old = self.make_program("antiga")
        create_shortcut(self.link, old)
        write_folder(self.record, old.parent)
        self.run_offer()
        self.assertFalse(self.link.exists())
        self.assertIsNotNone(self.manager.confirmation)
        self.answer(0)
        self.assertTrue(same_path(shortcut_target(self.link), self.program))

    def test_moved_program_keeps_shortcut_pointing_elsewhere(self):
        old = self.make_program("antiga")
        other = self.make_program("outra")
        create_shortcut(self.link, other)
        write_folder(self.record, old.parent)
        self.run_offer()
        self.assertTrue(same_path(shortcut_target(self.link), other))

    def test_yes_replaces_existing_shortcut(self):
        other = self.make_program("outra")
        create_shortcut(self.link, other)
        self.run_offer()
        self.answer(0)
        self.assertTrue(same_path(shortcut_target(self.link), self.program))

    def test_failure_is_announced_and_program_continues(self):
        self.run_offer()
        with mock.patch.object(shortcut_offer, "create_shortcut",
                               side_effect=shortcut_offer.ShortcutFailure("falhou")), \
                self.assertLogs(shortcut_offer.logger, "WARNING"):
            self.answer(0)
        self.assertEqual(self.manager.announcer.errors, [(SHORTCUT_FAILED, "criar o atalho")])
        self.assertEqual(self.done, [True])

    def test_missing_desktop_does_not_ask(self):
        def no_desktop():
            raise shortcut_offer.ShortcutFailure("sem área de trabalho")

        with self.assertLogs(shortcut_offer.logger, "WARNING"):
            ShortcutOffer(self.manager, frozen=True, program=self.program, record=self.record,
                          desktop=no_desktop).run(lambda: self.done.append(True))
        self.assertIsNone(self.manager.confirmation)
        self.assertEqual(self.done, [True])

    def test_invalid_record_asks_again(self):
        self.record.parent.mkdir(parents=True)
        self.record.write_text("lixo", encoding="utf-8")
        with self.assertLogs(shortcut_offer.logger, "WARNING"):
            self.run_offer()
        self.assertIsNotNone(self.manager.confirmation)


if __name__ == "__main__":
    unittest.main()
