# Contract: User Interface

All strings are translatable (FR-020). Everything works with the keyboard and NVDA speech alone.

## Menu items

These items are added to NVDA's **Tools** menu as the submenu **Remote over Tailscale**. NVDA's
own Remote submenu is not modified (FR-017).

| Item | Behaviour |
|------|-----------|
| Connect to a Tailscale computer… | Opens the computer list dialog. Disabled while a Remote session is active. |
| Allow control over Tailscale (checkable) | Toggles allowing control for the current NVDA session only (changed by [003](../../003-startup-setting/contracts/ui.md); the startup choice is in NVDA's Settings). Announces "Allowing control over Tailscale" (plus "until NVDA restarts" when the startup option is off) or "No longer allowing control over Tailscale". |
| Tailscale Remote help | Opens the help page, which includes the policy example from [tailnet-policy.md](tailnet-policy.md) (FR-014). |

## Gestures (unassigned by default, category "Remote over Tailscale")

Only frequent actions get a gesture (user decision, 2026-12-07). Opening the computer list is
menu-only.

- Toggle "Allow control over Tailscale".
- Report Tailscale Remote status. Speaks the Tailscale state, whether this computer is allowing
  control, and the current peer if any.

## Computer list dialog

- Title: "Connect to a Tailscale computer".
- Controls: a list (one entry per ControllableComputer), Connect (default), Refresh, Help, Close.
- Entry text: `<displayName>, <online|offline>, <owner>`. Online entries come first.
- Updates while open: refreshed every 5 s. Changes are announced with `ui.message` without moving
  focus, for example "<name> is now online".
- Enter or Connect on an offline entry announces "<name> is offline" and stays in the dialog.
- If the list is empty, the list control is replaced by a read-only text describing the state
  (see below) and the Help button gets focus.

## Messages

| Situation | Spoken message (gist) | Offered action |
|-----------|----------------------|----------------|
| Tailscale not installed | Tailscale is required for Remote over Tailscale | Open download page |
| Not running / stopped | Tailscale is not running | Open the Tailscale app |
| Needs login / machine approval | Tailscale needs you to sign in (or: waiting for admin approval) | Open login URL |
| Key expired | This computer's Tailscale key has expired | Open the Tailscale app |
| In use by another Windows account | Tailscale is being used by another Windows account on this computer | none |
| NVDA Remote Access disabled | NVDA Remote Access is turned off | Turn it on (sets `remote.enabled` and starts NVDA's remote client the way the settings panel does) |
| No controllable computers | No computers are shared with you for NVDA Remote | Help |
| Connecting | Connecting to <name> | |
| Waiting for consent | Waiting for <name> to accept | |
| Connected | "Connecting to <name>" first, then NVDA's own "Connected" (spoken by NVDA's remote client, `client.py` `onConnectedAsLeader`); the add-on does not repeat it | |
| Refused `not_permitted` | You are not allowed to control <name> | Help |
| Refused `declined` / `timeout` | <name> declined (or: did not answer) | |
| Refused `busy` | <name> is already in a Remote session | |
| Unreachable | Could not reach <name>. It may not be allowing control over Tailscale | |
| Firewall block rule for nvda.exe found when hosting starts | Windows Firewall is blocking NVDA, so others cannot connect | Help (how an administrator removes the rule) |
| NVDA internals mismatch (FR-018) | Remote over Tailscale is unavailable with this NVDA version | Help |

## Consent prompt (controlled computer)

- Shown with NVDA's `MessageDialog`, with the caller's user display name and machine name:
  "<user> on <machine> wants to control this computer. Allow?" The buttons are Allow and Deny.
  Deny is the default.
- It auto-denies after 30 s and announces this.
- When a session starts on the controlled computer: "<user> on <machine> is now controlling this
  computer". When it ends: "<user> disconnected".
