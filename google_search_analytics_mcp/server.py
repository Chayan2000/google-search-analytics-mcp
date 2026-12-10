from __future__ import annotations

from datetime import date

from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import DateRange, Dimension, Metric, RunReportRequest
from googleapiclient.discovery import build
from mcp.server.fastmcp import FastMCP

from .google_api import (
    disconnect_google,
    ensure_limit,
    json_result,
    list_connected_accounts,
    load_credentials,
    parse_date,
    redact_google_error,
)

mcp = FastMCP("google-search-analytics")


@mcp.tool()
def google_connect(account_id: str | None = None) -> str:
    """Connect Google and automatically list accessible Search Console sites and GA4 properties.
    
    Optional account_id selects which Google account to use. Omit for the default account.
    """
    try:
        creds = load_credentials(account_id)
        sites_response = build(
            "searchconsole", "v1", credentials=creds, cache_discovery=False
        ).sites().list().execute()
        admin = build("analyticsadmin", "v1beta", credentials=creds, cache_discovery=False)
        accounts = admin.accountSummaries()
        response = accounts.list().execute()
        properties = []
        seen_tokens = set()
        for page_number in range(100):
            for account in response.get("accountSummaries", []):
                for prop in account.get("propertySummaries", []):
                    properties.append({"account": account.get("displayName"), **prop})
            token = response.get("nextPageToken")
            if not token:
                break
            if token in seen_tokens:
                raise RuntimeError("GA4 property listing returned a repeated pagination token")
            seen_tokens.add(token)
            response = accounts.list(pageToken=token).execute()
        else:
            raise RuntimeError("GA4 property listing exceeded the 100-page safety limit")
        return json_result({
            "connected": True,
            "account_id": account_id or "default",
            "search_console_sites": sites_response.get("siteEntry", []),
            "analytics_properties": properties,
        })
    except ValueError as exc:
        return f"Google connection error: {exc}"
    except Exception as exc:  # noqa: BLE001 - suppress provider and auth exception details
        return f"Google connection error: {redact_google_error(exc)}"


@mcp.tool()
def list_google_accounts() -> str:
    """List all connected Google accounts with saved credentials."""
    try:
        accounts = list_connected_accounts()
        return json_result({"accounts": accounts})
    except Exception as exc:
        return f"Error listing accounts: {redact_google_error(exc)}"


@mcp.tool()
def google_disconnect(account_id: str | None = None) -> str:
    """Delete this connector's locally saved Google credentials from Windows Credential Manager.
    
    Optional account_id specifies which account to disconnect. Omit for the default account.
    """
    return disconnect_google(account_id)


def _search_console(account_id: str | None = None):
    creds = load_credentials(account_id)
    return build("searchconsole", "v1", credentials=creds, cache_discovery=False)


@mcp.tool()
def search_console_sites(account_id: str | None = None) -> str:
    """List Search Console sites the connected Google account can access.
    
    Optional account_id selects which Google account to use. Omit for the default account.
    """
    try:
        response = _search_console(account_id).sites().list().execute()
        return json_result(response.get("siteEntry", []))
    except ValueError as exc:
        return f"Search Console error: {exc}"
    except Exception as exc:  # noqa: BLE001 - suppress provider and auth exception details
        return f"Search Console error: {redact_google_error(exc)}"


@mcp.tool()
def search_console_query(
    site_url: str,
    start_date: str,
    end_date: str,
    dimensions: list[str] | None = None,
    row_limit: int = 100,
    account_id: str | None = None,
) -> str:
    """Query Search Console clicks, impressions, CTR and position by optional dimensions.

    Dimensions can include query, page, country, device, searchAppearance, date.
    Dates must be YYYY-MM-DD; maximum row_limit is 1000.
    
    Optional account_id selects which Google account to use. Omit for the default account.
    """
    try:
        start = parse_date(start_date, "start_date")
        end = parse_date(end_date, "end_date")
        if start > end or end >= date.today().isoformat():
            raise ValueError("Date range must be ordered and end before today")
        row_limit = ensure_limit(row_limit)
        allowed = {"query", "page", "country", "device", "searchAppearance", "date"}
        dims = dimensions or []
        if len(dims) > 6 or len(dims) != len(set(dims)) or any(item not in allowed for item in dims):
            raise ValueError(f"dimensions must be unique and chosen from {sorted(allowed)}")
        request = {"startDate": start, "endDate": end, "rowLimit": row_limit}
        if dims:
            request["dimensions"] = dims
        response = (
            _search_console(account_id).searchanalytics().query(siteUrl=site_url, body=request).execute()
        )
        return json_result(response.get("rows", []))
    except ValueError as exc:
        return f"Search Console error: {exc}"
    except Exception as exc:  # noqa: BLE001 - suppress provider and auth exception details
        return f"Search Console error: {redact_google_error(exc)}"


@mcp.tool()
def analytics_properties(account_id: str | None = None) -> str:
    """List GA4 properties visible to the connected Google account.
    
    Optional account_id selects which Google account to use. Omit for the default account.
    """
    try:
        creds = load_credentials(account_id)
        admin = build("analyticsadmin", "v1beta", credentials=creds, cache_discovery=False)
        accounts = admin.accountSummaries()
        list_request = accounts.list()
        response = list_request.execute()
        properties = []
        seen_tokens = set()
        pages = 0
        while True:
            pages += 1
            if pages > 100:
                raise RuntimeError("GA4 property listing exceeded the 100-page safety limit")
            for account in response.get("accountSummaries", []):
                for prop in account.get("propertySummaries", []):
                    properties.append({"account": account.get("displayName"), **prop})
            token = response.get("nextPageToken")
            if not token:
                break
            if token in seen_tokens:
                raise RuntimeError("GA4 property listing returned a repeated pagination token")
            seen_tokens.add(token)
            response = accounts.list(pageToken=token).execute()
        return json_result(properties)
    except Exception as exc:  # noqa: BLE001 - suppress provider and auth exception details
        return f"Analytics Admin error: {redact_google_error(exc)}"


@mcp.tool()
def analytics_report(
    property_id: str,
    start_date: str,
    end_date: str,
    dimensions: list[str] | None = None,
    metrics: list[str] | None = None,
    limit: int = 100,
    account_id: str | None = None,
) -> str:
    """Run a GA4 report; property_id accepts a numeric ID or properties/ID.
    
    Optional account_id selects which Google account to use. Omit for the default account.
    """
    try:
        start = parse_date(start_date, "start_date")
        end = parse_date(end_date, "end_date")
        if start > end:
            raise ValueError("start_date must not be after end_date")
        limit = ensure_limit(limit, 10000)
        prop = property_id.removeprefix("properties/")
        if not prop.isdigit():
            raise ValueError("property_id must be numeric or properties/<numeric ID>")
        dims = dimensions or ["date"]
        mets = metrics or ["sessions", "totalUsers", "screenPageViews"]
        if not 1 <= len(dims) <= 9 or not 1 <= len(mets) <= 10:
            raise ValueError("Provide 1-9 dimensions and 1-10 metrics")
        client = BetaAnalyticsDataClient(credentials=load_credentials(account_id))
        result = client.run_report(
            RunReportRequest(
                property=f"properties/{prop}",
                date_ranges=[DateRange(start_date=start, end_date=end)],
                dimensions=[Dimension(name=name) for name in dims],
                metrics=[Metric(name=name) for name in mets],
                limit=limit,
            )
        )
        return json_result({
            "dimension_headers": [h.name for h in result.dimension_headers],
            "metric_headers": [h.name for h in result.metric_headers],
            "rows": [
                {"dimensions": [v.value for v in row.dimension_values],
                 "metrics": [v.value for v in row.metric_values]}
                for row in result.rows
            ],
            "row_count": result.row_count,
        })
    except ValueError as exc:
        return f"Analytics Data API error: {exc}"
    except Exception as exc:  # noqa: BLE001 - suppress provider and auth exception details
        return f"Analytics Data API error: {redact_google_error(exc)}"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
