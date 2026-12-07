# UI Contract: Add-on items in NVDA's Remote menu

## NVDA menu → Tools → Remote Access (while Remote Access is on)

```text
Connect... / Disconnect          (NVDA)
Mute remote                      (NVDA)
Send clipboard                   (NVDA)
Copy link                        (NVDA)
Send control+alt+delete          (NVDA)
---------------------------------
Tailscale                        &T  submenu:
    Connect to a Tailscale computer...   &C  opens the computer list
    Allow control over Tailscale         &A  checkable; checked while control is allowed now
    Set up tailnet policy...             &P  opens policy setup
    Remote over Tailscale help           &H  opens the add-on help
```

Each item keeps its translator comment. The add-on adds nothing to Tools itself.

## Remote Access off

No add-on menu items. Gestures (Input gestures → Remote over Tailscale) still work:

- Allow control: "NVDA Remote Access is turned off. Turn it on?" (Yes turns it on; the items
  then appear in the Remote menu).
- Report status: reports as before.

## Help (readme.md)

- "Use" names the menu as "Tools → Remote Access" and says the items appear only while Remote
  Access is on.
- New short section "Why not NVDA's own Connect?" (FR-013).
