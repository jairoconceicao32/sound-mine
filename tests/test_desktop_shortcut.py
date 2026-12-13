import ctypes
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from src.models.desktop_shortcut import (
    ShortcutFailure,
    create_shortcut,
    desktop_folder,
    remove_if_points_to,
    same_path,
    shortcut_target,
)


@unittest.skipUnless(sys.platform == "win32", "atalhos só existem no Windows")
class DesktopShortcutTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.program = self.folder / "programa" / "Sound Mine.exe"
        self.program.parent.mkdir()
        self.program.write_bytes(b"MZ")
        self.link = self.folder / "Sound Mine.lnk"

    def test_desktop_folder_exists(self):
        self.assertTrue(desktop_folder().is_dir())

    def test_creates_shortcut_pointing_to_program(self):
        create_shortcut(self.link, self.program)
        self.assertTrue(self.link.is_file())
        self.assertTrue(same_path(shortcut_target(self.link), self.program))

    def test_missing_program_is_refused(self):
        with self.assertRaises(ShortcutFailure):
            create_shortcut(self.link, self.folder / "nao_existe.exe")
        self.assertFalse(self.link.exists())

    def test_name_without_lnk_is_refused(self):
        with self.assertRaises(ShortcutFailure):
            create_shortcut(self.folder / "Sound Mine.exe", self.program)

    def test_target_of_missing_shortcut_is_none(self):
        self.assertIsNone(shortcut_target(self.link))

    def test_invalid_shortcut_file_raises(self):
        self.link.write_bytes(b"isto nao e um atalho")
        with self.assertRaises(ShortcutFailure):
            shortcut_target(self.link)

    def test_removes_shortcut_of_old_program(self):
        create_shortcut(self.link, self.program)
        self.assertTrue(remove_if_points_to(self.link, self.program))
        self.assertFalse(self.link.exists())

    def test_keeps_shortcut_pointing_elsewhere(self):
        other = self.folder / "outro.exe"
        other.write_bytes(b"MZ")
        create_shortcut(self.link, other)
        self.assertFalse(remove_if_points_to(self.link, self.program))
        self.assertTrue(self.link.exists())

    def test_remove_missing_shortcut_does_nothing(self):
        self.assertFalse(remove_if_points_to(self.link, self.program))

    def test_same_path_accepts_short_names(self):
        buffer = ctypes.create_unicode_buffer(32768)
        if not ctypes.windll.kernel32.GetShortPathNameW(str(self.program), buffer, len(buffer)):
            self.skipTest("o Windows não informou o nome curto")
        self.assertTrue(same_path(Path(buffer.value), self.program))

    def test_same_path_ignores_case(self):
        self.assertTrue(same_path(Path("C:/Pasta/Sound Mine.exe"), Path("c:/pasta/sound mine.EXE")))


if __name__ == "__main__":
    unittest.main()
