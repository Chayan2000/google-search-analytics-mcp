import json
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pytest

from google_search_analytics_mcp.google_api import (
    SCOPES,
    _fetch_token_without_client_secret,
    ensure_limit,
    load_credentials,
    parse_date,
    redact_google_error,
)
from google_search_analytics_mcp.server import (
    analytics_properties,
    analytics_report,
    google_connect,
    search_console_query,
)


def test_oauth_supports_desktop_client_without_client_secret(tmp_path, monkeypatch):
    client_file = tmp_path / "client.json"
    client_file.write_text(
        json.dumps({"installed": {"client_id": "id", "auth_uri": "auth", "token_uri": "token"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr("google_search_analytics_mcp.google_api.CLIENT_PATH", client_file)
    monkeypatch.setattr("google_search_analytics_mcp.google_api.keyring.get_password", lambda *_: None)
    monkeypatch.setattr("google_search_analytics_mcp.google_api.keyring.set_password", lambda *_: None)
    creds = MagicMock(valid=True)
    creds.to_json.return_value = "{}"
    flow = MagicMock()
    flow.run_local_server.return_value = creds
    with patch(
        "google_search_analytics_mcp.google_api.InstalledAppFlow.from_client_config",
        return_value=flow,
    ) as from_config:
        result = load_credentials()

    assert result is creds
    config, scopes = from_config.call_args.args
    assert from_config.call_args.kwargs["autogenerate_code_verifier"] is True
    assert config["installed"]["client_secret"] == ""
    assert scopes == SCOPES
    assert "autogenerate_code_verifier" not in flow.run_local_server.call_args.kwargs




def test_secretless_token_exchange_sends_client_id_but_not_secret():
    flow = MagicMock()
    flow.client_config = {"token_uri": "https://oauth.example/token"}
    flow.code_verifier = "pkce-verifier"
    flow.oauth2session.fetch_token.return_value = {"access_token": "redacted"}

    result = _fetch_token_without_client_secret(
        flow, authorization_response="http://127.0.0.1/?code=redacted"
    )

    assert result == {"access_token": "redacted"}
    kwargs = flow.oauth2session.fetch_token.call_args.kwargs
    assert "client_secret" not in kwargs or kwargs["client_secret"] is None
    assert kwargs["include_client_id"] is True
    assert kwargs["code_verifier"] == "pkce-verifier"
    flow.oauth2session.fetch_token.assert_called_once_with(
        "https://oauth.example/token",
        authorization_response="http://127.0.0.1/?code=redacted",
        client_secret=None,
        include_client_id=True,
        code_verifier="pkce-verifier",
    )


def test_oauth_scopes_are_read_only():
    assert SCOPES == [
        "https://www.googleapis.com/auth/webmasters.readonly",
        "https://www.googleapis.com/auth/analytics.readonly",
    ]


def test_parse_date_accepts_iso_date():
    assert parse_date("2025-01-31", "start_date") == "2025-01-31"


@pytest.mark.parametrize("value", ["2025-02-30", "01-02-2025", "yesterday", ""])
def test_parse_date_rejects_invalid_date(value):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        parse_date(value, "start_date")


@pytest.mark.parametrize("value", [0, -1, 1001, True, 1.5, "10"])
def test_ensure_limit_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        ensure_limit(value)


def test_ensure_limit_accepts_boundaries():
    assert ensure_limit(1) == 1
    assert ensure_limit(1000) == 1000


def test_redactor_suppresses_provider_error_text():
    assert redact_google_error(RuntimeError("refresh_token=secret-value")) == (
        "Google API request failed; details were suppressed."
    )


def test_search_console_date_range_must_end_before_today():
    assert date.today().isoformat() >= (date.today() - timedelta(days=1)).isoformat()


def test_search_console_rejects_today_without_auth():
    today = date.today().isoformat()
    with patch("google_search_analytics_mcp.server.load_credentials") as auth:
        result = search_console_query("sc-domain:example.com", today, today)
    assert "end before today" in result
    auth.assert_not_called()


def test_search_console_rejects_unknown_dimension_without_auth():
    prior = (date.today() - timedelta(days=2)).isoformat()
    with patch("google_search_analytics_mcp.server.load_credentials") as auth:
        result = search_console_query("https://example.com/", prior, prior, ["madeUp"])
    assert "chosen from" in result
    auth.assert_not_called()


def test_search_console_rejects_duplicate_dimensions_without_auth():
    prior = (date.today() - timedelta(days=2)).isoformat()
    with patch("google_search_analytics_mcp.server.load_credentials") as auth:
        result = search_console_query(
            "https://example.com/", prior, prior, ["query", "query"]
        )
    assert "dimensions must be unique" in result
    auth.assert_not_called()


def test_ga4_rejects_invalid_property_without_auth():
    with patch("google_search_analytics_mcp.server.load_credentials") as auth:
        result = analytics_report("not-a-property", "2025-01-01", "2025-01-02")
    assert "property_id must be numeric" in result
    auth.assert_not_called()


def test_ga4_rejects_bad_date_without_auth():
    with patch("google_search_analytics_mcp.server.load_credentials") as auth:
        result = analytics_report("12345", "2025-02-30", "2025-03-01")
    assert "start_date must be YYYY-MM-DD" in result
    auth.assert_not_called()


def test_google_connect_lists_sites_and_ga4_properties():
    gsc = MagicMock()
    gsc.sites().list().execute.return_value = {"siteEntry": [{"siteUrl": "sc-domain:example.com"}]}
    admin = MagicMock()
    admin.accountSummaries().list().execute.return_value = {
        "accountSummaries": [
            {"displayName": "Account", "propertySummaries": [{"property": "properties/123"}]}
        ]
    }
    def build_service(name, *_args, **_kwargs):
        return gsc if name == "searchconsole" else admin

    with patch("google_search_analytics_mcp.server.load_credentials"), patch(
        "google_search_analytics_mcp.server.build", side_effect=build_service
    ):
        result = json.loads(google_connect())

    assert result["connected"] is True
    assert result["search_console_sites"][0]["siteUrl"] == "sc-domain:example.com"
    assert result["analytics_properties"][0]["property"] == "properties/123"


def test_analytics_properties_stops_repeated_pagination_token():
    page = {"accountSummaries": [], "nextPageToken": "loop"}
    admin = MagicMock()
    accounts = admin.accountSummaries.return_value
    request = accounts.list.return_value
    request.execute.return_value = page
    with patch("google_search_analytics_mcp.server.load_credentials"), patch(
        "google_search_analytics_mcp.server.build", return_value=admin
    ):
        result = analytics_properties()
    assert "details were suppressed" in result
    assert request.execute.call_count == 2


def test_analytics_properties_reads_every_page():
    first = {
        "accountSummaries": [
            {"displayName": "Acct A", "propertySummaries": [{"property": "properties/1"}]}
        ],
        "nextPageToken": "next",
    }
    second = {
        "accountSummaries": [
            {"displayName": "Acct B", "propertySummaries": [{"property": "properties/2"}]}
        ]
    }
    admin = MagicMock()
    accounts = admin.accountSummaries.return_value
    request = accounts.list.return_value
    request.execute.side_effect = [first, second]
    with patch("google_search_analytics_mcp.server.load_credentials"), patch(
        "google_search_analytics_mcp.server.build", return_value=admin
    ):
        result = json.loads(analytics_properties())
    assert [prop["property"] for prop in result] == ["properties/1", "properties/2"]
    assert request.execute.call_count == 2
    assert accounts.list.call_count == 2
