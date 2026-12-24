"""Desktop OAuth connections. Credentials and grants live outside the repository."""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from user_settings import PRIVATE_DIR, write_private_json


@dataclass(frozen=True)
class Service:
    key: str
    provider: str
    scope: str
    probe_url: str


_GOOGLE = "https://www.googleapis.com/auth/"
_GRAPH = "https://graph.microsoft.com/"
SERVICES = {
    "Google Calendar": Service("google-calendar", "google", _GOOGLE + "calendar.events.readonly",
                               "https://www.googleapis.com/calendar/v3/calendars/primary/events?maxResults=1"),
    "Gmail": Service("gmail", "google", " ".join((_GOOGLE + "gmail.readonly", _GOOGLE + "gmail.send")),
                    "https://gmail.googleapis.com/gmail/v1/users/me/profile"),
    "Google Classroom": Service("classroom", "google", " ".join((
                                _GOOGLE + "classroom.courses.readonly",
                                _GOOGLE + "classroom.coursework.me.readonly",
                                _GOOGLE + "classroom.announcements.readonly")),
                                "https://classroom.googleapis.com/v1/courses?pageSize=1"),
    "Google Drive": Service("google-drive", "google", _GOOGLE + "drive.readonly",
                            "https://www.googleapis.com/drive/v3/files?pageSize=1&fields=files(id)"),
    "Outlook": Service("outlook", "microsoft", _GRAPH + "Mail.ReadBasic",
                       _GRAPH + "v1.0/me/messages?$top=1&$select=id"),
    "Outlook Calendar": Service("outlook-calendar", "microsoft", _GRAPH + "Calendars.ReadBasic",
                                _GRAPH + "v1.0/me/events?$top=1&$select=id"),
    "OneDrive": Service("onedrive", "microsoft", _GRAPH + "Files.Read",
                        _GRAPH + "v1.0/me/drive/root/children?$top=1&$select=id"),
}

_ENDPOINTS = {
    "google": ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"),
    "microsoft": (
        "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "https://login.microsoftonline.com/common/oauth2/v2.0/token",
    ),
}


class ConnectionError(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _request(url, *, data=None, json_data=None, token=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if json_data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(json_data).encode("utf-8")
    else:
        body = urlencode(data).encode() if data is not None else None
    request = Request(url, data=body, headers=headers)
    try:
        with build_opener(_NoRedirect()).open(request, timeout=12) as response:
            result = json.loads(response.read(1_048_576))
            if not isinstance(result, dict):
                raise ValueError
            return result
    except HTTPError as error:
        if data is not None:
            try:
                reason = json.loads(error.read(8192)).get("error")
            except (OSError, ValueError, AttributeError):
                reason = None
            if reason == "invalid_grant":
                raise ConnectionError("The grant is no longer valid. Reconnect this service.") from None
            if reason in ("invalid_client", "unauthorized_client"):
                raise ConnectionError("The provider rejected this OAuth client. Check the app registration.") from None
        if error.code == 401:
            raise ConnectionError("Google authorization expired. Reconnect this service.") from None
        if error.code == 403:
            raise ConnectionError("Access denied. Check that the API is enabled and consent was granted.") from None
        raise ConnectionError(f"The provider returned HTTP {error.code}.") from None
    except (URLError, OSError, ValueError):
        raise ConnectionError("Could not read the provider response. Check your connection and try again.") from None


def _path(name):
    return PRIVATE_DIR / "oauth" / (name + ".json")


def _read(name):
    try:
        result = json.loads(_path(name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise ConnectionError("Could not read the local OAuth configuration.") from None
    if not isinstance(result, dict):
        raise ConnectionError("Invalid local OAuth configuration.")
    return result


def _save(name, value):
    try:
        PRIVATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = _path(name)
        path.parent.mkdir(mode=0o700, exist_ok=True)
        write_private_json(path, value)
    except OSError:
        raise ConnectionError("Could not save the local OAuth configuration.") from None


def configure_google(payload):
    client = payload.get("installed") if isinstance(payload, dict) else None
    if not isinstance(client, dict):
        raise ConnectionError("Choose the OAuth JSON for a Google Desktop app.")
    client_id = client.get("client_id")
    secret = client.get("client_secret")
    if not isinstance(client_id, str) or not re.fullmatch(r"[\w-]+\.apps\.googleusercontent\.com", client_id):
        raise ConnectionError("Invalid Google Desktop client ID.")
    if not isinstance(secret, str) or not secret.strip():
        raise ConnectionError("The Google Desktop client JSON is missing its client secret.")
    _save("google-client", {"client_id": client_id, "client_secret": secret})


def configure_microsoft(client_id):
    client_id = client_id.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", client_id):
        raise ConnectionError("Enter the Application (client) ID from Microsoft Entra.")
    _save("microsoft-client", {"client_id": client_id})


def status(service):
    client = _read(service.provider + "-client")
    if not client.get("client_id"):
        return "App setup required"
    grant = _read(service.key)
    if grant.get("client_id") == client["client_id"] and grant.get("access_token"):
        return "Authorized locally"
    return "Not connected"


def forget(service):
    try:
        _path(service.key).unlink(missing_ok=True)
    except OSError:
        raise ConnectionError("Could not remove the local connection.") from None


class _LoopbackServer(HTTPServer):
    timeout = 0.25

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(1)
        return connection, address


def _receive_code(service, client, open_browser, cancelled):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never log the authorization code in the callback URL.

        def do_GET(self):
            location = urlsplit(self.path)
            params = parse_qs(location.query)
            returned_state = params.get("state", [""])[0]
            try:
                valid_state = hmac.compare_digest(returned_state.encode(), state.encode())
            except UnicodeError:
                valid_state = False
            if location.path != "/" or not valid_state:
                self.send_error(400, "Invalid OAuth callback")
                return
            result["code"] = params.get("code", [""])[0] if "error" not in params else ""
            body = b"Return to LIA Settings to see the connection result."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    with _LoopbackServer(("127.0.0.1", 0), Callback) as server:
        host = "127.0.0.1" if service.provider == "google" else "localhost"
        redirect = f"http://{host}:{server.server_port}/"
        params = dict(client_id=client["client_id"], response_type="code", redirect_uri=redirect,
                      scope=service.scope, state=state, code_challenge=challenge, code_challenge_method="S256")
        if service.provider == "google":
            params.update(access_type="offline", prompt="consent select_account")
        else:
            params.update(response_mode="query", prompt="select_account", scope=service.scope + " offline_access")
        open_browser(_ENDPOINTS[service.provider][0] + "?" + urlencode(params))
        deadline = time.monotonic() + 180
        while not result and not cancelled.is_set() and time.monotonic() < deadline:
            server.handle_request()
    if cancelled.is_set():
        raise ConnectionError("Connection cancelled.")
    if not result:
        raise ConnectionError("Sign-in timed out. Try connecting again.")
    if not result["code"]:
        raise ConnectionError("The provider did not grant access. Review the browser message.")
    return dict(grant_type="authorization_code", code=result["code"],
                redirect_uri=redirect, code_verifier=verifier)


def _token(service, client, payload, previous_refresh=None):
    fields = dict(payload, **client)
    response = _request(_ENDPOINTS[service.provider][1], data=fields)
    access = response.get("access_token")
    refresh = response.get("refresh_token") or previous_refresh
    if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
        raise ConnectionError("The provider did not issue a reusable grant. Reconnect and allow offline access.")
    return dict(client_id=client["client_id"], access_token=access, refresh_token=refresh)


def connect(service, open_browser, cancelled):
    client = _read(service.provider + "-client")
    if not client:
        raise ConnectionError("Set up the OAuth app before connecting.")
    grant = _token(service, client, _receive_code(service, client, open_browser, cancelled))
    if cancelled.is_set():
        raise ConnectionError("Connection cancelled.")
    _request(service.probe_url, token=grant["access_token"])
    if cancelled.is_set():
        raise ConnectionError("Connection cancelled.")
    _save(service.key, grant)


def verify(service):
    client = _read(service.provider + "-client")
    grant = _read(service.key)
    if not grant.get("refresh_token") or grant.get("client_id") != client.get("client_id"):
        raise ConnectionError("Connect this service first.")
    refreshed = _token(service, client, dict(grant_type="refresh_token", refresh_token=grant["refresh_token"]),
                       previous_refresh=grant["refresh_token"])
    # Persist rotated refresh tokens even if the API is temporarily unavailable.
    _save(service.key, refreshed)
    _request(service.probe_url, token=refreshed["access_token"])


def google_request(service_name, url):
    """Perform a read-only Google API request with the service's local grant."""
    service = SERVICES.get(service_name)
    if service is None or service.provider != "google":
        raise ConnectionError("Unknown Google service.")
    client = _read("google-client")
    grant = _read(service.key)
    if not grant.get("refresh_token") or grant.get("client_id") != client.get("client_id"):
        raise ConnectionError(f"Connect {service_name} in LIA Settings first.")
    refreshed = _token(service, client, dict(grant_type="refresh_token", refresh_token=grant["refresh_token"]),
                       previous_refresh=grant["refresh_token"])
    _save(service.key, refreshed)
    return _request(url, token=refreshed["access_token"])


def google_post(service_name, url, payload):
    """POST a JSON payload to an authorized Google API endpoint."""
    service = SERVICES.get(service_name)
    if service is None or service.provider != "google":
        raise ConnectionError("Unknown Google service.")
    client = _read("google-client")
    grant = _read(service.key)
    if not grant.get("refresh_token") or grant.get("client_id") != client.get("client_id"):
        raise ConnectionError(f"Connect {service_name} in LIA Settings first.")
    refreshed = _token(service, client, dict(grant_type="refresh_token", refresh_token=grant["refresh_token"]),
                       previous_refresh=grant["refresh_token"])
    _save(service.key, refreshed)
    return _request(url, json_data=payload, token=refreshed["access_token"])


def google_content(service_name, url, max_bytes=1_000_000):
    """Fetch bounded read-only content from an authorized Google API endpoint."""
    service = SERVICES.get(service_name)
    if service is None or service.provider != "google":
        raise ConnectionError("Unknown Google service.")
    client = _read("google-client")
    grant = _read(service.key)
    if not grant.get("refresh_token") or grant.get("client_id") != client.get("client_id"):
        raise ConnectionError(f"Connect {service_name} in LIA Settings first.")
    refreshed = _token(service, client, dict(grant_type="refresh_token", refresh_token=grant["refresh_token"]),
                       previous_refresh=grant["refresh_token"])
    _save(service.key, refreshed)
    request = Request(url, headers={"Accept": "*/*", "Authorization": "Bearer " + refreshed["access_token"]})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=20) as response:
            content = response.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise ConnectionError("Google file content is too large to read in one request.")
            return content
    except HTTPError as error:
        if error.code == 401:
            raise ConnectionError("Google authorization expired. Reconnect this service.") from None
        if error.code == 403:
            raise ConnectionError("Google denied access to this file's content.") from None
        raise ConnectionError(f"The provider returned HTTP {error.code}.") from None
    except (URLError, OSError):
        raise ConnectionError("Could not read the provider response. Check your connection and try again.") from None
