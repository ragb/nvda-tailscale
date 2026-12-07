# Contract: User Interface (Set Up Tailnet Policy)

Every dialog uses NVDA's helpers (Constitution 1.2.0; [research.md](../research.md) N1). All
strings are translatable.

## Entry points

- The Tools → Remote over Tailscale submenu gets a new item, **Set up tailnet policy...**.
- A "Set up policy" button in feature 001's guidance dialog for "No computers are shared with
  you" and for refusal `not_permitted`.

## 1. Questions dialog: `SettingsDialog` subclass, title "Set up tailnet policy"

Built with `BoxSizerHelper.addLabeledControl`:

| Control | Type | Shown when |
|---------|------|-----------|
| "Who should be able to control computers?" | `wx.Choice`: "I control my own computers" / "Helpers control other people's computers" | always |
| "&Helpers" | `nvdaControls.CustomCheckListBox` of tailnet people and tags | scope = helpers |
| "Add helper by &email or tag" | `wx.TextCtrl` + "&Add" button (`associateElements`) | scope = helpers |
| "People &helped" | `CustomCheckListBox` | scope = helpers |
| "Add person by e&mail or tag" | `wx.TextCtrl` + "A&dd" button | scope = helpers |
| "&Ask the person at the controlled computer to accept each session" | `wx.CheckBox` | always; default per data-model AccessPlan.confirm |
| "Also list computers while they are &offline" | `wx.CheckBox` | always |

- People and tags come from the local Tailscale status (users and peer tags). If Tailscale is
  not running, the lists are empty and only typed entries are possible (FR-016).
- On OK, validation per data-model AccessPlan. On an error, the problem is announced and focus
  moves to the offending control. The dialog stays open.

## 2. Result dialog: `MessageDialog`

The message is the spoken summary, for example: "Your own computers can control each other
without asking." or "Dad and you can control Mum's computers. Mum will be asked to accept each
time."

| Button | Action |
|--------|--------|
| **Copy and open policy editor** (default) | `api.copyToClip(text)`, opens `https://console.tailscale.com/admin/acls/file` (JSON editor), then speaks the paste instructions |
| **Show rule text** | `ui.browseableMessage(text, title, closeButton=True, copyButton=True)` (does not close the result dialog) |
| **Apply it for me...** | opens the token dialog |
| **Close** | fallback action |

Paste instructions (spoken and shown): "The rule is on the clipboard. In the policy file editor, find the line that says "grants", go to the end of that list, before the
closing bracket, paste, then press Save. If there is no grants section, see the add-on help."

## 3. Token dialog: `SettingsDialog` subclass, title "Apply policy with an API token"

- An explanatory text says that the token is used once and not saved, and that the Owner, Admin
  or Network admin role is needed.
- "API access &token": `addLabeledControl(wx.TextCtrl, style=wx.TE_PASSWORD)`.
- "&How do I get a token?" button: opens `https://console.tailscale.com/admin/settings/keys` and
  speaks the steps: "Generate access token, give it a description, choose 1 day, generate, copy
  the token, come back and paste it here."
- On OK: if the text does not start with `tskey-api-`, say "That does not look like an API access
  token" and stay open (Story 3, scenario 2). Otherwise the dialog closes, the apply flow runs on a
  worker thread, and "Reading your tailnet policy…" is spoken.

## 4. Confirmation: `MessageDialog.ask` (Yes/No)

"This will add {n} rule(s) to your tailnet policy: {summary}. Everything else in the policy stays
as it is. Apply now?"

## 5. Outcome messages: `MessageDialog`, with a "Copy rule instead" button where noted

| Outcome | Message (gist) | Copy-rule button |
|---------|----------------|------------------|
| applied | Policy updated. Computers allowed by it can now use Remote over Tailscale. | – |
| applied, but the response differs from what was sent | Policy updated, but Tailscale changed its formatting. Please review it in the admin console. | – |
| alreadyPresent | Your policy already allows this. Nothing was changed. | – |
| cancelled | Nothing was changed. | – |
| externallyManaged | Your tailnet policy is managed outside the admin console{ at link}. Add the rule there instead. | yes |
| invalidToken | The token was not accepted. It may be mistyped or expired. | yes |
| forbidden | This token cannot change the policy. It needs the Owner, Admin or Network admin role. | yes |
| conflict | Someone changed the policy just now. Nothing was overwritten. Try again? (Yes re-runs from reading) | yes |
| validationFailed | Tailscale rejected the change: {message}. Nothing was saved. | yes |
| tailnetNotFound / rateLimited / serverError | Tailscale could not complete the request ({detail}). Nothing was saved. | yes |
| networkError | Could not reach Tailscale. Nothing was saved. | yes |
| unknownResult | The connection was lost while saving, so the result is unknown. Check the policy in the admin console. | yes |
