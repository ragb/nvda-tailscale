# Quickstart: validating the Remote menu items

Prerequisites: add-on built (`uv run scons`) and installed; Tailscale signed in; speech only.

## Automated

```text
uv run python -m unittest discover -s tests
uv run ruff check .
uv run pyright
```

## Scenario 1: items in the Remote menu (US1)

1. With Remote Access on, open NVDA menu → Tools.
2. Expect: no "Remote over Tailscale" submenu; "Remote Access" submenu present.
3. Open Remote Access. Expect NVDA's items, a separator, then a Tailscale submenu with Connect
   to a Tailscale computer…, Allow control over Tailscale (check state correct), Set up tailnet
   policy…, Remote over Tailscale help.
4. Connect to a computer from the list; reopen Tools → Remote Access; choose Disconnect.

## Scenario 2: Remote Access off and on (US2)

1. NVDA Settings → Remote Access: uncheck Enable Remote Access, press OK.
2. Expect: Tools has neither Remote Access nor any add-on item; NVDA log has no error.
3. Re-enable, press OK; open Tools → Remote Access. Expect the Tailscale submenu exactly once.
4. Repeat steps 1–3 five times (SC-002).

## Scenario 3: gestures with Remote Access off (US3)

1. Assign a key to Allow control (Input gestures → Remote over Tailscale).
2. Turn Remote Access off; press the key. Expect "NVDA Remote Access is turned off. Turn it
   on?"; answer Yes. Expect the items in Tools → Remote Access.
3. Press the Report status key with Remote Access off; expect a status report.

## Scenario 4: add-on disabled and NVDA exit

1. Disable the add-on in the Add-on Store and restart NVDA, or exit NVDA with Remote Access on.
2. Expect no errors in the log; after the restart the Remote menu has only NVDA's items.
