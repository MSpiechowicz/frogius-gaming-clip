"""Private YouTube uploads with a desktop OAuth client or a legacy OpenDeck grant."""

import base64
import hashlib
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
import config
from i18n import t
import json
from pathlib import Path
import subprocess as sp
from urllib import request, parse, error
import http.client
import html

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


def _client(data):
    return {k: data[k] for k in ("client_id", "client_secret")}


def _own_client(cfg):
    return _client(json.loads(config.path("youtube.clientSecrets", cfg).read_text())["installed"])


def _credentials():
    cfg = config.load()
    legacy = Path.home() / ".config/opendeck-stream-manager"
    for source in ("own", "opendeck"):
        try:
            if source == "own":
                client = _own_client(cfg)
                token = json.loads(config.path("youtube.token", cfg).read_text())
            else:
                token = json.loads((legacy / "youtube.json").read_text())
                client = _client(json.loads((legacy / "config.json").read_text())["youtube"])
            if (all(client.values()) and token["refresh_token"]
                    and token.get("client_id", client["client_id"]) == client["client_id"]):
                return source, client, token
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            continue
    return None, None, None


def status():
    source, _, token = _credentials()
    result = dict(connected=bool(source), source=source)
    if token and isinstance(token.get("channel"), str):
        result["channel"] = token["channel"]
    return result


def _token_file(cfg):
    dest = config.path("youtube.token", cfg)
    legacy = Path.home() / ".config/opendeck-stream-manager"
    if (dest.is_symlink() or dest.resolve().is_relative_to(legacy.resolve())
            or dest.resolve() in (config.filename().resolve(), config.path("youtube.clientSecrets", cfg).resolve())):
        raise ValueError(t("token_path"))
    if dest.exists():
        try:
            existing = json.loads(dest.read_text())
            if not isinstance(existing, dict) or not existing.get("refresh_token"):
                raise ValueError
        except (OSError, ValueError):
            raise ValueError(t("token_path")) from None
    return dest


def disconnect():
    _token_file(config.load()).unlink(missing_ok=True)
    return status()


def _exchange(client, **grant):
    data = parse.urlencode({**client, **grant}).encode()
    with request.urlopen("https://oauth2.googleapis.com/token", data, timeout=20) as r:
        return json.load(r)


def _channel(auth):
    channel = request.Request(
        "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
        headers=auth,
    )
    with request.urlopen(channel, timeout=20) as r:
        items = json.load(r)["items"]
    if not items:
        raise ValueError(t("no_channel"))
    return items[0]["snippet"]["title"]


def _authorize(client, verifier):
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    result = {}

    class Callback(BaseHTTPRequestHandler):
        timeout = 3

        def log_message(self, *args):
            pass  # The query string contains the authorization code.

        def do_GET(self):
            url = parse.urlsplit(self.path)
            params = parse.parse_qs(url.query)
            if url.path != "/" or params.get("state") != [state]:
                self.send_error(400)
                return
            result["code"] = params.get("code", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(t("oauth_return").encode())

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        redirect = f"http://127.0.0.1:{server.server_port}/"
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + parse.urlencode(dict(
            client_id=client["client_id"], redirect_uri=redirect, response_type="code",
            scope=SCOPES, state=state, code_challenge=challenge, code_challenge_method="S256",
            access_type="offline", prompt="consent",
        ))
        sp.Popen(["xdg-open", url], stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        deadline = time.monotonic() + 300
        while not result:
            server.timeout = deadline - time.monotonic()
            if server.timeout <= 0:
                raise ValueError(t("oauth_timeout"))
            server.handle_request()
    if not result["code"]:
        raise ValueError(t("oauth_denied"))
    return redirect, result["code"]


def connect():
    cfg = config.load()
    try:
        client = _own_client(cfg)
        if not all(client.values()):
            raise ValueError
    except (OSError, KeyError, TypeError, ValueError):
        raise ValueError(t("client_missing")) from None
    dest = _token_file(cfg)
    verifier = secrets.token_urlsafe(64)
    redirect, code = _authorize(client, verifier)
    try:
        token = _exchange(client, code=code, code_verifier=verifier, redirect_uri=redirect,
                          grant_type="authorization_code")
        name = _channel({"Authorization": "Bearer " + token["access_token"]})
        if not token.get("refresh_token"):
            raise ValueError(t("oauth_denied"))
    except (error.URLError, KeyError, json.JSONDecodeError):
        raise ValueError(t("oauth_denied")) from None
    config.write_json(dest, dict(refresh_token=token["refresh_token"],
                                client_id=client["client_id"], channel=name))
    return status()


def upload(file, edit):
    title = edit["title"].strip()
    if not title or any(c in title + edit["description"] for c in "<>"):
        raise ValueError(t("metadata"))
    settings = config.load()["youtube"]
    source, client, token = _credentials()
    if not source:
        raise ValueError(t("connect_first"))
    try:
        try:
            refreshed = _exchange(client, grant_type="refresh_token", refresh_token=token["refresh_token"])
        except error.HTTPError as exc:
            # Google answers 400 invalid_grant once a refresh token expires or is revoked.
            if exc.code == 400 and b"invalid_grant" in exc.read():
                raise ValueError(t("legacy_expired" if source == "opendeck" else "token_expired")) from None
            raise
        auth = {"Authorization": "Bearer " + refreshed["access_token"]}
        name = _channel(auth)
        confirm = t("upload_confirm", title=html.escape(title), name=html.escape(name))
        if sp.run(
            ["kdialog", "--title", t("youtube_title"), "--yesno", confirm]
        ).returncode:
            return None
        payload = {
            "snippet": {
                "title": title,
                "description": edit["description"],
                "categoryId": settings["categoryId"],
                "tags": settings["tags"],
                "defaultLanguage": settings["language"],
                "defaultAudioLanguage": settings["language"],
            },
            "status": {
                "privacyStatus": "private",
                "selfDeclaredMadeForKids": settings["madeForKids"],
                "containsSyntheticMedia": settings["syntheticMedia"],
                "license": "youtube",
                "embeddable": True,
                "publicStatsViewable": True,
            },
            # Since 2026-11-16 YouTube no longer assumes "no paid promotion".
            "paidProductPlacementDetails": {"hasPaidProductPlacement": False},
        }
        init = request.Request(
            "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status,paidProductPlacementDetails&notifySubscribers=false",
            data=json.dumps(payload).encode(),
            headers={
                **auth,
                "Content-Type": "application/json",
                "X-Upload-Content-Type": "video/mp4",
                "X-Upload-Content-Length": str(file.stat().st_size),
            },
        )
        with request.urlopen(init, timeout=30) as r:
            url = parse.urlsplit(r.headers["Location"])
        if url.scheme != "https" or not url.hostname.endswith(".googleapis.com"):
            raise ValueError(t("server"))
        connection = http.client.HTTPSConnection(url.hostname, timeout=300)
        with file.open("rb") as f:
            connection.request(
                "PUT",
                url.path + "?" + url.query,
                body=f,
                headers={
                    **auth,
                    "Content-Length": str(file.stat().st_size),
                    "Content-Type": "video/mp4",
                },
            )
        response = connection.getresponse()
        if response.status not in (200, 201):
            raise ValueError(t("upload_rejected", code=response.status))
        video_id = json.load(response)["id"]
        return video_id, set_thumbnail(video_id, file.with_name("thumbnail.jpg"), auth)
    except error.HTTPError as exc:
        raise ValueError(
            t("legacy_http" if source == "opendeck" else "youtube_http", code=exc.code)
        )


def set_thumbnail(video_id, image, auth):
    """Upload the exported title frame; the video stays uploaded if YouTube refuses it."""
    if not image.is_file():
        return t("no_cover")
    data = image.read_bytes()
    if len(data) > 2 * 1024 * 1024:
        return t("cover_large")
    req = request.Request(
        "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId="
        + parse.quote(video_id),
        data=data,
        headers={**auth, "Content-Type": "image/jpeg"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=60):
            return t("cover")
    except error.HTTPError as exc:
        # 403 usually means the channel is not verified for custom thumbnails yet.
        return t("cover_http", code=exc.code)
