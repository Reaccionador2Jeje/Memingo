"""AtDev Accounts login for the MGOA command-line client.

Uses OAuth 2.0 Authorization Code + PKCE with a loopback callback. Tokens are
stored in the user's private config directory and never written to the project.
"""
import base64
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ISSUER = "https://atdev-accounts.cristopheriguaran-7.workers.dev"
CLIENT_ID = "mgoa-registry"
SCOPES = "openid profile email"
CALLBACK_PATH = "/callback"
TIMEOUT_SECONDS = 300


class AuthError(Exception):
    """Raised when AtDev Accounts authentication fails."""


def _config_path():
    root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "memingo" / "auth.json"


def _request_json(url, data=None, headers=None):
    payload = None
    from . import __version__
    request_headers = {
        "User-Agent": f"MGOA/{__version__} (Memingo package manager)",
        "Accept": "application/json",
    }
    request_headers.update(headers or {})
    if data is not None:
        payload = urllib.parse.urlencode(data).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    request = urllib.request.Request(url, data=payload, headers=request_headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            detail = json.loads(raw.decode("utf-8"))
            message = detail.get("error_description") or detail.get("detail") or detail.get("error")
        except (ValueError, AttributeError):
            message = None
        endpoint = urllib.parse.urlsplit(url).path
        ray = exc.headers.get("CF-Ray") if exc.headers else None
        context = f"HTTP {exc.code} at {endpoint}"
        if ray:
            context += f"; CF-Ray: {ray}"
        raise AuthError(f"AtDev Accounts: {message or 'request rejected'} ({context})") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise AuthError(f"Could not reach AtDev Accounts: {exc}") from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise AuthError("AtDev Accounts returned an invalid response") from exc


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _open_browser(url):
    # Termux exposes Android's browser through this command when Termux:API is installed.
    termux_open = shutil.which("termux-open-url")
    if termux_open:
        try:
            subprocess.Popen([termux_open, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    try:
        return bool(webbrowser.open(url, new=1, autoraise=True))
    except Exception:
        return False


def _save_tokens(tokens):
    path = _config_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    payload = {
        "issuer": ISSUER,
        "client_id": CLIENT_ID,
        "access_token": tokens["access_token"],
        "token_type": tokens.get("token_type", "Bearer"),
        "expires_at": int(time.time()) + int(tokens.get("expires_in", 3600)),
        "scope": tokens.get("scope", SCOPES),
    }
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(payload, stream)
        stream.write("\n")
    os.replace(temporary, path)
    try:
        path.chmod(0o600)
    except OSError:
        pass


def load_access_token():
    path = _config_path()
    try:
        session = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise AuthError("You are not signed in. Run 'mgoa login'.")
    except (OSError, ValueError) as exc:
        raise AuthError("The saved AtDev session is unreadable. Run 'mgoa logout' and sign in again.") from exc
    if session.get("issuer") != ISSUER or session.get("client_id") != CLIENT_ID:
        raise AuthError("The saved session belongs to a different client. Run 'mgoa login' again.")
    if int(session.get("expires_at", 0)) <= int(time.time()) + 30:
        raise AuthError("Your AtDev session has expired. Run 'mgoa login' again.")
    token = session.get("access_token")
    if not token:
        raise AuthError("No access token was found. Run 'mgoa login' again.")
    return token


def user_info():
    token = load_access_token()
    return _request_json(
        ISSUER + "/oauth/userinfo",
        headers={"Authorization": "Bearer " + token},
    )


def logout():
    path = _config_path()
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def login(open_browser=True):
    discovery = _request_json(ISSUER + "/.well-known/openid-configuration")
    if discovery.get("issuer", "").rstrip("/") != ISSUER.rstrip("/"):
        raise AuthError("The identity provider issuer did not match the expected AtDev Accounts issuer.")
    authorization_endpoint = discovery.get("authorization_endpoint")
    token_endpoint = discovery.get("token_endpoint")
    if not authorization_endpoint or not token_endpoint:
        raise AuthError("AtDev Accounts discovery document is missing OAuth endpoints.")

    verifier = _b64url(secrets.token_bytes(48))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    state = _b64url(secrets.token_bytes(32))
    result = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != CALLBACK_PATH:
                self.send_error(404)
                return
            params = urllib.parse.parse_qs(parsed.query)
            returned_state = params.get("state", [""])[0]
            if not secrets.compare_digest(returned_state, state):
                result["error"] = "OAuth state validation failed. Start 'mgoa login' again."
            elif params.get("error"):
                result["error"] = params.get("error_description", params["error"])[0]
            else:
                result["code"] = params.get("code", [""])[0]
                if not result["code"]:
                    result["error"] = "AtDev Accounts did not return an authorization code."
            body = (
                "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                "<title>MGOA login</title><style>body{font:16px system-ui;background:#111827;color:#fff;"
                "display:grid;place-items:center;min-height:90vh}.card{padding:28px;border:1px solid #475569;"
                "border-radius:16px;max-width:480px}</style><main class=card><h1>MGOA</h1>"
                "<p>Login response received. You can return to your terminal.</p></main>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    try:
        server = HTTPServer(("127.0.0.1", 0), CallbackHandler)
    except OSError as exc:
        raise AuthError(f"Could not start the local OAuth callback listener: {exc}") from exc
    server.timeout = TIMEOUT_SECONDS
    port = server.server_port
    redirect_uri = f"http://127.0.0.1:{port}{CALLBACK_PATH}"
    query = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    authorization_url = authorization_endpoint + "?" + query
    print("Opening AtDev Accounts sign-in in your browser…")
    if not open_browser or not _open_browser(authorization_url):
        print("Open this URL in your browser:")
        print(authorization_url)
    print("Waiting for the secure callback (up to 5 minutes)…")
    try:
        server.handle_request()
    finally:
        server.server_close()
    if result.get("error"):
        raise AuthError(result["error"])
    if not result.get("code"):
        raise AuthError("Login timed out. Run 'mgoa login' to try again.")

    tokens = _request_json(token_endpoint, {
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "code": result["code"],
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    })
    if not tokens.get("access_token"):
        raise AuthError(tokens.get("error_description") or tokens.get("error") or "AtDev Accounts did not issue an access token.")
    _save_tokens(tokens)
    profile = _request_json(
        discovery.get("userinfo_endpoint") or ISSUER + "/oauth/userinfo",
        headers={"Authorization": "Bearer " + tokens["access_token"]},
    )
    return profile
