import logging
import shutil
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from src.models import update_portable
from src.models.audio_save import SaveCanceled
from src.models.update_portable import (
    APPLY_FLAG,
    INTERNAL,
    PROGRAM_EXE,
    STAGING_NAME,
    PortableFailure,
    PortableUpdateError,
    apply,
    apply_arguments,
    apply_main,
    backups,
    extract,
    is_apply_request,
    is_program_folder,
    is_writable,
    recover,
    remove_backups,
    start_apply,
)

NEW_FILES = {
    "Sound Mine/Sound Mine.exe": b"novo exe",
    "Sound Mine/_internal/base_library.zip": b"nova biblioteca",
    "Sound Mine/_internal/lang/en.lang": b"novo idioma",
}


def write_zip(path: Path, files: dict[str, bytes], directories: tuple[str, ...] = ("Sound Mine/",)) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in directories:
            archive.writestr(name, b"")
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def make_program(folder: Path, label: str) -> Path:
    (folder / INTERNAL / "lang").mkdir(parents=True)
    (folder / PROGRAM_EXE).write_bytes(f"{label} exe".encode())
    (folder / INTERNAL / "base_library.zip").write_bytes(f"{label} biblioteca".encode())
    (folder / INTERNAL / "lang" / "en.lang").write_bytes(f"{label} idioma".encode())
    return folder


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.staging = self.root / "atualizacao" / STAGING_NAME
        self.progress: list[float] = []


class ExtractTests(TempCase):
    def extract(self, files: dict[str, bytes], **kwargs) -> None:
        package = write_zip(self.root / "pacote.zip", files, **kwargs)
        extract(package, self.staging, self.progress.append)

    def assert_invalid(self, files: dict[str, bytes], **kwargs) -> None:
        with self.assertRaises(PortableUpdateError) as caught:
            self.extract(files, **kwargs)
        self.assertIs(caught.exception.failure, PortableFailure.INVALID)
        self.assertFalse((self.staging / PROGRAM_EXE).exists())

    def test_extracts_program_without_top_folder(self):
        self.extract(NEW_FILES)
        self.assertTrue(is_program_folder(self.staging))
        self.assertEqual((self.staging / PROGRAM_EXE).read_bytes(), b"novo exe")
        self.assertEqual((self.staging / INTERNAL / "lang" / "en.lang").read_bytes(), b"novo idioma")
        self.assertEqual(self.progress[-1], 1.0)

    def test_accepts_windows_separators(self):
        self.extract({name.replace("/", "\\"): data for name, data in NEW_FILES.items()}, directories=())
        self.assertTrue(is_program_folder(self.staging))

    def test_replaces_old_staging(self):
        self.staging.mkdir(parents=True)
        (self.staging / "sobra.txt").write_text("x")
        self.extract(NEW_FILES)
        self.assertFalse((self.staging / "sobra.txt").exists())

    def test_rejects_paths_leaving_the_folder(self):
        for name in ("Sound Mine/../fora.txt", "../fora.txt", "/Sound Mine/x.txt", "C:/Windows/x.dll",
                     "Sound Mine/_internal/../../x.txt", "Outra pasta/x.txt"):
            with self.subTest(name=name):
                self.assert_invalid({**NEW_FILES, name: b"x"})
        self.assertFalse((self.root / "fora.txt").exists())

    def test_rejects_package_without_program(self):
        self.assert_invalid({"Sound Mine/_internal/x.dll": b"x"})
        self.assert_invalid({"Sound Mine/Sound Mine.exe": b"x"})

    def test_rejects_links(self):
        package = self.root / "pacote.zip"
        write_zip(package, NEW_FILES)
        with zipfile.ZipFile(package, "a") as archive:
            info = zipfile.ZipInfo("Sound Mine/_internal/atalho")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "C:/Windows")
        with self.assertRaises(PortableUpdateError):
            extract(package, self.staging, self.progress.append)

    def test_rejects_too_many_files_or_too_big(self):
        with mock.patch.object(update_portable, "MAX_FILES", 3):
            self.assert_invalid(NEW_FILES)
        with mock.patch.object(update_portable, "MAX_UNPACKED_BYTES", 10):
            self.assert_invalid(NEW_FILES)

    def test_rejects_damaged_package(self):
        package = self.root / "pacote.zip"
        package.write_bytes(b"isto nao e um zip")
        with self.assertRaises(PortableUpdateError) as caught:
            extract(package, self.staging, self.progress.append)
        self.assertIs(caught.exception.failure, PortableFailure.INVALID)

    def test_not_enough_space(self):
        with mock.patch.object(update_portable.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            with self.assertRaises(PortableUpdateError) as caught:
                self.extract(NEW_FILES)
        self.assertIs(caught.exception.failure, PortableFailure.DISK)

    def test_cancel_removes_staging(self):
        def report(fraction: float) -> None:
            raise SaveCanceled()
        package = write_zip(self.root / "pacote.zip", NEW_FILES)
        with self.assertRaises(SaveCanceled):
            extract(package, self.staging, report)
        self.assertFalse(self.staging.exists())


class ApplyTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.program = make_program(self.root / "Sound Mine portatil", "antigo")
        (self.program / "minhas notas.txt").write_text("do usuário")
        self.new = make_program(self.staging, "novo")

    def test_replaces_program_and_keeps_backup_and_user_files(self):
        apply(self.staging, self.program, attempts=1, pause=0)
        self.assertEqual((self.program / PROGRAM_EXE).read_bytes(), b"novo exe")
        self.assertEqual((self.program / INTERNAL / "lang" / "en.lang").read_bytes(), b"novo idioma")
        self.assertEqual((self.program / "minhas notas.txt").read_text(), "do usuário")
        exe_backup, internal_backup = backups(self.program)
        self.assertEqual(exe_backup.read_bytes(), b"antigo exe")
        self.assertTrue(internal_backup.is_dir())

    def test_failure_during_copy_restores_old_version(self):
        with mock.patch.object(update_portable.shutil, "copytree", side_effect=OSError("disco cheio")):
            with self.assertRaises(PortableUpdateError) as caught:
                apply(self.staging, self.program, attempts=1, pause=0)
        self.assertIs(caught.exception.failure, PortableFailure.APPLY)
        self.assert_old_version()

    def test_failure_after_partial_copy_restores_old_version(self):
        real_copytree = shutil.copytree

        def partial(source, target, *args, **kwargs):
            Path(target).mkdir()
            (Path(target) / "metade.dll").write_bytes(b"x")
            raise OSError("interrompido")

        with mock.patch.object(update_portable.shutil, "copytree", side_effect=partial):
            with self.assertRaises(PortableUpdateError):
                apply(self.staging, self.program, attempts=1, pause=0)
        self.assertIsNotNone(real_copytree)
        self.assert_old_version()
        self.assertFalse((self.program / INTERNAL / "metade.dll").exists())

    def test_failure_copying_exe_restores_old_version(self):
        with mock.patch.object(update_portable.shutil, "copy2", side_effect=PermissionError()):
            with self.assertRaises(PortableUpdateError):
                apply(self.staging, self.program, attempts=1, pause=0)
        self.assert_old_version()

    def test_locked_file_is_retried_then_restored(self):
        calls = []
        real_rename = Path.rename

        def rename(path, target):
            calls.append(path.name)
            if path.name == INTERNAL:
                raise PermissionError("em uso")
            return real_rename(path, target)

        with mock.patch.object(Path, "rename", rename):
            with self.assertRaises(PortableUpdateError):
                apply(self.staging, self.program, attempts=3, pause=0)
        self.assertEqual(calls.count(INTERNAL), 3)
        self.assert_old_version()

    def test_incomplete_new_version_is_refused_before_touching_program(self):
        (self.staging / PROGRAM_EXE).unlink()
        with self.assertRaises(PortableUpdateError):
            apply(self.staging, self.program, attempts=1, pause=0)
        self.assert_old_version()
        self.assertFalse(backups(self.program)[0].exists())

    def test_unknown_folder_is_refused(self):
        other = self.root / "outra"
        other.mkdir()
        with self.assertRaises(PortableUpdateError):
            apply(self.staging, other, attempts=1, pause=0)

    def test_interrupted_previous_apply_is_recovered(self):
        exe_backup, internal_backup = backups(self.program)
        (self.program / PROGRAM_EXE).rename(exe_backup)
        (self.program / INTERNAL).rename(internal_backup)
        recover(self.program)
        self.assert_old_version()

    def test_remove_backups(self):
        apply(self.staging, self.program, attempts=1, pause=0)
        self.assertTrue(remove_backups(self.program))
        self.assertFalse(any(path.exists() for path in backups(self.program)))
        self.assertTrue(is_program_folder(self.program))

    def assert_old_version(self) -> None:
        self.assertEqual((self.program / PROGRAM_EXE).read_bytes(), b"antigo exe")
        self.assertEqual((self.program / INTERNAL / "lang" / "en.lang").read_bytes(), b"antigo idioma")
        self.assertEqual((self.program / "minhas notas.txt").read_text(), "do usuário")


class ApplyMainTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.program = make_program(self.root / "Sound Mine portatil", "antigo")
        make_program(self.staging, "novo")
        self.opened: list[list[str]] = []

    def run_main(self, argv: list[str], exited: bool = True) -> int:
        return apply_main(argv, wait=lambda pid: exited,
                          popen=lambda args, **kwargs: self.opened.append(args))

    def argv(self) -> list[str]:
        return ["exe", APPLY_FLAG, "1234", str(self.staging), str(self.program)]

    def test_applies_and_opens_new_version(self):
        self.assertEqual(self.run_main(self.argv()), 0)
        self.assertEqual((self.program / PROGRAM_EXE).read_bytes(), b"novo exe")
        self.assertEqual(self.opened, [[str(self.program / PROGRAM_EXE)]])
        self.assertTrue((self.staging.parent / "aplicacao.log").exists())

    def test_old_program_still_open_keeps_old_version_and_opens_it(self):
        self.assertEqual(self.run_main(self.argv(), exited=False), 1)
        self.assertEqual((self.program / PROGRAM_EXE).read_bytes(), b"antigo exe")
        self.assertEqual(self.opened, [[str(self.program / PROGRAM_EXE)]])

    def test_invalid_arguments_do_nothing(self):
        for argv in (["exe", APPLY_FLAG], ["exe", APPLY_FLAG, "abc", str(self.staging), str(self.program)],
                     ["exe", APPLY_FLAG, "1", str(self.root), str(self.program)]):
            with self.subTest(argv=argv[2:]):
                self.assertEqual(self.run_main(argv), 2)
        self.assertEqual(self.opened, [])
        self.assertEqual((self.program / PROGRAM_EXE).read_bytes(), b"antigo exe")

    def test_apply_request_detection(self):
        self.assertTrue(is_apply_request(self.argv()))
        self.assertFalse(is_apply_request(["exe"]))
        self.assertFalse(is_apply_request(["exe", "arquivo.mp3"]))


class StartApplyTests(TempCase):
    def test_starts_new_exe_without_shell(self):
        make_program(self.staging, "novo")
        program = self.root / "programa"
        calls = []
        start_apply(self.staging, program, popen=lambda args, **kwargs: calls.append((args, kwargs)))
        args, kwargs = calls[0]
        self.assertEqual(args[0], str(self.staging / PROGRAM_EXE))
        self.assertEqual(args[1], APPLY_FLAG)
        self.assertEqual(args[3:], [str(self.staging), str(program)])
        self.assertNotIn("shell", kwargs)
        self.assertEqual(apply_arguments(self.staging, program, 7)[2], "7")

    def test_incomplete_staging_is_refused(self):
        with self.assertRaises(PortableUpdateError):
            start_apply(self.staging, self.root, popen=lambda *args, **kwargs: None)

    def test_start_failure(self):
        make_program(self.staging, "novo")

        def popen(args, **kwargs):
            raise FileNotFoundError()

        with self.assertRaises(PortableUpdateError):
            start_apply(self.staging, self.root, popen=popen)

    def test_writable_folder(self):
        self.assertTrue(is_writable(self.root))
        self.assertFalse(is_writable(self.root / "nao_existe"))


if __name__ == "__main__":
    unittest.main()
