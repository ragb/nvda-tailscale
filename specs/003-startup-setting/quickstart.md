# Quickstart: Validating the Startup Option

Prerequisites: feature 001 working between two computers (see the 001 quickstart). Dev checks:
`uv run ruff check .`, `uv run pyright`, `uv run python -m unittest discover -s tests`, `uv run scons`.

## Scenario 1 — Startup option (Story 1)

1. NVDA menu → Preferences → Settings → "Remote over Tailscale". Check "Allow control over
   Tailscale when NVDA starts" and press OK. Allow control does not change now.
2. Restart NVDA. Report status: "Allowing control over Tailscale. Allowed automatically when
   NVDA starts."
3. From the other computer, connect. It works without touching this computer.

## Scenario 2 — Now only (Story 2)

1. Uncheck the option. Turn on Allow control from the Tools menu: "Allowing control over
   Tailscale until NVDA restarts".
2. Restart NVDA: Allow control is off and the menu item is unchecked.
3. With the option checked, turn Allow control off from the menu, then restart: it is on again.

## Scenario 3 — Update from 0.2.0 (Story 3)

1. With 0.2.0 installed and Allow control on, install the new version and restart NVDA.
2. Allow control is on, and the Settings option is checked. Restart again: still on.
3. Repeat with Allow control off in 0.2.0: off after update, option unchecked.

## Scenario 4 — Startup without Tailscale or Remote Access

With the option checked, quit Tailscale (or turn off NVDA Remote Access) and restart NVDA. No
dialog appears; the status command explains that Allow control is waiting. Start Tailscale: it
starts allowing control within a few seconds.
