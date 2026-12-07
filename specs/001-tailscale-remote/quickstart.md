# Quickstart: Validating NVDA Remote over Tailscale

## Prerequisites

- Two Windows 11 computers, **A** (controller) and **B** (controlled), each with:
  - NVDA 2026.1 or later, with Remote Access turned on (NVDA settings, Remote category);
  - Tailscale installed and signed in to the same tailnet, using a standard (non-admin) Windows
    account.
- A third tailnet device, **C**, with no grant (for refusal tests).
- Tailnet admin access, to paste the policy from
  [contracts/tailnet-policy.md](contracts/tailnet-policy.md).
- Dev machine: `uv sync`, then `uv run scons` builds `tailscaleRemote-<version>.nvda-addon`.

## Automated checks (dev machine)

```text
uv run ruff check .
uv run pyright
uv run python -m unittest discover -s tests
uv run scons
```

Expected: all pass, and the `.nvda-addon` file is produced.

## Scenario 0 — Spike T001 (go/no-go gate G2 and G5), before anything else

On B, as a standard user, in the NVDA Python console (NVDA+Control+Z): open the Tailscale pipe
and send `GET /localapi/v0/status`, then bind a TCP socket to B's Tailscale IPv4 on 6838. From A,
connect to it.

- **Go**: status JSON is returned, there is no firewall prompt, and the connection succeeds.
- Record the result in `research.md` R8 before continuing.

## Scenario 1 — Own computers, no prompt (Stories 1 and 2, FR-001…FR-012)

1. Add the "control your own computers" grant (`confirm: false`).
2. On B: Tools → Remote over Tailscale → Allow control over Tailscale. Hear "Allowing control
   over Tailscale".
3. On A: Tools → Remote over Tailscale → Connect to a Tailscale computer…
4. Expect B to be listed as "B, online, <you>". Press Enter.
5. Expect "Connected to B" on A, and "<you> on A is now controlling this computer" on B.
6. Press NVDA+Alt+Tab and use B with speech; test braille, the clipboard and Ctrl+Alt+Del (SC-006).
7. Disconnect from NVDA's Remote menu; both sides announce the disconnect.

## Scenario 2 — Consent required (Story 2, scenarios 5–6)

Change the grant to `confirm: true`. Connect from A. Expect A to hear "Waiting for B to accept"
and B to see an Allow/Deny prompt.

- Deny: A hears "B declined".
- Wait 30 s: A hears "B did not answer".
- Allow: connected.

## Scenario 3 — Refusals (FR-003, FR-004, SC-003)

- From C: open the list on C (with the add-on installed). B is not listed. A raw TCP connection
  from C to B:6838 is closed without data, and B's NVDA log shows a refused attempt.
- From a LAN machine not on Tailscale: B's LAN IP on port 6838 and on the loopback server port
  is unreachable (`Test-NetConnection` fails).
- On B, a local process joining the loopback relay server with a guessed key gets
  `incorrect_password`.

## Scenario 4 — Failure states (Story 3, FR-013, SC-004)

Open the dialog on A after each of these: stop the Tailscale service; log out; turn off NVDA
Remote Access; remove all grants. Each gives a specific spoken message and action, per
[contracts/ui.md](contracts/ui.md).

## Scenario 5 — Coexistence (FR-017)

With the add-on installed, a normal relay-based NVDA Remote session (NVDA's own dialog) works.
Starting a Tailscale session while it is active is refused with an explanation.

## Scenario 6 — Live updates (Story 4)

With the list open on A, put B to sleep and wake it. The entry changes and the change is
announced without moving focus.
