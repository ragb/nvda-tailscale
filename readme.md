# Remote over Tailscale

NVDA Remote Access directly between computers on your [Tailscale](https://tailscale.com)
tailnet: no relay server, no open ports, no keys to type. The tailnet policy decides who may
control which computer.

## Requirements

* NVDA 2026.1 or later, with Remote Access turned on (the add-on offers to turn it on).
* Tailscale for Windows, signed in to the same tailnet on both computers.
* An NVDA Remote grant in the tailnet policy (see below).

## Use

Tools → Remote over Tailscale:

* **Connect to a Tailscale computer**: lists the computers you may control. Press Enter on one.
  Disconnect from NVDA's Remote menu.
* **Allow control over Tailscale**: lets permitted people control this computer until you turn
  it off or NVDA restarts. You hear who connects and disconnects.
* **Set up tailnet policy**: see below.

In Input gestures, under Remote over Tailscale, you can assign keys to turning Allow control on
or off and to reporting the status (Tailscale state, whether control is allowed, who is
connected). Neither has a key by default.

Notes:

* If the policy asks for confirmation, you get an Allow/Deny prompt. No answer means Deny.
* While you control another computer, this one stops accepting connections and resumes after.
* Ending the session from NVDA's Remote menu pauses Allow control until you turn it on again.
* NVDA supports one Remote session at a time, so its own Connect dialog is unavailable while
  Allow control is on.

## Settings

NVDA Settings → Remote over Tailscale:

* **Allow control over Tailscale when NVDA starts**: applies from the next start.
* **Seconds to wait for an answer before denying a request to control this computer**: 10–300,
  default 30.

## Tailnet policy

**Set up tailnet policy** in the menu builds the grant from a few questions: your own
computers, or helpers and the people they help; whether to ask for confirmation; whether to list
computers while offline. Then:

* **Copy and open policy editor**: paste the rule at the end of the `"grants"` list and save.
  If there is no `"grants"` list, add `"grants": [ ... ],` around it.
* **Show rule text**: read it first.
* **Apply it for me**: needs an API access token from a tailnet Owner, Admin or Network admin
  (Keys page; 1 day is enough). The add-on adds only what is missing, keeps the rest of the file
  byte for byte, has Tailscale validate it, and asks before saving. The token is used once and
  never stored. Not available when the policy is managed outside the admin console (e.g. git).

When several grants apply, the computer asks if any of them asks, so a grant without
confirmation does not override one with it.

### By hand

```json
// Control your own computers without being asked.
{
  "src": ["autogroup:member"],
  "dst": ["autogroup:self"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": false}]}
},
// Helpers may control family computers; the family member must accept.
{
  "src": ["group:helpers"],
  "dst": ["alice@example.com", "bob@example.com"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": true}]}
},
// Optional: list those computers for helpers while they are offline.
{
  "src": ["alice@example.com", "bob@example.com"],
  "dst": ["group:helpers"],
  "ip":  ["icmp"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"role": "controllable"}]}
},
```

* A grant that allows control needs `"ip": ["tcp:6838"]`; `confirm` defaults to `true`.
* `autogroup:self` covers computers signed in as a person, not tagged ones.
* Shared-in computers need a grant that names them. Callers behind subnet routers are refused.

## Security

NVDA Remote Access normally meets on a relay server (or an open port in host mode), and anyone
with the server and key can join; TLS certificates are trusted on first use. This add-on instead:

* listens only on the computer's Tailscale address (port 6838); NVDA's relay server runs on
  loopback only;
* identifies every caller with Tailscale (computer and user) and admits only those the policy
  grants, before any NVDA data is exchanged; connections from the computer itself are refused;
* makes a new random channel key each time control is allowed, given only to admitted callers;
* relies on WireGuard for encryption and peer authentication. NVDA Remote's TLS runs inside it,
  without certificate checks, since Tailscale has already verified the peer;
* does nothing on the sign-in and UAC screens.

You are trusting Tailscale, your tailnet admins (anyone who can edit the policy can grant
themselves access), the people the policy allows, and their devices.

The add-on stores no keys or passwords. It talks to the local Tailscale client and the computers
you connect to; Apply it for me also calls the Tailscale API with the token you paste.

## Troubleshooting

* **Tailscale not running / needs sign-in**: open Tailscale from the system tray.
* **No computers shared with you**: the policy needs a grant, and the other computer needs Allow
  control on.
* **Windows Firewall is blocking NVDA**: an inbound Block rule for nvda.exe exists, usually from a
  dismissed firewall prompt. Delete or disable it in Windows Defender Firewall → Inbound Rules.
* **Unavailable with this NVDA version**: NVDA's internal Remote Access code changed; update the
  add-on.

## How this add-on was made

Most of this add-on was written with an AI coding assistant (Claude), directed by an experienced
developer who reviewed the critical path by hand: who may connect, the handling of Tailscale
identities and API tokens, and changes to the tailnet policy. Please report problems.

## For developers

The add-on follows the NV Access add-on template. This section is left out of the add-on's help.

```text
uv sync
uv run ruff check .
uv run pyright
uv run python -m unittest discover -s tests
uv run scons
```
