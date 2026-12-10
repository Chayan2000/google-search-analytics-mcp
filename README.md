# Google Search Console + GA4 MCP

One MCP tool package for Claude Desktop, Hermes, and Codex. It runs locally over stdio and provides the same read-only Google tools in each compatible client.

## Current status

This is a **private, local-first MVP**. It can install the same MCP server into Claude, Hermes, and Codex, then open Google's OAuth consent flow and discover sites/properties. The private build uses a local OAuth client JSON file and stores tokens in the operating system keyring. The Hermes MCP handshake was exercised in an isolated config; Claude and Codex setup behavior has unit-test coverage but was not verified in installed client applications here.

The **public, hosted “Connect Google” service is not implemented yet**. End users will not need their own Cloud project in that version, but it requires a publisher-owned OAuth app, a stable HTTPS domain/callback, production consent and any required Google verification, plus secure per-user token storage. Do not distribute or commit this private build's `client_secret.json` or tokens.

## Install locally

Use Python 3.12 or later and install this package in the Python environment that will launch the MCP server:

```sh
python -m pip install -e .
```

For development and tests:

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
```

Provide a local Google OAuth Desktop-client JSON file. In this private build, use the developer's authorized file; never put it in source control or a shared package. Then configure one client:

```sh
google-search-analytics-mcp setup --client claude --oauth-client-file "C:/path/to/client_secret.json"
google-search-analytics-mcp setup --client hermes --oauth-client-file "C:/path/to/client_secret.json"
google-search-analytics-mcp setup --client codex --oauth-client-file "C:/path/to/client_secret.json"
```

Or try all three:

```sh
google-search-analytics-mcp setup --client all --oauth-client-file "C:/path/to/client_secret.json"
```

The installer preserves other Claude MCP entries and refuses to overwrite a conflicting Claude entry unless `--replace` is passed; replacement first creates a `.bak` backup. Hermes and Codex are configured through their native MCP CLIs. For Hermes, setup confirms enabling all tools discovered from this connector. For Hermes and Codex, setup reads the exact named entry before acting: a matching entry is left unchanged, while a conflicting entry is reported and must be removed in the client before rerunning setup. The installer never replaces an existing Hermes/Codex entry automatically. If a client is not installed, install it and rerun setup for that client. Restart the selected AI client(s) after setup so they discover the tools.

For a source checkout, invoke the installer with the same Python environment used to install the package:

```sh
python -m google_search_analytics_mcp.installer setup --client claude --oauth-client-file "C:/path/to/client_secret.json"
```

## Sign in and use

On the first Google tool call, a browser opens for Google consent. Approve the read-only Search Console and Analytics access. The connector stores the OAuth grant in the OS keyring (Windows Credential Manager on Windows). Other configured clients running under the same OS account reuse that local grant.

Ask your AI client naturally, for example:

- “List my Search Console sites and GA4 properties.”
- “For `https://example.com/`, show clicks, impressions, CTR, and position by query for 2026-11-01 through 2026-11-30.”
- “For GA4 property `123456789`, report sessions, users, and page views by date for the last 30 days.”

## Tools

- `google_connect` — sign in if needed, then discover accessible Search Console sites and GA4 properties.
- `search_console_sites` — list accessible sites.
- `search_console_query` — read clicks, impressions, CTR, and position; dimensions: `query`, `page`, `country`, `device`, `searchAppearance`, `date`; maximum 1,000 rows. Search Console end dates must be before today.
- `analytics_properties` — list accessible GA4 properties.
- `analytics_report` — run a GA4 report. Defaults to the `date` dimension and `sessions`, `totalUsers`, and `screenPageViews` metrics.
- `google_disconnect` — remove this connector's local keyring credentials. To revoke Google's grant fully, also remove the app from Google Account security settings.

MCP clients may prefix tool names with the configured server name, for example `mcp_google_search_analytics_search_console_query`.

## Public one-click version: required next phase

To remove the OAuth JSON requirement for end users, ship a hosted Streamable HTTP MCP endpoint backed by the publisher's Google OAuth app. The hosted service must bind each Google grant to its own user/session, encrypt tokens at rest, isolate every request by user, minimize retention, support deletion/revocation, and never log OAuth codes or tokens. The local keyring implementation must remain local-only. The personal OAuth client and its secret are not suitable for distribution. See [the architecture and release gates](docs/architecture.md) for the proposed hosted flow.

