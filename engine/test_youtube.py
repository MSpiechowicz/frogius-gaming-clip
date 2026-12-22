import base64
import hashlib
import io
import json
from types import SimpleNamespace
from unittest.mock import patch
from urllib import parse

import config
import studio
import upload_private as youtube
from test_support import IsolatedTest


class YouTubeTests(IsolatedTest):
    def setUp(self):
        super().setUp()
        client = self.root / "desktop.json"
        config.write_json(client, {"installed": {"client_id": "desktop", "client_secret": "example"}})
        config.update({"youtube": {"clientSecrets": str(client)}})
        self.token = config.path("youtube.token")

    def test_connect_and_disconnect_with_legacy(self):
        legacy = self.root / ".config/opendeck-stream-manager"
        config.write_json(legacy / "youtube.json", {"refresh_token": "old"})
        config.write_json(legacy / "config.json", {"youtube": {"client_id": "old", "client_secret": "secret"}})
        self.assertEqual(youtube.status(), {"connected": True, "source": "opendeck"})
        with (
            patch.object(youtube, "_authorize", return_value=("http://127.0.0.1:1234/", "code")),
            patch.object(youtube, "_exchange", return_value={"access_token": "access", "refresh_token": "refresh"}),
            patch.object(youtube, "_channel", return_value="Demo"),
        ):
            result = studio.run({"op": "youtube_connect"})
        self.assertEqual(result, {"connected": True, "source": "own", "channel": "Demo"})
        self.assertEqual(self.token.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("access", self.token.read_text())
        self.assertNotIn("refresh_token", json.dumps(studio.settings_get()))
        self.assertEqual(studio.run({"op": "youtube_disconnect"})["source"], "opendeck")
        self.assertFalse(self.token.exists())
        self.assertTrue((legacy / "youtube.json").is_file())

    def test_oauth_redirect_state_and_pkce(self):
        # Exercise the actual callback handler with in-memory HTTP requests.
        with patch.object(youtube, "HTTPServer") as server, patch.object(youtube.sp, "Popen") as browser:
            instance = server.return_value.__enter__.return_value
            instance.server_port = 52500
            calls = []

            def handle():
                handler = server.call_args.args[1]
                query = parse.parse_qs(parse.urlsplit(browser.call_args.args[0][1]).query)
                state = query["state"][0] if calls else "wrong"
                raw = f"GET /?code=example&state={state} HTTP/1.0\r\n\r\n".encode()
                conn = SimpleNamespace(makefile=lambda *a: io.BytesIO(raw), sendall=calls.append,
                                       settimeout=lambda t: None)
                handler(conn, ("127.0.0.1", 1), instance)

            instance.handle_request.side_effect = handle
            redirect, code = youtube._authorize({"client_id": "test"}, "verifier")
            self.assertEqual(server.call_args.args[0], ("127.0.0.1", 0))
            self.assertEqual(instance.handle_request.call_count, 2)
            self.assertEqual((redirect, code), ("http://127.0.0.1:52500/", "example"))
            query = parse.parse_qs(parse.urlsplit(browser.call_args.args[0][1]).query)
            expected = base64.urlsafe_b64encode(hashlib.sha256(b"verifier").digest()).decode().rstrip("=")
            self.assertEqual(query["code_challenge"], [expected])
            self.assertEqual(query["code_challenge_method"], ["S256"])
            self.assertEqual(query["scope"], [youtube.SCOPES])

    def test_disconnect_protects_other_files(self):
        self.token.parent.mkdir(exist_ok=True)
        self.token.write_text('{"important": true}')
        with self.assertRaises(ValueError):
            youtube.disconnect()
        self.assertTrue(self.token.exists())

    def test_private_upload_metadata(self):
        config.write_json(self.token, {"refresh_token": "test"})
        config.update({"youtube": {"tags": ["Tag"], "language": "pl", "categoryId": "24",
                                    "madeForKids": True, "syntheticMedia": True}})
        file = self.root / "clip.mp4"
        file.write_bytes(b"clip")
        with (
            patch.object(youtube, "_exchange", return_value={"access_token": "fake"}),
            patch.object(youtube, "_channel", return_value="Demo"),
            patch.object(youtube.sp, "run", return_value=SimpleNamespace(returncode=0)),
            patch.object(youtube.request, "urlopen") as init,
            patch.object(youtube.http.client, "HTTPSConnection") as conn,
        ):
            init.return_value.__enter__.return_value.headers = {"Location": "https://www.googleapis.com/upload"}
            response = io.BytesIO(b'{"id":"demo"}')
            response.status = 201
            conn.return_value.getresponse.return_value = response
            youtube.upload(file, {"title": "Title", "description": ""})
        data = json.loads(init.call_args.args[0].data)
        self.assertEqual(data["snippet"]["tags"], ["Tag"])
        self.assertEqual(data["snippet"]["defaultLanguage"], "pl")
        self.assertEqual(data["snippet"]["categoryId"], "24")
        self.assertEqual(data["status"]["privacyStatus"], "private")
        self.assertTrue(data["status"]["selfDeclaredMadeForKids"])
        self.assertTrue(data["status"]["containsSyntheticMedia"])
