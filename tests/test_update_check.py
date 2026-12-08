import io
import json
import socket
import unittest
import urllib.error

import sound_mine
from src.models.update_check import (
    MAX_INSTALLER_BYTES,
    MAX_NOTES_CHARS,
    MAX_RESPONSE_BYTES,
    RELEASES_URL,
    CheckFailure,
    Release,
    UpdateCheckError,
    available_update,
    fetch_latest,
    is_newer,
    parse_version,
    release_from,
)

DIGEST = "a" * 64


def release_data(tag="v0.2.0", name="SoundMine-0.2.0-setup.exe", **asset_changes) -> dict:
    asset = {
        "name": name,
        "browser_download_url": f"https://github.com/jairoconceicao32/sound-mine/releases/download/{tag}/{name}",
        "size": 40_000_000,
        "digest": f"sha256:{DIGEST}",
    }
    asset.update(asset_changes)
    return {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "html_url": f"https://github.com/jairoconceicao32/sound-mine/releases/tag/{tag}",
        "assets": [{"name": "Source.zip", "size": 1}, asset],
    }


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def opener_returning(body: bytes):
    calls = []

    def opener(request):
        calls.append(request)
        return Response(body)

    opener.calls = calls
    return opener


def opener_raising(error: BaseException):
    def opener(request):
        raise error
    return opener


class VersionTests(unittest.TestCase):
    def test_program_version_is_numeric_and_shown_in_text(self):
        self.assertIsNotNone(parse_version(sound_mine.SOUND_MINE_VERSION))
        self.assertIn(sound_mine.SOUND_MINE_VERSION, sound_mine.SOUND_MINE_VER)

    def test_parses_three_numbers(self):
        self.assertEqual(parse_version("0.1.0"), (0, 1, 0))
        self.assertEqual(parse_version(" 12.3.45 "), (12, 3, 45))

    def test_rejects_other_formats(self):
        for text in ("0.1", "0.1.0.1", "v0.1.0", "0.1.0 DEV", "a.b.c", "", None, 1):
            with self.subTest(text=text):
                self.assertIsNone(parse_version(text))

    def test_compares_by_number_not_by_text(self):
        self.assertTrue(is_newer((0, 1, 10), (0, 1, 9)))
        self.assertTrue(is_newer((1, 0, 0), (0, 99, 99)))
        self.assertFalse(is_newer((0, 1, 0), (0, 1, 0)))
        self.assertFalse(is_newer((0, 1, 0), (0, 2, 0)))


class ReleaseTests(unittest.TestCase):
    def test_reads_published_release(self):
        release = release_from(release_data())
        self.assertEqual(release.version, (0, 2, 0))
        self.assertEqual(release.version_text, "0.2.0")
        self.assertEqual(release.asset_name, "SoundMine-0.2.0-setup.exe")
        self.assertEqual(release.size, 40_000_000)
        self.assertEqual(release.sha256, DIGEST)

    def assert_invalid(self, data) -> None:
        with self.assertRaises(UpdateCheckError) as caught:
            release_from(data)
        self.assertIs(caught.exception.failure, CheckFailure.INVALID)

    def test_rejects_tag_outside_pattern(self):
        for tag in ("0.2.0", "v0.2", "v0.2.0-beta", "release"):
            with self.subTest(tag=tag):
                self.assert_invalid(release_data(tag=tag))

    def test_rejects_draft_and_prerelease(self):
        for key in ("draft", "prerelease"):
            with self.subTest(key=key):
                data = release_data()
                data[key] = True
                self.assert_invalid(data)

    def test_rejects_missing_or_duplicated_installer(self):
        data = release_data()
        data["assets"] = data["assets"][:1]
        self.assert_invalid(data)
        data = release_data()
        data["assets"].append(dict(data["assets"][1]))
        self.assert_invalid(data)

    def test_rejects_installer_of_another_version(self):
        self.assert_invalid(release_data(name="SoundMine-0.1.9-setup.exe"))

    def test_rejects_download_outside_repository(self):
        for url in ("http://github.com/jairoconceicao32/sound-mine/releases/download/v0.2.0/x.exe",
                    "https://example.com/releases/download/v0.2.0/SoundMine-0.2.0-setup.exe",
                    "https://github.com/outro/sound-mine/releases/download/v0.2.0/x.exe"):
            with self.subTest(url=url):
                self.assert_invalid(release_data(browser_download_url=url))

    def test_rejects_invalid_size(self):
        for size in (0, -1, MAX_INSTALLER_BYTES + 1, "10", 1.5, True):
            with self.subTest(size=size):
                self.assert_invalid(release_data(size=size))

    def test_rejects_missing_or_wrong_digest(self):
        for digest in (None, "", DIGEST, "sha1:" + "a" * 40, "sha256:" + "A" * 64, "sha256:abc"):
            with self.subTest(digest=digest):
                self.assert_invalid(release_data(digest=digest))

    def test_rejects_data_that_is_not_an_object(self):
        for data in ([], "texto", None, {"tag_name": "v0.2.0"}):
            with self.subTest(data=data):
                self.assert_invalid(data)

    def test_portable_package_is_optional(self):
        self.assertIsNone(release_from(release_data()).portable)

    def test_reads_portable_package(self):
        data = release_data()
        data["assets"].append({
            "name": "SoundMine-0.2.0-portable.zip",
            "browser_download_url": "https://github.com/jairoconceicao32/sound-mine/releases/download/"
                                    "v0.2.0/SoundMine-0.2.0-portable.zip",
            "size": 60_000_000,
            "digest": "sha256:" + "c" * 64,
        })
        portable = release_from(data).portable
        self.assertEqual(portable.name, "SoundMine-0.2.0-portable.zip")
        self.assertEqual(portable.size, 60_000_000)
        self.assertEqual(portable.sha256, "c" * 64)
        self.assertEqual(release_from(data).installer.name, "SoundMine-0.2.0-setup.exe")

    def test_invalid_portable_package_is_rejected(self):
        for change in ({"digest": None}, {"name": "SoundMine-0.1.9-portable.zip"},
                       {"browser_download_url": "https://example.com/x.zip"}):
            with self.subTest(change=change):
                data = release_data()
                data["assets"].append({
                    "name": "SoundMine-0.2.0-portable.zip",
                    "browser_download_url": "https://github.com/jairoconceicao32/sound-mine/releases/download/"
                                            "v0.2.0/SoundMine-0.2.0-portable.zip",
                    "size": 10, "digest": "sha256:" + "c" * 64, **change,
                })
                self.assert_invalid(data)

    def test_reads_release_notes(self):
        data = release_data()
        data["body"] = "  - Correção\r\n- Novo efeito  "
        self.assertEqual(release_from(data).notes, "- Correção\n- Novo efeito")

    def test_missing_or_invalid_notes_are_empty(self):
        for body in (None, 10, ""):
            with self.subTest(body=body):
                data = release_data()
                data["body"] = body
                self.assertEqual(release_from(data).notes, "")

    def test_long_notes_are_limited(self):
        data = release_data()
        data["body"] = "a" * (MAX_NOTES_CHARS + 50)
        self.assertEqual(len(release_from(data).notes), MAX_NOTES_CHARS)


class FetchTests(unittest.TestCase):
    def test_requests_fixed_https_address(self):
        opener = opener_returning(json.dumps(release_data()).encode())
        release = fetch_latest(opener)
        self.assertEqual(release.version, (0, 2, 0))
        request = opener.calls[0]
        self.assertEqual(request.full_url, RELEASES_URL)
        self.assertTrue(request.full_url.startswith("https://"))
        self.assertEqual(request.get_header("User-agent"), "Sound-Mine-updater")

    def test_no_published_release_means_no_update(self):
        error = urllib.error.HTTPError(RELEASES_URL, 404, "Not Found", {}, None)
        self.assertIsNone(fetch_latest(opener_raising(error)))

    def test_service_error_is_reported(self):
        for code in (403, 500, 503):
            with self.subTest(code=code):
                error = urllib.error.HTTPError(RELEASES_URL, code, "erro", {}, None)
                with self.assertRaises(UpdateCheckError) as caught:
                    fetch_latest(opener_raising(error))
                self.assertIs(caught.exception.failure, CheckFailure.SERVICE)

    def test_connection_failure_is_reported(self):
        for error in (urllib.error.URLError("sem rede"), socket.timeout("tempo"),
                      ConnectionResetError(), OSError("ssl")):
            with self.subTest(error=type(error).__name__):
                with self.assertRaises(UpdateCheckError) as caught:
                    fetch_latest(opener_raising(error))
                self.assertIs(caught.exception.failure, CheckFailure.CONNECTION)

    def test_invalid_responses_are_rejected(self):
        for body in (b"<html>", b"\xff\xfe", b"[]", b" " * (MAX_RESPONSE_BYTES + 1)):
            with self.subTest(body=body[:10]):
                with self.assertRaises(UpdateCheckError) as caught:
                    fetch_latest(opener_returning(body))
                self.assertIs(caught.exception.failure, CheckFailure.INVALID)


class AvailableUpdateTests(unittest.TestCase):
    def release(self, version) -> Release:
        return Release(version, "v", "n", "u", 1, DIGEST)

    def test_offers_newer_version(self):
        release = self.release((0, 2, 0))
        self.assertIs(available_update("0.1.0", lambda: release), release)

    def test_does_not_offer_same_or_older_version(self):
        for version in ((0, 1, 0), (0, 0, 9)):
            with self.subTest(version=version):
                self.assertIsNone(available_update("0.1.0", lambda: self.release(version)))

    def test_no_release_means_no_update(self):
        self.assertIsNone(available_update("0.1.0", lambda: None))

    def test_failure_propagates_to_caller(self):
        def fail():
            raise UpdateCheckError(CheckFailure.CONNECTION, "sem rede")
        with self.assertRaises(UpdateCheckError):
            available_update("0.1.0", fail)

    def test_invalid_installed_version_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            available_update("0.1.0 DEV", lambda: None)


if __name__ == "__main__":
    unittest.main()
