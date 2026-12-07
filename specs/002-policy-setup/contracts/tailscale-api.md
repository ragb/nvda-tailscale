# Contract: Tailscale Admin API Usage

This is the add-on's client side, based on [research.md](../research.md) T1–T6.

All requests:
- go to `https://api.tailscale.com/api/v2`;
- use the default certificate verification and a 15 s timeout;
- send these headers: `Authorization: Bearer <token>` and `User-Agent: NVDA-RemoteOverTailscale/<version>`.

The user agent never includes user or tailnet details.

| Step | Request | Success | Failure handling |
|------|---------|---------|------------------|
| 1. Settings | `GET /tailnet/-/settings` | 200 JSON; read `aclsExternallyManagedOn`, `aclsExternalLink` | 401 → invalidToken; 403 → forbidden; other → see table below |
| 2. Read policy | `GET /tailnet/-/acl`, `Accept: application/hujson` | 200, body = HuJSON text, header `ETag` | as above; a missing ETag → serverError (no safe save is possible) |
| 3. Validate | `POST /tailnet/-/acl/validate`, `Content-Type: application/hujson`, body = new text | 200 with `{}`, or only a `"warning(s) found"` message | 200 with another `message` → validationFailed (detail = `message` plus the first `data[].errors`) |
| 4. Save | `POST /tailnet/-/acl`, `Content-Type: application/hujson`, `Accept: application/hujson`, `If-Match: <etag>` | 200, body = saved HuJSON | 412 → conflict; 400 → validationFailed |

Common status mapping: 401 → invalidToken; 403 → forbidden; 404 → tailnetNotFound; 429 →
rateLimited; 5xx → serverError; connection or timeout errors → networkError. A timeout or reset
**during step 4** → unknownResult.

Secrets rule (FR-008): exceptions raised by the client carry the status code and the response
`message` only, never request headers or the token. Logging uses that same sanitised text.
