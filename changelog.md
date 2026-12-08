## 2026.12.7

* Requires NVDA 2026.3 or later (was 2026.1).
* New "Remote over Tailscale" category in NVDA's Settings with "Allow control over Tailscale when NVDA starts".
* The Allow control over Tailscale menu item now applies until NVDA restarts. If you had it on,
  the new startup option is turned on for you, so nothing changes.
* Connect to a Tailscale computer and Set up tailnet policy are now only in the menu; the
  commands that can have a key are Allow control and Report status.
* Security: connections from the controlled computer itself are refused. Before, a local
  program could connect to the computer's own Tailscale address and be admitted.
* New setting: how long the consent prompt waits before denying (default 30 seconds).
* The consent prompt now says when it closed because nobody answered or the caller gave up, and
  a caller gets one prompt at a time.
* Set up tailnet policy warns when an existing rule that asks to accept still applies.
* The Windows Firewall check now works, and a hung Tailscale no longer leaves threads behind.
* Changing Tailscale addresses no longer restarts the whole session.
* The add-on's menu moved into NVDA's Remote Access menu, as a Tailscale submenu next to
  Connect and Disconnect, and is shown only while Remote Access is on. There is no Remote over
  Tailscale submenu in Tools any more.
* The help explains what Tailscale is and why to use the add-on rather than NVDA's own Connect
  to a Tailscale address.
* Installing on a computer without Tailscale now asks whether to install anyway.
* Portuguese (Portugal) and Portuguese (Brazil) translations of the messages and the help, made
  with AI.
* Fixed: a computer allowing control stopped answering about 10 seconds after it was turned on,
  so it never appeared in Connect to a Tailscale computer.

## 0.2.0

* New command: Set up tailnet policy. Answer a few questions and the add-on writes the matching
  policy rule, copies it and opens the Tailscale policy editor.
* Tailnet admins can let the add-on apply the rule with a short-lived API access token. Only
  missing rules are added, everything else in the policy is kept, and concurrent edits are never
  overwritten. The token is never saved.
* "Set up policy" button when no computers are shared with you, or when you are not allowed to
  control a computer.

## 0.1.0

First release.

* Connect to a Tailscale computer: lists the computers your tailnet policy lets you control,
  online first, and connects with NVDA Remote Access without a relay server.
* Allow control over Tailscale: lets permitted people control this computer. It listens only on
  this computer's Tailscale address, and every connection is checked against the tailnet policy.
  The policy can require the person at this computer to accept each session.
* Spoken guidance when Tailscale is missing, stopped, signed out or expired, when NVDA Remote
  Access is off, or when Windows Firewall blocks NVDA.
* Requires NVDA 2026.1 or later. Older NVDA versions are not supported.
