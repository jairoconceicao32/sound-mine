import hashlib
import io
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from src.models import update_download
from src.models.audio_save import SaveCanceled
from src.models.update_check import Release
from src.models.update_download import (
    PART_SUFFIX,
    DownloadFailure,
    HttpsOnlyRedirect,
    UpdateDownloadError,
    download,
    file_digest,
    is_intact,
    prepare_folder,
)

PAYLOAD = bytes(range(256)) * 1024
NAME = "SoundMine-0.2.0-setup.exe"


def release_for(payload: bytes = PAYLOAD, size: int | None = None, sha256: str | None = None) -> Release:
    return Release((0, 2, 0), "v0.2.0", NAME,
                   f"https://github.com/jairoconceicao32/sound-mine/releases/download/v0.2.0/{NAME}",
                   len(payload) if size is None else size,
                   hashlib.sha256(payload).hexdigest() if sha256 is None else sha256)


class Response(io.BytesIO):
    def __init__(self, data: bytes, fail_after: int | None = None, error: BaseException | None = None) -> None:
        super().__init__(data)
        self._fail_after = fail_after
        self._error = error or ConnectionResetError()

    def read(self, size: int = -1) -> bytes:
        if self._fail_after is not None and self.tell() >= self._fail_after:
            raise self._error
        return super().read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def opener_for(response):
    def opener(request):
        opener.request = request
        return response
    return opener


def failing_opener(error: BaseException):
    def opener(request):
        raise error
    return opener


class DownloadTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "Sound Mine" / "atualizacao"
        self.progress: list[float] = []

    def run_download(self, opener, release: Release | None = None) -> Path:
        return download((release or release_for()).installer, self.folder, self.progress.append, opener)

    def files(self) -> list[str]:
        return sorted(path.name for path in self.folder.iterdir()) if self.folder.exists() else []

    def assert_failure(self, failure: DownloadFailure, opener, release: Release | None = None) -> None:
        with self.assertRaises(UpdateDownloadError) as caught:
            self.run_download(opener, release)
        self.assertIs(caught.exception.failure, failure)
        self.assertEqual(self.files(), [])

    def test_downloads_and_checks_the_installer(self):
        path = self.run_download(opener_for(Response(PAYLOAD)))
        self.assertEqual(path, self.folder / NAME)
        self.assertEqual(path.read_bytes(), PAYLOAD)
        self.assertEqual(self.files(), [NAME])
        self.assertEqual(self.progress[-1], 1.0)
        self.assertEqual(self.progress, sorted(self.progress))
        self.assertGreater(len(self.progress), 1)

    def test_request_goes_to_published_address(self):
        opener = opener_for(Response(PAYLOAD))
        self.run_download(opener)
        self.assertEqual(opener.request.full_url, release_for().download_url)

    def test_wrong_digest_discards_the_file(self):
        self.assert_failure(DownloadFailure.INTEGRITY, opener_for(Response(PAYLOAD)),
                            release_for(sha256="0" * 64))

    def test_file_larger_than_published_is_discarded(self):
        self.assert_failure(DownloadFailure.INTEGRITY, opener_for(Response(PAYLOAD + b"x")))

    def test_interrupted_download_is_discarded(self):
        self.assert_failure(DownloadFailure.CONNECTION, opener_for(Response(PAYLOAD, fail_after=100_000)))

    def test_timeout_during_download_is_a_connection_failure(self):
        response = Response(PAYLOAD, fail_after=0, error=TimeoutError())
        self.assert_failure(DownloadFailure.CONNECTION, opener_for(response))

    def test_incomplete_download_is_discarded(self):
        self.assert_failure(DownloadFailure.CONNECTION, opener_for(Response(PAYLOAD[:1000])))

    def test_connection_failure_before_download(self):
        for error in (urllib.error.URLError("sem rede"), TimeoutError(), OSError("ssl")):
            with self.subTest(error=type(error).__name__):
                self.assert_failure(DownloadFailure.CONNECTION, failing_opener(error))

    def test_service_failure(self):
        error = urllib.error.HTTPError("https://github.com", 503, "erro", {}, None)
        self.assert_failure(DownloadFailure.SERVICE, failing_opener(error))

    def test_cancel_removes_partial_file(self):
        def report(fraction: float) -> None:
            if fraction > 0.3:
                raise SaveCanceled()
        with self.assertRaises(SaveCanceled):
            download(release_for().installer, self.folder, report, opener_for(Response(PAYLOAD)))
        self.assertEqual(self.files(), [])

    def test_not_enough_disk_space(self):
        usage = mock.Mock(free=10)
        with mock.patch.object(update_download.shutil, "disk_usage", return_value=usage):
            self.assert_failure(DownloadFailure.DISK, opener_for(Response(PAYLOAD)))

    def test_write_failure_is_a_disk_failure(self):
        with mock.patch("builtins.open", side_effect=PermissionError()):
            self.assert_failure(DownloadFailure.DISK, opener_for(Response(PAYLOAD)))

    def test_old_files_are_removed_before_download(self):
        self.folder.mkdir(parents=True)
        (self.folder / "antigo.exe.part").write_bytes(b"x")
        self.run_download(opener_for(Response(PAYLOAD)))
        self.assertEqual(self.files(), [NAME])

    def test_partial_file_uses_temporary_name(self):
        seen: list[list[str]] = []
        download(release_for().installer, self.folder, lambda fraction: seen.append(self.files()),
                 opener_for(Response(PAYLOAD)))
        self.assertEqual(seen[0], [NAME + PART_SUFFIX])

    def test_user_data_next_to_update_folder_is_kept(self):
        data_folder = self.folder.parent
        data_folder.mkdir(parents=True)
        (data_folder / "settings.dat").write_bytes(b"config")
        (data_folder / "logs").mkdir()
        (data_folder / "logs" / "sound_mine.log").write_text("log")
        self.assert_failure(DownloadFailure.INTEGRITY, opener_for(Response(PAYLOAD)), release_for(sha256="0" * 64))
        self.run_download(opener_for(Response(PAYLOAD)))
        self.assertEqual((data_folder / "settings.dat").read_bytes(), b"config")
        self.assertEqual((data_folder / "logs" / "sound_mine.log").read_text(), "log")


class IntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / NAME
        self.path.write_bytes(PAYLOAD)

    def test_digest_matches_hashlib(self):
        self.assertEqual(file_digest(self.path), hashlib.sha256(PAYLOAD).hexdigest())

    def test_intact_file(self):
        self.assertTrue(is_intact(self.path, len(PAYLOAD), hashlib.sha256(PAYLOAD).hexdigest()))

    def test_changed_or_missing_file_is_not_intact(self):
        digest = hashlib.sha256(PAYLOAD).hexdigest()
        self.assertFalse(is_intact(self.path, len(PAYLOAD) + 1, digest))
        self.assertFalse(is_intact(self.path, len(PAYLOAD), "0" * 64))
        self.assertFalse(is_intact(self.path.with_name("outro.exe"), len(PAYLOAD), digest))

    def test_prepare_folder_failure_is_a_disk_failure(self):
        with mock.patch.object(update_download.shutil, "rmtree", side_effect=PermissionError()):
            with self.assertRaises(UpdateDownloadError) as caught:
                prepare_folder(self.path.parent)
        self.assertIs(caught.exception.failure, DownloadFailure.DISK)


class RedirectTests(unittest.TestCase):
    def test_refuses_redirect_without_https(self):
        handler = HttpsOnlyRedirect()
        request = urllib.request.Request("https://github.com/x")
        with self.assertRaises(UpdateDownloadError):
            handler.redirect_request(request, None, 302, "Found", {}, "http://example.com/x")

    def test_follows_https_redirect(self):
        handler = HttpsOnlyRedirect()
        request = urllib.request.Request("https://github.com/x")
        new = handler.redirect_request(request, None, 302, "Found", {}, "https://objects.example.com/x")
        self.assertEqual(new.full_url, "https://objects.example.com/x")


if __name__ == "__main__":
    unittest.main()
