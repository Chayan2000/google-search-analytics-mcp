# Google Search Console + GA4 MCP server

Lets your AI tool read your Google Search Console and Google Analytics 4 (GA4)
data. It works with Claude, Codex, Hermes, Antigravity, Gemini CLI and other
tools that support local MCP servers.

- **Read-only:** it can't change anything in Search Console or Analytics.
- **Local:** it runs on your computer. Your Google sign-in is stored in the
  operating system's password store (Windows Credential Manager on Windows), not
  in a file.
- **Your own Google Cloud app:** there's no hosted sign-in service, so you create
  your own free OAuth client (step 2).

The data your AI tool reads is sent to that tool's AI provider, like anything
else in your chat.

> Using it with [seo-pilot](https://github.com/Chayan2000/hermes-seo-bot-team)?
> Do steps 1 and 2 here, then run seo-pilot's installer. It does step 3 for you.

## Setup

### 1. Install

You need [Python](https://www.python.org/downloads/) 3.12 or later. On macOS and
Linux, type `python3` instead of `python`.

```sh
python -m pip install https://github.com/Chayan2000/google-search-analytics-mcp/archive/refs/heads/main.zip
```

### 2. Create your Google OAuth file

1. In the [Google Cloud console](https://console.cloud.google.com/), create a
   project.
2. Turn on these APIs: **Google Search Console API**, **Google Analytics Data
   API** and **Google Analytics Admin API**.
3. Set up the OAuth consent screen. If the app is in testing mode, add your own
   Google address as a test user.
4. Create an **OAuth client ID** of type **Desktop app** and download its JSON
   file.

Keep that file private. Never share it or commit it to Git.

### 3. Add it to your AI tool

**Claude Desktop, Codex or Hermes** (use `claude`, `codex`, `hermes` or `all`):

```sh
python -m google_search_analytics_mcp.installer setup --client claude --oauth-client-file "/path/to/client_secret.json"
```

A matching entry is left alone. A different entry with the same name is reported,
not overwritten. For Claude Desktop, `--replace` backs up the old entry and
replaces it; for Codex and Hermes, remove the old entry in the tool first.

**Claude Code:**

```sh
claude mcp add --scope user google_search_analytics -e GOOGLE_OAUTH_CLIENT_FILE=/path/to/client_secret.json -- python -m google_search_analytics_mcp.server
```

**Other tools:** add this to the tool's MCP settings:

```json
{
  "mcpServers": {
    "google-search-analytics": {
      "command": "python",
      "args": ["-m", "google_search_analytics_mcp.server"],
      "env": { "GOOGLE_OAUTH_CLIENT_FILE": "/path/to/client_secret.json" }
    }
  }
}
```

If the tool can't start the server, replace `python` with the full path to the
Python you used in step 1.

### 4. Sign in

Restart your AI tool and ask it to connect Google. A browser opens for you to
approve read-only access. Other tools on the same computer account then share
that sign-in.

## Use it

Ask in plain language:

- "List my Search Console sites and GA4 properties."
- "For `https://example.com/`, show clicks, impressions, CTR and position by
  query for 1 to 30 November 2026."
- "For GA4 property `123456789`, report sessions and users by date for the last
  30 days."

## Tools

| Tool | What it does |
|---|---|
| `google_connect` | Signs in if needed, then lists your sites and GA4 properties |
| `search_console_sites` | Lists the Search Console sites you can access |
| `search_console_query` | Clicks, impressions, CTR and position, by `query`, `page`, `country`, `device`, `searchAppearance` or `date`. Up to 1,000 rows; the end date must be before today |
| `analytics_properties` | Lists the GA4 properties you can access |
| `analytics_report` | Runs a GA4 report. By default: sessions, users and page views by date. Up to 10,000 rows |
| `list_google_accounts` | Shows whether the default account is connected. It doesn't list extra accounts |
| `google_disconnect` | Deletes the saved sign-in from this computer |

### More than one Google account

Every tool except `list_google_accounts` takes an optional `account_id`, a short
name you choose, such as `client-a`. Each name has its own sign-in. Leave it out
to use the default account.

To open sign-in in a particular Chrome profile, set
`GOOGLE_OAUTH_CHROME_PROFILE_CLIENT_A` (your name in capitals, with `-` as `_`)
to the profile's folder name, such as `Profile 3`. You can find it at
`chrome://version`.

## If something goes wrong

| Problem | Fix |
|---|---|
| "Google API request failed; details were suppressed" | The server hides error details to protect your sign-in. Check that the JSON file path is right, all three APIs are on, and your account can access the site or property. |
| Google says access is blocked | Add your Google address as a test user on the OAuth consent screen. |
| You have to sign in again every week | Google ends sign-ins after 7 days while an OAuth app is in testing mode. |
| The tools don't appear | Restart the AI tool, and check it uses the same Python as step 1. |

## Remove access

Ask your AI tool to run `google_disconnect`, then remove the app in your
[Google Account's connections](https://myaccount.google.com/connections).

## Development

```sh
git clone https://github.com/Chayan2000/google-search-analytics-mcp.git
cd google-search-analytics-mcp
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check .
```

[docs/architecture.md](docs/architecture.md) covers the design, and a possible
hosted version that wouldn't need your own OAuth file. That version isn't built.

## License

[MIT](LICENSE)
