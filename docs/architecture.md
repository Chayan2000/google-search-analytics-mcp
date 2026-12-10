# Universal connector architecture

## Goal

Provide one Google Search Console + GA4 connector for Claude, Hermes, Codex, and other MCP-compatible clients. Public users should sign in with Google and discover the sites/properties their account can access. They should not create their own Google Cloud project, OAuth client, MCP server, or API credentials.

## Stage 1: private, local-first MCP (implemented)

- One Python MCP server exposes the same read-only tools over stdio.
- `google-search-analytics-mcp setup --client claude|hermes|codex|all` registers that server with the chosen local AI client.
- For personal use, the user supplies a local OAuth Desktop client file; tokens stay in that OS user's keyring. This setup still requires the user to create/configure an OAuth client in their own Google Cloud project, so it is not the zero-setup public product.
- First use performs Google consent and discovers all accessible Search Console sites and GA4 properties.
- Local keyring storage is single-machine/single-OS-user. It must never be used by a hosted multi-user server.

## Stage 2: public, hosted click-to-connect MCP (not implemented)

Publish one HTTPS Streamable HTTP MCP endpoint. Each AI client connects to that endpoint using its own MCP OAuth flow. The MCP server must advertise an authorization server using Protected Resource Metadata; the client and authorization service follow the supported OAuth discovery and PKCE requirements.[1] A publisher-operated authorization service handles MCP authorization and keeps it distinct from Google API authorization:

1. The client connects to the MCP resource endpoint and follows its OAuth 2.1 authorization challenge and metadata discovery.[1]
2. The user authorizes the publisher-operated service and is redirected to Google for only the least-privilege, read-only Search Console and Analytics API scopes. The service never asks for a Gmail password or Gmail data access.
3. The Google callback must use a fixed, registered HTTPS URI and validate one-time state.[2] If OpenID Connect is used to establish identity, verify the ID token signature, issuer, audience, expiry, nonce, and stable `sub` claim rather than relying on email as the account key.[4] Never accept caller-supplied redirect URIs.
4. The authorization service issues a short-lived, audience-bound MCP access token for that client and user.[1] The MCP server validates it on every call and resolves only that user's Google credentials.
5. `google_connect` lists that user's accessible sites/properties. Reports use the selected site/property. Disconnect deletes the user's stored grant and session and supports Google grant revocation.[2]

Do not pass a user's Google refresh token to an AI client, expose it in tool output, or use one shared Google grant for all users. Use encrypted server-side token storage with key rotation, per-user isolation, short-lived MCP tokens, rate limits, audit-safe logging, deletion/revocation, and a privacy policy.[2][3] Protect browser sessions with secure, HttpOnly, SameSite cookies and CSRF controls; restrict authorization endpoint origins. Do not log authorization codes, tokens, or OAuth client secrets.

## Release gates

- A publisher-controlled OAuth project/client, stable HTTPS domain, and registered callback URLs; Google requires redirect URIs to match registered values, and the public app needs a verified owned domain and privacy-policy disclosures.[2][3]
- Google OAuth consent configuration and production verification for the exact requested scopes, if required by current Google rules. Confirm scope classification and exemptions in the publisher's Cloud project; sensitive/restricted scopes can trigger additional review requirements.[3]
- Hosting, secrets management/KMS, and a database with a documented retention/deletion policy.
- Integration tests for OAuth state/PKCE, callback URI validation, MCP client registration, token expiry/revocation, and cross-user isolation.
- Separate tests for remote MCP clients, including Claude, Hermes, and Codex. Their setup flows differ even though they consume the same MCP tools.
- A release-artifact scan confirming that no personal OAuth JSON, secrets, or user tokens are packaged.

The current private OAuth client and its secret are for development only. They must not be shipped. End users of the hosted product will use the publisher's verified OAuth app; users should only see Google's normal consent screen.

## Sources

[1] https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization — Model Context Protocol, Authorization (page updated 2026-11-09)
[2] https://developers.google.com/identity/protocols/oauth2/web-server — Google for Developers, OAuth 2.0 for Web Server Applications (page updated 2026-11-19)
[3] https://support.google.com/cloud/answer/13464321?hl=en — Google Cloud Help, Verification requirements (undated; retrieved 2026-12-03)
[4] https://developers.google.com/identity/openid-connect/openid-connect — Google for Developers, OpenID Connect (page updated 2026-11-19)
