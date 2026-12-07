# Implementation Plan: NVDA Remote over Tailscale

**Branch**: `001-tailscale-remote` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/001-tailscale-remote/spec.md`

## Summary

This is an NVDA add-on that lets NVDA's built-in Remote Access run directly between two Windows
computers on a Tailscale tailnet, with no relay server.

- **Exposure**: a computer is exposed by one grant in the tailnet policy. The grant carries a
  custom app capability, `ruiandrebatista.com/cap/nvda-remote`, with a `confirm` flag.
- **Controlled computer**: the add-on runs a small **gatekeeper** on its Tailscale address
  (TCP 6838). The gatekeeper checks each caller with Tailscale whois, prompts for consent when
  the grant asks for it, hands out a per-hosting channel key, and relays the TLS stream to NVDA's
  own `LocalRelayServer`, which is bound to loopback.
- **Controller**: it lists permitted computers by probing online Windows peers' gatekeepers, then
  calls NVDA's `RemoteClient.connect`.
- **No patching**: no NVDA code is patched. Everything uses NVDA's existing remote client
  entry points (research R1–R3).

## Technical Context

**Language/Version**: Python 3.13, the version bundled with NVDA 2026.1 and later
(Constitution 1.1.0).

**Primary Dependencies**: NVDA runtime APIs (`_remoteClient`, `gui`, `ui`, `config`,
`globalPluginHandler`, `wx`) and the Python standard library (`socket`, `ssl` passthrough only,
`http.client`, `json`, `threading`, `secrets`). No third-party packages. Build and lint use the
add-on template's tools: uv, SCons, ruff, pyright and prek.

**Storage**: NVDA config section `[tailscaleRemote]` with `allowControl = boolean(default=False)`.
Nothing else is persisted.

**Testing**: `unittest` under `tests/unit`, following the template layout. These tests cover pure
modules: LocalAPI response parsing, the state mapping, grant parsing and merging, the gatekeeper
protocol state machine (with fake whois and consent), and the byte relay (with socket pairs).
Manual end-to-end tests follow [quickstart.md](quickstart.md).

**Target Platform**: Windows 10/11 (64-bit NVDA), NVDA 2026.1 to 2026.3.1, Tailscale for Windows
on any version that has app capabilities.

**Project Type**: desktop add-on (NVDA global plugin).

**Performance Goals**: list ready in ≤ 3 s (parallel probes, 2 s timeout); "connected" in under
5 s for an online peer (SC-002); the relay adds no noticeable latency (two sockets per session,
blocking copy threads).

**Constraints**: no admin rights; bind only to Tailscale addresses; no data leaves the machine
except to the local Tailscale client and the chosen peer; must fail safe if NVDA internals
change (FR-018).

**Scale/Scope**: a handful of computers per user. Up to 3 controllers per controlled computer,
matching what NVDA's relay supports.

## Constitution Check

*GATE: checked before Phase 0 and re-checked after Phase 1.*

| Principle | Check | Result |
|-----------|-------|--------|
| I. Template conformance | Repo is created from `nvaccess/addonTemplate`; `buildVars.py` has min 2026.1 and last-tested 2026.3.1; tooling unchanged | Pass |
| II. Verify NVDA source | Every NVDA API is cited at release-2026.3.1 with file:line (research R1–R3) and its presence checked back to 2025.1; the fork branch was excluded | Pass |
| III. Effortless UX (go/no-go) | One grant per relationship, a pick-from-list connect, and spoken reasons for every failure. All gates G1–G5 are go (research table). G2 and G5 were confirmed by spike T001 on 2026-12-07 | Pass |
| IV. Extend, don't fork | Uses `RemoteClient.connect` and `LocalRelayServer` as-is; wire protocol unchanged; relay sessions unaffected; the NVDA-facing code sits in one module (`nvdaRemoteBridge.py`) with a startup self-check | Pass |
| V. Secure by default | Binds only to Tailscale IPs and loopback; whois on every connection; random channel key; no stored credentials; no telemetry; no admin rights | Pass |
| Tech constraints: only new NVDA | Minimum 2026.1; no shims for older versions | Pass |

Re-check after Phase 1 design: no new violations. The private API list is in research R1, plus
`_remoteClient.initialize()` for the "turn on Remote Access" action (`settingsDialogs.py:4194`).

## Project Structure

### Documentation (this feature)

```text
specs/001-tailscale-remote/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── gatekeeper-protocol.md
│   ├── tailnet-policy.md
│   └── ui.md
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
buildVars.py                      # from template; addon_name="tailscaleRemote", min NVDA 2026.1
manifest.ini.tpl, sconstruct, site_scons/, pyproject.toml, readme.md   # from template
addon/
├── doc/en/readme.md              # help page incl. policy examples (FR-014)
└── globalPlugins/tailscaleRemote/
    ├── __init__.py               # GlobalPlugin: menu, gestures, config spec, lifecycle
    ├── tailscaleApi.py           # LocalAPI over named pipe; status/whois; state mapping (no NVDA imports)
    ├── grants.py                 # capability parsing + merge rules (no NVDA imports)
    ├── gatekeeper.py             # listener, demux, preflight/probe, admissions, relay (no NVDA imports; consent via callback)
    ├── discovery.py              # build ControllableComputer list via status + parallel probes
    ├── nvdaRemoteBridge.py       # ONLY module touching _remoteClient: self-check, loopback server, connect, events
    ├── hosting.py                # HostingState lifecycle (allowControl ↔ Tailscale state ↔ bridge)
    ├── dialogs.py                # computer list dialog, consent prompt, messages (contracts/ui.md)
    └── firewall.py               # read-only check for inbound Block rules on nvda.exe (research R8)
tests/unit/
├── test_tailscaleApi.py
├── test_grants.py
├── test_gatekeeper.py
└── test_discovery.py
```

**Structure Decision**: this is the single NVDA add-on layout from the template. Modules that
don't import NVDA are kept separate so they can be unit-tested outside NVDA. All
`_remoteClient` access is isolated in `nvdaRemoteBridge.py` (Constitution IV).

## Key design notes

- **Startup self-check** (FR-018): `nvdaRemoteBridge` checks that the needed attributes and
  signatures exist: `RemoteClient.connect`, `LocalRelayServer.__init__` taking
  `bindHost`/`bindHost6`, and `ConnectionInfo.insecure`. If any is missing, the add-on's
  Tailscale features are disabled and the user is told why when they invoke them.
- **Hosting lifecycle** (when `allowControl` is on and Tailscale is running):
  1. Start `LocalRelayServer(port=0→ephemeral, password=<random>, bindHost="127.0.0.1",
     bindHost6="::1")`. Read the real port from `serverSocket.getsockname()`. If port 0 is not
     usable, pick a free loopback port first.
  2. `RemoteClient.connect(FOLLOWER, localhost, port, key, insecure=True)`.
  3. Start the gatekeeper on the Tailscale IPs.

  Teardown runs in reverse order. If NVDA is already in another Remote session, hosting waits,
  and the gatekeeper answers `busy`.
- **Who connected** (FR-011): the gatekeeper's admission record supplies the name, announced when
  NVDA's follower transport reports the new client.
- **Threads**: the gatekeeper accept loop runs on one daemon thread, with one thread per pending
  preflight and two copy threads per relayed session. All UI goes through `wx.CallAfter`.
  Consent uses NVDA's `MessageDialog` with a 30 s timer.
- **Secure desktop / secure mode**: the add-on does nothing when `globalVars.appArgs.secure` is
  set or NVDA is running on the secure desktop. NVDA's own secure-desktop follower handling still
  applies to sessions on the hosted loopback server.

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|------|------------|--------------------------------------|
| Gatekeeper relay in front of NVDA's server | Refuse before any NVDA byte, consent without blocking NVDA's server loop, loopback-only NVDA server | Subclassing `LocalRelayServer` blocks its select loop; `startControlServer` binds all interfaces (research R1–R2) |
| Probe protocol for listing | A node cannot read its own permissions on a peer | A mandatory reverse grant doubles the admin's setup (research R6) |
