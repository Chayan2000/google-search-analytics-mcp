from __future__ import annotations

import json
import os
import shutil
import webbrowser
from functools import partial
from pathlib import Path
from typing import Any, Optional

import keyring
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
]
KEYRING_SERVICE = "google-search-analytics-mcp"
KEYRING_USERNAME_BASE = "google-oauth"
CLIENT_PATH = Path(os.environ.get("GOOGLE_OAUTH_CLIENT_FILE", "client_secret.json")).expanduser()

DEFAULT_CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def _account_key(account_id: Optional[str] = None) -> str:
    """Return the keyring username for the given account_id (default account if None)."""
    return f"{KEYRING_USERNAME_BASE}-{account_id}" if account_id else KEYRING_USERNAME_BASE


def _chrome_executable() -> Optional[str]:
    """Locate the Chrome executable from env override, PATH, or common install dirs."""
    override = os.environ.get("GOOGLE_OAUTH_CHROME_PATH")
    if override and Path(override).is_file():
        return override
    found = shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("chrome.exe")
    if found:
        return found
    for candidate in DEFAULT_CHROME_PATHS:
        if Path(candidate).is_file():
            return candidate
    return None


def _register_account_browser(account_id: Optional[str]) -> None:
    """Register a webbrowser handler that opens a specific Chrome profile for this account.

    Set GOOGLE_OAUTH_CHROME_PROFILE_<ACCOUNT_ID> (e.g. GOOGLE_OAUTH_CHROME_PROFILE_SPROUTMEDIA)
    to the Chrome profile directory name (for example "Profile 3", found in
    chrome://version under "Profile Path"). When unset, Google's normal default-browser
    behavior is used, which may reuse whichever Chrome profile is already signed in.
    """
    key_suffix = (account_id or "default").upper().replace("-", "_")
    profile_dir = os.environ.get(f"GOOGLE_OAUTH_CHROME_PROFILE_{key_suffix}")
    if not profile_dir:
        return
    chrome_path = _chrome_executable()
    if not chrome_path:
        return
    cmd = [chrome_path, f"--profile-directory={profile_dir}", "--new-window", "%s"]
    browser = webbrowser.GenericBrowser(cmd)
    webbrowser.register(f"chrome-profile-{key_suffix.lower()}", None, browser, preferred=True)


def load_credentials(account_id: Optional[str] = None) -> Credentials:
    """Load or acquire Google credentials for a specific account."""
    creds: Credentials | None = None
    username = _account_key(account_id)
    saved = keyring.get_password(KEYRING_SERVICE, username)
    if saved:
        try:
            creds = Credentials.from_authorized_user_info(json.loads(saved), SCOPES)
        except (ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("Saved Google credentials are invalid; disconnect and reconnect") from exc
        if not creds.scopes or not set(SCOPES).issubset(set(creds.scopes)):
            raise RuntimeError("Saved Google authorization lacks the required read-only scopes")

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as exc:
            from google.auth.exceptions import RefreshError

            if isinstance(exc, RefreshError):
                keyring.delete_password(KEYRING_SERVICE, username)
                raise RuntimeError(  # noqa: TRY004
                    "Google authorization was rejected or expired. Reconnect your Google account."
                ) from exc
            raise RuntimeError("Google credentials could not be refreshed; retry later") from exc
    if creds and creds.valid:
        _save_credentials(creds, account_id)
        return creds

    if not CLIENT_PATH.is_file():
        raise RuntimeError(
            f"OAuth desktop client file not found at {CLIENT_PATH}. "
            "Set GOOGLE_OAUTH_CLIENT_FILE or place client_secret.json in the working directory."
        )
    try:
        client_config = json.loads(CLIENT_PATH.read_text(encoding="utf-8"))
        installed = client_config.get("installed")
        if not isinstance(installed, dict):
            raise TypeError("OAuth client file must contain an installed desktop client")
        secretless = not installed.get("client_secret")
        installed.setdefault("client_secret", "")
        flow = InstalledAppFlow.from_client_config(
            client_config, SCOPES, autogenerate_code_verifier=True
        )
        if secretless:
            flow.fetch_token = partial(_fetch_token_without_client_secret, flow)
        _register_account_browser(account_id)
        creds = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            timeout_seconds=300,
        )
    except Exception as exc:
        raise RuntimeError("Google sign-in failed or timed out. Check the OAuth setup and retry.") from exc
    _save_credentials(creds, account_id)
    return creds


def _fetch_token_without_client_secret(flow: InstalledAppFlow, **kwargs: Any) -> Any:
    """Exchange a public desktop client code without a client-secret parameter."""
    kwargs.setdefault("client_secret", None)
    kwargs.setdefault("include_client_id", True)
    kwargs.setdefault("code_verifier", flow.code_verifier)
    return flow.oauth2session.fetch_token(flow.client_config["token_uri"], **kwargs)


def _save_credentials(creds: Credentials, account_id: Optional[str] = None) -> None:
    """Store refresh/access token JSON in the OS keyring, never a plaintext file."""
    username = _account_key(account_id)
    keyring.set_password(KEYRING_SERVICE, username, creds.to_json())


def list_connected_accounts() -> list[str]:
    """Return all account_ids that have saved credentials."""
    accounts = []
    try:
        # Try default account
        if keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME_BASE):
            accounts.append("default")
        # Check for other accounts - we need to enumerate, keyring doesn't support listing
        # For now we return known patterns, caller can try common ones
    except keyring.errors.PasswordGetError:
        pass
    return accounts


def disconnect_google(account_id: Optional[str] = None) -> str:
    """Delete locally stored credentials for the given account_id (default account if None)."""
    username = _account_key(account_id)
    try:
        keyring.delete_password(KEYRING_SERVICE, username)
    except keyring.errors.PasswordDeleteError:
        return f"No saved Google credentials found for account '{account_id or 'default'}'." 
    return f"Saved Google credentials deleted for account '{account_id or 'default'}'. Revoke access in your Google Account to end the grant fully."


def redact_google_error(error: Exception) -> str:
    """Return provider error text without accidentally surfacing OAuth secrets."""
    return "Google API request failed; details were suppressed."


def parse_date(value: str, field: str) -> str:
    from datetime import date

    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field} must be YYYY-MM-DD") from exc


def ensure_limit(value: int, maximum: int = 1000) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= maximum:
        raise ValueError(f"limit must be an integer from 1 to {maximum}")
    return value


def json_result(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
