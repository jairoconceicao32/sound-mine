import io
import json
import socket
import unittest
import urllib.error

import sound_mine
from src.models.update_check import (
    DOWNLOAD_PREFIX,
    MANIFEST_URL,
    MAX_NOTES_CHARS,
    MAX_PACKAGE_BYTES,
    MAX_RESPONSE_BYTES,
    Asset,
    CheckFailure,
    Release,
    UpdateCheckError,
    available_update,
    fetch,
    fetch_latest,
    is_newer,
    notes_for,
    parse_version,
    release_from,
)

DIGEST = "a" * 64


def manifest(version="0.2.0", **package_changes) -> dict:
    package = {"nome": "SoundMine.zip", "tamanho": 40_000_000, "sha256": DIGEST}
    package.update(package_changes)
    return {
        "versao": version,
        "tag": f"v{version}",
        "pacote": package,
        "novidades": {"pt": "- Correção", "en": "- Fix"},
    }


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def published(tag="v0.2.0") -> list[str]:
    return [f"{DOWNLOAD_PREFIX}{tag}/versao.json",
            "https://release-assets.githubusercontent.com/github-production-release-asset/1"]


def opener_returning(body: bytes, redirects=None):
    calls = []

    def opener(request, visited):
        calls.append(request)
        visited.extend(published() if redirects is None else redirects)
        return Response(body)

    opener.calls = calls
    return opener


def opener_raising(error: BaseException):
    def opener(request, visited):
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
        release = release_from(manifest())
        self.assertEqual(release.version, (0, 2, 0))
        self.assertEqual(release.version_text, "0.2.0")
        self.assertEqual(release.tag, "v0.2.0")
        self.assertEqual(release.package, Asset(
            "SoundMine.zip", f"{DOWNLOAD_PREFIX}v0.2.0/SoundMine.zip", 40_000_000, DIGEST))
        self.assertEqual(release.notes, {"pt": "- Correção", "en": "- Fix"})

    def assert_invalid(self, data) -> None:
        with self.assertRaises(UpdateCheckError) as caught:
            release_from(data)
        self.assertIs(caught.exception.failure, CheckFailure.INVALID)

    def test_rejects_version_outside_pattern(self):
        for version in ("0.2", "v0.2.0", "0.2.0-beta", " 0.2.0", "", None, 2):
            with self.subTest(version=version):
                data = manifest()
                data["versao"] = version
                self.assert_invalid(data)

    def test_rejects_tag_different_from_version(self):
        for tag in ("v0.1.9", "0.2.0", None):
            with self.subTest(tag=tag):
                data = manifest()
                data["tag"] = tag
                self.assert_invalid(data)

    def test_rejects_package_with_another_name(self):
        for name in ("SoundMine-0.2.0-portable.zip", "soundmine.zip", None):
            with self.subTest(name=name):
                self.assert_invalid(manifest(nome=name))

    def test_rejects_missing_package(self):
        data = manifest()
        del data["pacote"]
        self.assert_invalid(data)

    def test_rejects_invalid_size(self):
        for size in (0, -1, MAX_PACKAGE_BYTES + 1, "10", 1.5, True, None):
            with self.subTest(size=size):
                self.assert_invalid(manifest(tamanho=size))

    def test_rejects_missing_or_wrong_digest(self):
        for digest in (None, "", "sha256:" + DIGEST, "A" * 64, "abc", 10):
            with self.subTest(digest=digest):
                self.assert_invalid(manifest(sha256=digest))

    def test_rejects_data_that_is_not_an_object(self):
        for data in ([], "texto", None, {"versao": "0.2.0"}):
            with self.subTest(data=data):
                self.assert_invalid(data)

    def test_notes_are_optional(self):
        data = manifest()
        del data["novidades"]
        self.assertEqual(release_from(data).notes, {})

    def test_notes_are_normalized(self):
        data = manifest()
        data["novidades"] = {"pt": "  - Correção\r\n- Novo efeito  "}
        self.assertEqual(release_from(data).notes, {"pt": "- Correção\n- Novo efeito"})

    def test_rejects_invalid_notes(self):
        for notes in ("texto", ["pt"], {"pt": 10}, {"PT": "x"}, {"pt-BR": "x"}, {1: "x"}):
            with self.subTest(notes=notes):
                data = manifest()
                data["novidades"] = notes
                self.assert_invalid(data)


class NotesForTests(unittest.TestCase):
    NOTES = {"pt": "V 1.0.1\n- Correção", "en": "V 1.0.1\n- Fix", "es": ""}

    def test_shows_current_language(self):
        self.assertEqual(notes_for(self.NOTES, "pt"), "V 1.0.1\n- Correção")
        self.assertEqual(notes_for(self.NOTES, "en"), "V 1.0.1\n- Fix")

    def test_missing_or_empty_language_falls_back_to_portuguese(self):
        self.assertEqual(notes_for(self.NOTES, "es"), "V 1.0.1\n- Correção")
        self.assertEqual(notes_for({"pt": "- Correção"}, "en"), "- Correção")

    def test_without_language_or_portuguese_is_empty(self):
        self.assertEqual(notes_for({"en": "- Fix"}, "es"), "")
        self.assertEqual(notes_for({}, "pt"), "")

    def test_long_notes_are_limited(self):
        self.assertEqual(len(notes_for({"pt": "a" * (MAX_NOTES_CHARS + 50)}, "pt")), MAX_NOTES_CHARS)


class FetchTests(unittest.TestCase):
    def test_requests_fixed_https_address(self):
        opener = opener_returning(json.dumps(manifest()).encode())
        release = fetch_latest(opener)
        self.assertEqual(release.version, (0, 2, 0))
        request = opener.calls[0]
        self.assertEqual(request.full_url, MANIFEST_URL)
        self.assertEqual(MANIFEST_URL,
                         "https://github.com/jairoconceicao32/sound-mine/releases/latest/download/versao.json")
        self.assertEqual(request.get_header("User-agent"), "Sound-Mine-updater")

    def test_manifest_must_come_from_the_release_it_describes(self):
        for redirects in ([], published("v0.1.9")):
            with self.subTest(redirects=redirects):
                with self.assertRaises(UpdateCheckError) as caught:
                    fetch_latest(opener_returning(json.dumps(manifest()).encode(), redirects))
                self.assertIs(caught.exception.failure, CheckFailure.INVALID)

    def test_missing_manifest_means_no_update(self):
        error = urllib.error.HTTPError(MANIFEST_URL, 404, "Not Found", {}, None)
        self.assertIsNone(fetch_latest(opener_raising(error)))

    def test_service_error_is_reported(self):
        for code in (403, 429, 500, 503):
            with self.subTest(code=code):
                error = urllib.error.HTTPError(MANIFEST_URL, code, "erro", {}, None)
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

    def test_redirect_without_https_is_refused(self):
        error = UpdateCheckError(CheckFailure.SERVICE, "redirecionamento sem https")
        with self.assertRaises(UpdateCheckError) as caught:
            fetch_latest(opener_raising(error))
        self.assertIs(caught.exception, error)

    def test_invalid_responses_are_rejected(self):
        for body in (b"<html>", b"\xff\xfe", b"[]", b" " * (MAX_RESPONSE_BYTES + 1)):
            with self.subTest(body=body[:10]):
                with self.assertRaises(UpdateCheckError) as caught:
                    fetch_latest(opener_returning(body))
                self.assertIs(caught.exception.failure, CheckFailure.INVALID)

    def test_redirect_handler_refuses_http_and_records_https(self):
        import urllib.request
        from src.models.update_check import _HttpsOnlyRedirect
        visited = []
        handler = _HttpsOnlyRedirect(visited)
        request = urllib.request.Request(MANIFEST_URL)
        with self.assertRaises(UpdateCheckError):
            handler.redirect_request(request, None, 302, "Found", {}, "http://github.com/x")
        handler.redirect_request(request, None, 302, "Found", {}, published()[0])
        self.assertEqual(visited, [published()[0]])

    def test_fetch_records_visited_addresses(self):
        download = fetch("https://github.com/x", 10, opener_returning(b"abc", ["https://outro/y"]))
        self.assertEqual(download.body, b"abc")
        self.assertEqual(download.visited, ("https://github.com/x", "https://outro/y"))

    def test_fetch_refuses_body_over_limit(self):
        with self.assertRaises(UpdateCheckError):
            fetch("https://github.com/x", 2, opener_returning(b"abc"))


class AvailableUpdateTests(unittest.TestCase):
    def release(self, version) -> Release:
        return Release(version, "v", Asset("n", "u", 1, DIGEST))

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
