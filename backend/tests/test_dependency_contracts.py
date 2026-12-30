"""What stored data and Google sign-in need from the security libraries (feature 0147).

Other tests encrypt and decrypt with the same installed version and replace Google's
``Flow`` with a mock, so an incompatible upgrade of ``cryptography`` or ``oauthlib``
would pass them and break only in production.
"""

import base64
import datetime
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs
from uuid import uuid4

import google.auth.crypt
import google.auth.jwt
import google.oauth2.id_token
import pytest
from common.integration_crypto import decrypt_secret
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from gcal_sync import service

# Made with cryptography 48.0.0 and the key that the test below builds.
STORED_BY_VERSION_48 = (
    b"gAAAAABpVbkAj7LvVpyiZ9o2YOuz1CIcfWR_tmFl36sDhh5-yntRTIFFhYn4mO0WmSEmv_1BM3-oylTGE6GuySp"
    b"ExfxjapsL4fQrz5rYhKH205nc2B4zi2k="
)


def test_a_value_encrypted_by_an_older_version_still_opens(settings):
    settings.CALDAV_ENCRYPTION_KEY = base64.urlsafe_b64encode(b"day-forge upgrade test key 32 by")
    opened = decrypt_secret(
        STORED_BY_VERSION_48, setting_name="CALDAV_ENCRYPTION_KEY", safe_error="unreadable"
    )
    assert opened == "старый token"


def _signing_key_and_certificate():
    """Return a new RSA key and its self-signed certificate, both as PEM."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = datetime.datetime.now(datetime.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return key_pem, certificate.public_bytes(serialization.Encoding.PEM).decode()


@pytest.fixture
def google_server(settings, monkeypatch):
    """A local stand-in for Google's token, certificate and calendar list endpoints."""
    key_pem, certificate_pem = _signing_key_and_certificate()

    class Google(BaseHTTPRequestHandler):
        issued = {"access_token": uuid4().hex, "refresh_token": uuid4().hex}
        forms = []
        client = None
        bearer = None

        def do_POST(self):
            type(self).client = self.headers["Authorization"]
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            self.forms.append({name: values[0] for name, values in parse_qs(body).items()})
            reply = {**self.issued, "id_token": self.id_token}
            self._reply({**reply, "token_type": "Bearer", "expires_in": 3600})

        def do_GET(self):
            if self.path == "/certs":
                self._reply({"test-key": certificate_pem})
                return
            type(self).bearer = self.headers["Authorization"]
            self._reply({"items": [{"id": "me@example.com", "primary": True}]})

        def _reply(self, payload):
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Google)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    settings.GOOGLE_OAUTH_TOKEN_URI = f"{base}/token"
    settings.GOOGLE_CALENDAR_API_BASE = base
    settings.GOOGLE_OAUTH_CLIENT_ID = "client"
    settings.GOOGLE_OAUTH_CLIENT_SECRET = uuid4().hex
    settings.GOOGLE_OAUTH_REDIRECT_URI = "https://app.test/callback/"
    monkeypatch.setenv("OAUTHLIB_INSECURE_TRANSPORT", "1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(google.oauth2.id_token, "_GOOGLE_OAUTH2_CERTS_URL", f"{base}/certs")
    now = int(datetime.datetime.now(datetime.UTC).timestamp())
    claims = {
        "iss": "https://accounts.google.com", "aud": "client", "sub": "account-1",
        "email": "me@example.com", "iat": now, "exp": now + 3600,
    }
    signer = google.auth.crypt.RSASigner.from_string(key_pem, key_id="test-key")
    Google.id_token = google.auth.jwt.encode(signer, claims).decode()
    yield Google
    server.shutdown()
    server.server_close()


def test_google_code_exchange_through_the_real_flow(google_server, settings):
    result = service.exchange_code("the-code", "the-state")

    assert result.pop("expiry").utcoffset().total_seconds() == 0
    assert result == {
        "google_account_id": "account-1", "email": "me@example.com", **google_server.issued
    }
    assert google_server.bearer == f"Bearer {google_server.issued['access_token']}"
    [form] = google_server.forms
    assert form["grant_type"] == "authorization_code"
    assert form["code"] == "the-code"
    assert form["redirect_uri"] == settings.GOOGLE_OAUTH_REDIRECT_URI
    # The flow sends the client ID and secret as HTTP Basic credentials.
    client = base64.b64decode(google_server.client.removeprefix("Basic ")).decode()
    assert client == f"client:{settings.GOOGLE_OAUTH_CLIENT_SECRET}"
    assert "code_verifier" not in form


def test_google_token_refresh_through_the_real_library(google_server):
    stored = uuid4().hex
    access, expiry, rotated = service._refresh_sync(stored)

    assert (access, rotated) == (
        google_server.issued["access_token"], google_server.issued["refresh_token"]
    )
    assert expiry is not None
    [form] = google_server.forms
    assert (form["grant_type"], form["refresh_token"]) == ("refresh_token", stored)


def test_an_identity_token_signed_by_another_key_is_refused(google_server):
    other_key, _ = _signing_key_and_certificate()
    signer = google.auth.crypt.RSASigner.from_string(other_key, key_id="test-key")
    claims = google.auth.jwt.decode(google_server.id_token, verify=False)
    google_server.id_token = google.auth.jwt.encode(signer, claims).decode()

    with pytest.raises(service.GoogleCalAuthError, match="id_token verification failed"):
        service.exchange_code("the-code", "the-state")
