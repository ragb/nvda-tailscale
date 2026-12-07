# Quickstart: Validating Set Up Tailnet Policy

## Prerequisites

- Feature 001 is installed on two Windows computers, as in the 001 quickstart.
- A tailnet where you are Owner, Admin or Network admin, used for Story 2. Use a test tailnet
  or back up the policy first: the admin console's policy editor keeps a history.
- Dev checks: `uv run ruff check .`, `uv run pyright`,
  `uv run python -m unittest discover -s tests`, `uv run scons`.

## Scenario 0 — Spike S1 (read-only; release gate for Story 2)

1. Make sure your policy file contains at least one `//` comment.
2. Create an API access token with a 1-day expiry at
   `https://console.tailscale.com/admin/settings/keys`.
3. In a terminal on your own machine, run the command below. Never paste the token into chat
   or a file.

```text
curl -s -D - -H "Authorization: Bearer <token>" -H "Accept: application/hujson" https://api.tailscale.com/api/v2/tailnet/-/acl
```

**Pass**: the headers include `ETag`, and the body shows your comments exactly as in the admin
console. Record the result in research.md S1, then revoke the token.

## Scenario 1 — Own computers, copy-paste (Story 1)

1. Tools → Remote over Tailscale → Set up tailnet policy. Choose "I control my own computers"
   and leave "ask" unchecked. Press OK.
2. You should hear "Your own computers can control each other without asking."
3. Press **Show rule text** and read the rule in browse mode. Close it.
4. Press **Copy and open policy editor**. Paste the rule into `grants` as instructed and save.
5. On computer B, check Allow control over Tailscale. On computer A, open Connect to a Tailscale
   computer: B is listed and connects without a prompt.

## Scenario 2 — Helpers with confirmation (Story 1)

Choose "Helpers…", pick or type a helper and a person helped, and check "ask". The clipboard
text lists the helpers in `src`, the person in `dst`, and `"confirm": true`. When applied, the
helper connecting to the person's computer triggers the Allow/Deny prompt there.

## Scenario 3 — Apply it for me (Story 2)

1. Repeat Scenario 1, but press **Apply it for me...** and paste a fresh token.
2. Expect to hear "Reading your tailnet policy…", then the confirmation question. Answer Yes.
3. Expect "Policy updated". In the admin console, the new rule is at the end of `grants`, and
   every comment and other rule is unchanged.
4. Run it again. Expect "Your policy already allows this. Nothing was changed."
5. Check that the token appears nowhere: search the NVDA log (NVDA+F1), `%APPDATA%\nvda\nvda.ini`
   and the clipboard for `tskey-api`. Expect no matches.

## Scenario 4 — Failure paths (Story 2)

- A token mistyped by one character gives "The token was not accepted", with Copy rule instead.
- A token from an IT admin user gives "needs the Owner, Admin or Network admin role".
- Turn on "Prevent edits in the admin console" (Policy file management) and expect "managed
  outside the admin console". Turn it off afterwards.
- For a conflict: start the apply, edit and save the policy in the browser before answering
  the confirmation, then answer Yes. Expect "Someone changed the policy just now. Nothing was
  overwritten."
- For the token prompt: type `hello` and expect "That does not look like an API access token".

## Scenario 5 — Tailscale not running (FR-016)

Stop Tailscale and open Set up tailnet policy. The people lists are empty, but typed emails
work and the copy-paste path still produces a rule.
