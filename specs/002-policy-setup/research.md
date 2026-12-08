# Research: Set Up Tailnet Policy

These are pre-plan findings about the Tailscale admin API, verified against the official OpenAPI spec
(`https://api.tailscale.com/api/v2?outputOpenapiSchema=true`, rendered at tailscale.com/api) and
the tailscale.com docs, December 2026. Items marked UNCONFIRMED must be checked with a real
tailnet (the spike) before they are relied on.

## T1. Endpoints and auth

- Base URL: `https://api.tailscale.com/api/v2`. The policy is read with
  `GET /tailnet/-/acl` and saved with `POST /tailnet/-/acl`. Here `-` means the token's default
  tailnet, so no tailnet name is needed.
- Auth: `Authorization: Bearer tskey-api-…`. Basic auth with the token as the username also
  works.

## T2. Commented-policy round trip and concurrent edits (FR-011, FR-012)

- `GET` with `Accept: application/hujson` (or with no Accept header) returns the raw HuJSON
  text and an `ETag` header.
- `POST` with `Content-Type: application/hujson` and `If-Match: <etag>` saves only if the policy
  is unchanged. On a mismatch it returns **412**
  `{"message":"precondition failed, invalid old hash"}`.
- Other POST errors: 400 (validation or test failure), 403 (forbidden), 404 (tailnet not found),
  500. 429 means too many requests. Errors are JSON in the form `{"message": …}`.
- UNCONFIRMED: that comments are preserved byte-for-byte on GET. The spec's example includes
  comments, so it is likely. **Spike required.**

## T3. Validation (FR-010)

- `POST /tailnet/-/acl/validate` with a HuJSON object body validates the proposed policy and its
  tests, and changes nothing.
- It returns **200 even on failure**. An empty `{}` means it passed. Failures look like
  `{"message":"test(s) failed","data":[{"errors":[…]}]}`. Warnings look like
  `"warning(s) found"`. Treat any non-empty `message` as a failure, except when it only reports
  warnings.
- `POST /acl` validates again and returns 400 on failure.
- UNCONFIRMED: whether errors include line numbers.

## T4. Who can do it (FR-013)

- API access tokens: created at Settings → Keys by Owner, Admin, IT admin or Network admin.
  They expire after 1–90 days and have the same permissions as their owner.
- **Writing the policy requires Owner, Admin or Network admin. An IT admin can create a token
  that cannot save the policy** (tailscale.com/docs/reference/user-roles). The add-on must
  explain this on a 403.
- There is no documented way to know whether the user is an admin before they give a token.

## T5. Externally managed policy (GitOps)

- The tailnet setting "Prevent edits in the admin console" is exposed by the API as
  `aclsExternallyManagedOn` (bool), with `aclsExternalLink` (URL), via
  `GET /tailnet/-/settings`.
- The docs describe it as console-only. Whether it blocks API saves is UNCONFIRMED. Either
  way, the next GitOps sync would overwrite an API edit.
- **Decision (pending plan)**: read the settings first. If externally managed, do not write.
  Explain that the policy is managed elsewhere, show `aclsExternalLink` if present, and offer the
  copy-paste path.
- Code-comment locks were deprecated on 2025-06-03 and are no longer effective.

## T6. Admin console URLs

- Access controls (policy editor): `https://console.tailscale.com/admin/acls`. The visual editor
  is at `/admin/acls/visual`. The JSON editor tab is `/admin/acls/file` (confirmed by the user in the browser, 2026-12-07); the add-on opens it directly.
- Keys (API tokens): `https://console.tailscale.com/admin/settings/keys`.
- Policy file management: `https://console.tailscale.com/admin/settings/policy-file-management`.
- login.tailscale.com links still appear in the API spec. Whether they redirect is UNCONFIRMED;
  prefer console.tailscale.com.

## T7. Limits

- No documented rate or size limits for the policy endpoints beyond the generic 429.

## N1. NVDA GUI helpers (Constitution 1.2.0)

All helpers were verified at `release-2026.1` and `release-2026.3.1` in nvaccess/nvda.

| Need | NVDA helper | Source |
|------|-------------|--------|
| Question dialog with OK/Cancel, single instance, help id | `gui.settingsDialogs.SettingsDialog` (`makeSettings`, `postInit`, `onOk`) | `gui/settingsDialogs.py` `class SettingsDialog`, `__init__` at L207 (2026.3.1) |
| Labelled controls (choice, text, checkbox) | `gui.guiHelper.BoxSizerHelper.addLabeledControl` | `gui/guiHelper.py` L417 |
| Multi-select people/tags | `gui.nvdaControls.CustomCheckListBox` (fixes check-state accessibility) | `gui/nvdaControls.py` L156 |
| Buttons row | `gui.guiHelper.ButtonHelper`, `addDialogDismissButtons` | `gui/guiHelper.py` L95, L443 |
| Read the generated rule line by line, with a Copy button | `ui.browseableMessage(text, title, closeButton=True, copyButton=True)` | `ui.py` `browseableMessage` |
| Copy to clipboard | `api.copyToClip(text, notify=True)` | `api.py` L399 |
| Confirmations, results, errors | `gui.message.MessageDialog` (`ask`, `confirm`, custom `Button`s) | `gui/message.py` |
| Show a dialog from a script | `gui.runScriptModalDialog`, `mainFrame.prePopup`/`postPopup` | `gui/__init__.py` |
| Run blocking work off the GUI thread and return | `gui.guiHelper.wxCallOnMain` / `alwaysCallAfter` | `gui/guiHelper.py` L486, L529 |

- **Decision**: there is no NVDA wizard helper. The questions are one `SettingsDialog` in which
  the helper-only controls are hidden until "helpers" is chosen (spec FR-002). The result is a
  `MessageDialog` with action buttons. The token prompt is a small `SettingsDialog` using
  `addLabeledControl(wx.TextCtrl, style=wx.TE_PASSWORD)`. No custom wx widgets are needed.
- **Alternative rejected**: a sequence of separate `MessageDialog`s, one per question. It cannot
  hold the multi-select lists, and it makes going back impossible.

## N2. HTTP and TLS

- **Decision**: use stdlib `urllib.request` with an `ssl.create_default_context()`. On Windows,
  Python loads the system certificate store, so no third-party packages are needed
  (Constitution, Technical Constraints). One request per call, with a 15 s timeout.
- The token travels only in the `Authorization` header. Errors and logs never include request
  headers (FR-008).

## N3. Editing commented policy text (FR-011)

- **Decision**: an NVDA-free `hujson.py` with a small tokenizer that understands strings, `//`
  and `/* */` comments, and trailing commas. It does two jobs:
  1. `toJSON(text)`: strip comments and trailing commas, then `json.loads`, used to detect
     equivalent existing grants (FR-009).
  2. `insertGrants(text, grantsText)`: find the top-level object's `"grants"` key outside
     comments and strings, and insert the new elements just before the array's closing `]`,
     adding a separating comma only if the last element lacks one. If there is no `grants` key,
     insert `"grants": [ … ],` right after the top-level `{`.

  Every byte outside the insertion point is unchanged, which the unit tests verify (SC-003).
- **Alternative rejected**: parse and re-serialise the whole policy, which loses comments and
  formatting.
- Inserted text uses tab indentation and starts with a comment line
  `// Added by Remote over Tailscale (NVDA add-on)`.

## S1. Spike (user-run, needs an admin token): does reading the policy keep comments?

The remaining UNCONFIRMED item for FR-011 is whether reading returns the stored comments
byte-for-byte. It is covered by quickstart Scenario 0, which only reads. A user with comments in their policy
confirms that they appear in the response. **Release gate**: Story 2 must not be released until
Scenario 0 passes. Story 1 does not depend on it (Constitution III).

There is one runtime safeguard. The save response returns the saved policy, and the add-on
checks that it equals the text it sent, ignoring line-ending differences. If not, it warns the
user to review the policy in the admin console.

**Result**: passed. The user reported on 2026-12-08 that the manual checks (quickstart
Scenarios 0–5) were all good.
