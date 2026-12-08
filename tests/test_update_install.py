import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.models.settings_store import settings_path
from src.models.update_check import Release
from src.models.update_install import (
    MARKER_NAME,
    MAX_MARKER_BYTES,
    UNINSTALLER_NAME,
    InstallKind,
    PendingResult,
    UpdateInstallError,
    clear_folder,
    has_marker,
    install_kind,
    launch,
    pending_result,
    read_pending,
    update_folder,
    write_pending,
)

DIGEST = "b" * 64
NAME = "SoundMine-0.2.0-setup.exe"
RELEASE = Release((0, 2, 0), "v0.2.0", NAME, "https://github.com/x", 1234, DIGEST)


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)


class InstallKindTests(TempCase):
    def test_running_from_source(self):
        self.assertIs(install_kind(False, self.root), InstallKind.SOURCE)

    def test_installed_copy_has_the_uninstaller(self):
        (self.root / UNINSTALLER_NAME).write_bytes(b"x")
        self.assertIs(install_kind(True, self.root), InstallKind.INSTALLED)

    def test_copy_without_uninstaller_is_portable(self):
        self.assertIs(install_kind(True, self.root), InstallKind.PORTABLE)


class FolderTests(TempCase):
    def test_update_folder_is_inside_local_app_data(self):
        folder = update_folder({"LOCALAPPDATA": str(self.root)})
        self.assertEqual(folder, self.root / "Sound Mine" / "atualizacao")

    def test_without_local_app_data_there_is_no_update_folder(self):
        self.assertIsNone(update_folder({}))

    def test_update_folder_is_separate_from_user_data(self):
        folder = update_folder({"LOCALAPPDATA": str(self.root)})
        self.assertNotEqual(folder, settings_path().parent)
        self.assertNotIn(folder, settings_path().parents)

    def test_clear_folder_removes_only_the_update_folder(self):
        data = self.root / "Sound Mine"
        folder = data / "atualizacao"
        folder.mkdir(parents=True)
        (folder / NAME).write_bytes(b"x")
        (data / "logs").mkdir()
        (data / "logs" / "sound_mine.log").write_text("log")
        self.assertTrue(clear_folder(folder))
        self.assertFalse(folder.exists())
        self.assertTrue((data / "logs" / "sound_mine.log").exists())

    def test_clear_missing_folder(self):
        self.assertTrue(clear_folder(self.root / "nao_existe"))
        self.assertTrue(clear_folder(None))


class PendingTests(TempCase):
    def test_round_trip(self):
        write_pending(self.root, "0.2.0", RELEASE.installer)
        self.assertTrue(has_marker(self.root))
        pending = read_pending(self.root)
        self.assertEqual(pending.version, (0, 2, 0))
        self.assertEqual(pending.file, self.root / NAME)
        self.assertFalse(pending.portable)
        self.assertEqual(pending.size, 1234)
        self.assertEqual(pending.sha256, DIGEST)

    def write_marker(self, data) -> None:
        text = data if isinstance(data, str) else json.dumps(data)
        (self.root / MARKER_NAME).write_text(text, encoding="utf-8")

    def test_invalid_markers_are_ignored(self):
        valid = {"versao": "0.2.0", "arquivo": NAME, "tamanho": 1234, "sha256": DIGEST}
        cases = [
            "não é json",
            "[]",
            {**valid, "versao": "0.2"},
            {**valid, "arquivo": "..\\outro.exe"},
            {**valid, "arquivo": "C:\\Windows\\x.exe"},
            {**valid, "tamanho": 0},
            {**valid, "tamanho": "1234"},
            {**valid, "sha256": "x"},
            " " * (MAX_MARKER_BYTES + 1),
        ]
        for data in cases:
            with self.subTest(data=str(data)[:40]):
                self.write_marker(data)
                self.assertIsNone(read_pending(self.root))

    def test_no_marker(self):
        self.assertIsNone(read_pending(self.root))
        self.assertIsNone(read_pending(None))
        self.assertFalse(has_marker(None))

    def test_write_failure(self):
        with self.assertRaises(UpdateInstallError):
            write_pending(self.root / "nao_existe", "0.2.0", RELEASE.installer)

    def test_result_compares_installed_version(self):
        write_pending(self.root, "0.2.0", RELEASE.installer)
        pending = read_pending(self.root)
        self.assertIs(pending_result(pending, (0, 2, 0)), PendingResult.SUCCESS)
        self.assertIs(pending_result(pending, (0, 3, 0)), PendingResult.SUCCESS)
        self.assertIs(pending_result(pending, (0, 1, 0)), PendingResult.FAILED)


class LaunchTests(TempCase):
    def test_runs_installer_without_shell_and_with_update_arguments(self):
        calls = []
        installer = self.root / NAME
        launch(installer, popen=lambda args, **kwargs: calls.append((args, kwargs)), startfile=None)
        args, kwargs = calls[0]
        self.assertEqual(args[0], str(installer))
        for argument in ("/SILENT", "/SP-", "/SUPPRESSMSGBOXES", "/NORESTART", "/ATUALIZACAO=1"):
            self.assertIn(argument, args)
        self.assertIn(f"/LOG={self.root / 'instalacao.log'}", args)
        self.assertNotIn("shell", kwargs)

    def test_failure_to_start_is_reported(self):
        def popen(args, **kwargs):
            raise FileNotFoundError()
        with self.assertRaises(UpdateInstallError):
            launch(self.root / NAME, popen=popen, startfile=None)

    def test_elevation_required_uses_windows_launch(self):
        def popen(args, **kwargs):
            error = OSError("elevação")
            error.winerror = 740
            raise error
        calls = []
        launch(self.root / NAME, popen=popen, startfile=lambda *args: calls.append(args))
        path, operation, arguments = calls[0]
        self.assertEqual(path, str(self.root / NAME))
        self.assertEqual(operation, "open")
        self.assertIn("/SILENT", arguments)
        self.assertEqual(subprocess.list2cmdline(["/SILENT"]), "/SILENT")


if __name__ == "__main__":
    unittest.main()
