import hashlib
import io
import json
import logging
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from src.models import update_translations as update_translations_module
from src.models.update_check import DOWNLOAD_PREFIX, CheckFailure, UpdateCheckError
from src.models.update_translations import (
    STATE_NAME,
    forget_old,
    manifest_url,
    read_state,
    update_translations,
)

EN = "@codigo=en\n@nome=English\nSair=Exit\n"
EN_FIXED = "@codigo=en\n@nome=English\nSair=Quit\n"
ES = "@codigo=es\n@nome=Español\nSair=Salir\n"


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def entry(code: str, version: str, data: bytes) -> dict:
    return {"idioma": code, "nome": f"{code}-{version}.lang", "tamanho": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


class Server:
    def __init__(self, version: str = "1.1.2", files: dict[str, str] | None = None) -> None:
        self.version = version
        self.bodies: dict[str, bytes] = {}
        self.requests: list[str] = []
        self.publish(files or {})

    def publish(self, files: dict[str, str], manifest: dict | None = None) -> None:
        self.bodies.clear()
        items = []
        for code, text in files.items():
            data = text.encode("utf-8")
            item = entry(code, self.version, data)
            self.bodies[f"{DOWNLOAD_PREFIX}traducoes/{item['nome']}"] = data
            items.append(item)
        data = manifest if manifest is not None else {"versao": self.version, "traducoes": items}
        self.bodies[manifest_url(self.version)] = json.dumps(data).encode()

    def __call__(self, request, visited):
        self.requests.append(request.full_url)
        body = self.bodies.get(request.full_url)
        if body is None:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)
        return Response(body)


class UpdateTranslationsTests(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "lang"

    def update(self, server: Server, version: str = "1.1.2") -> list[str]:
        return update_translations(version, self.folder, server)

    def installed(self, code: str) -> str:
        return (self.folder / f"{code}.lang").read_text(encoding="utf-8")

    def test_manifest_address_is_per_version(self):
        self.assertEqual(manifest_url("1.1.2"),
                         "https://github.com/jairoconceicao32/sound-mine/releases/download/"
                         "traducoes/traducoes-1.1.2.json")

    def test_installs_published_corrections(self):
        self.assertEqual(self.update(Server(files={"en": EN, "es": ES})), ["en", "es"])
        self.assertEqual(self.installed("en"), EN)
        self.assertEqual(self.installed("es"), ES)
        self.assertEqual(read_state(self.folder).version, "1.1.2")

    def test_without_corrections_for_version_nothing_happens(self):
        server = Server()
        server.bodies.clear()
        self.assertEqual(self.update(server), [])
        self.assertFalse(self.folder.exists())

    def test_same_correction_is_not_downloaded_again(self):
        server = Server(files={"en": EN})
        self.update(server)
        server.requests.clear()
        self.assertEqual(self.update(server), [])
        self.assertEqual(server.requests, [manifest_url("1.1.2")])

    def test_new_correction_replaces_downloaded_one(self):
        server = Server(files={"en": EN})
        self.update(server)
        server.publish({"en": EN_FIXED})
        self.assertEqual(self.update(server), ["en"])
        self.assertEqual(self.installed("en"), EN_FIXED)

    def test_manual_translation_is_kept(self):
        self.folder.mkdir(parents=True)
        (self.folder / "en.lang").write_text("@codigo=en\nSair=Manual\n", encoding="utf-8")
        self.assertEqual(self.update(Server(files={"en": EN, "es": ES})), ["es"])
        self.assertEqual(self.installed("en"), "@codigo=en\nSair=Manual\n")

    def test_manual_translation_over_downloaded_one_is_kept(self):
        server = Server(files={"en": EN})
        self.update(server)
        (self.folder / "en.lang").write_text("@codigo=en\nSair=Manual\n", encoding="utf-8")
        server.publish({"en": EN_FIXED})
        self.assertEqual(self.update(server), [])
        self.assertEqual(self.installed("en"), "@codigo=en\nSair=Manual\n")

    def test_restored_translation_is_not_downloaded_again(self):
        server = Server(files={"en": EN})
        self.update(server)
        (self.folder / "en.lang").unlink()
        self.assertEqual(self.update(server), [])
        self.assertFalse((self.folder / "en.lang").exists())
        server.publish({"en": EN_FIXED})
        self.assertEqual(self.update(server), ["en"])

    def test_file_different_from_published_is_refused(self):
        server = Server(files={"en": EN, "es": ES})
        server.bodies[f"{DOWNLOAD_PREFIX}traducoes/en-1.1.2.lang"] = EN_FIXED.encode()
        self.assertEqual(self.update(server), ["es"])
        self.assertFalse((self.folder / "en.lang").exists())

    def test_translation_with_errors_or_other_language_is_refused(self):
        for text in ("@codigo=en\nlinha sem igual\n", ES):
            with self.subTest(text=text):
                server = Server()
                data = text.encode()
                item = entry("en", "1.1.2", data)
                server.bodies[f"{DOWNLOAD_PREFIX}traducoes/en-1.1.2.lang"] = data
                server.bodies[manifest_url("1.1.2")] = json.dumps(
                    {"versao": "1.1.2", "traducoes": [item]}).encode()
                self.assertEqual(self.update(server), [])
                self.assertFalse((self.folder / "en.lang").exists())

    def test_invalid_manifest_is_rejected(self):
        manifests = (
            [],
            {"versao": "1.1.1", "traducoes": []},
            {"versao": "1.1.2"},
            {"versao": "1.1.2", "traducoes": [{"idioma": "pt", "nome": "pt-1.1.2.lang",
                                               "tamanho": 1, "sha256": "a" * 64}]},
            {"versao": "1.1.2", "traducoes": [{"idioma": "en", "nome": "en-1.1.1.lang",
                                               "tamanho": 1, "sha256": "a" * 64}]},
            {"versao": "1.1.2", "traducoes": [{"idioma": "en", "nome": "en-1.1.2.lang",
                                               "tamanho": 0, "sha256": "a" * 64}]},
            {"versao": "1.1.2", "traducoes": [{"idioma": "en", "nome": "en-1.1.2.lang",
                                               "tamanho": 1, "sha256": "x"}]},
            {"versao": "1.1.2", "traducoes": [entry("en", "1.1.2", b"a"), entry("en", "1.1.2", b"b")]},
        )
        for manifest in manifests:
            with self.subTest(manifest=manifest):
                server = Server()
                server.publish({}, manifest)
                with self.assertRaises(UpdateCheckError) as caught:
                    self.update(server)
                self.assertIs(caught.exception.failure, CheckFailure.INVALID)

    def test_service_failure_propagates(self):
        def opener(request, visited):
            raise urllib.error.HTTPError(request.full_url, 500, "erro", {}, None)
        with self.assertRaises(UpdateCheckError) as caught:
            update_translations("1.1.2", self.folder, opener)
        self.assertIs(caught.exception.failure, CheckFailure.SERVICE)

    def test_without_user_folder_nothing_happens(self):
        server = Server(files={"en": EN})
        with mock.patch.object(update_translations_module, "user_lang_folder", return_value=None):
            self.assertEqual(update_translations("1.1.2", opener=server), [])
            forget_old("1.1.2")
        self.assertEqual(server.requests, [])


class ForgetOldTests(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "lang"
        update_translations("1.1.1", self.folder, Server("1.1.1", {"en": EN, "es": ES}))

    def test_corrections_of_previous_version_are_removed(self):
        forget_old("1.1.2", self.folder)
        self.assertFalse((self.folder / "en.lang").exists())
        self.assertFalse((self.folder / "es.lang").exists())
        self.assertEqual(read_state(self.folder).version, "1.1.2")
        self.assertEqual(read_state(self.folder).files, {})

    def test_manual_translation_is_kept_after_program_update(self):
        (self.folder / "en.lang").write_text("@codigo=en\nSair=Manual\n", encoding="utf-8")
        forget_old("1.1.2", self.folder)
        self.assertTrue((self.folder / "en.lang").exists())
        self.assertFalse((self.folder / "es.lang").exists())

    def test_same_version_keeps_corrections(self):
        forget_old("1.1.1", self.folder)
        self.assertTrue((self.folder / "en.lang").exists())

    def test_without_record_nothing_is_removed(self):
        (self.folder / STATE_NAME).unlink()
        forget_old("1.1.2", self.folder)
        self.assertTrue((self.folder / "en.lang").exists())

    def test_invalid_record_is_ignored(self):
        (self.folder / STATE_NAME).write_text("{", encoding="utf-8")
        forget_old("1.1.2", self.folder)
        self.assertTrue((self.folder / "en.lang").exists())
        self.assertIsNone(read_state(self.folder))


if __name__ == "__main__":
    unittest.main()
