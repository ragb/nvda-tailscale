---

description: "Task list for NVDA Remote over Tailscale"
---

# Tasks: NVDA Remote over Tailscale

**Input**: Design documents from `specs/001-tailscale-remote/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: plan.md asks for `unittest` tests of the modules that don't import NVDA (tailscaleApi,
grants, gatekeeper, discovery). Those are included. NVDA-dependent code is validated by hand with
quickstart.md.

**Organization**: tasks are grouped by user story. The add-on paths come from the plan:
`addon/globalPlugins/tailscaleRemote/`, `tests/unit/`.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependencies)
- **[Story]**: US1–US4 from spec.md

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Template-conformant add-on skeleton (Constitution I)

- [X] T001 Copy the NV Access add-on template from `../nvda-dev/nvda-addon-template` into the repo root. Skip its `.git`, `.github` workflows can stay, and keep `.specify/`, `.claude/` and `specs/` untouched. Result: `buildVars.py`, `manifest.ini.tpl`, `manifest-translated.ini.tpl`, `sconstruct`, `site_scons/`, `pyproject.toml`, `uv.lock`, `.python-version`, `prek.toml`, `readme.md`, `changelog.md`, `style.css`, `COPYING.txt`, `.gitignore`, `.gitattributes`, `tests/`
- [X] T002 Set add-on metadata in `buildVars.py`: `addon_name="tailscaleRemote"`, summary "Remote over Tailscale", description, version `0.1.0`, `addon_minimumNVDAVersion="2026.1"`, `addon_lastTestedNVDAVersion="2026.3.1"`, author, URL. Update `pyproject.toml` `name` and description to match
- [X] T003 [P] Create the package skeleton with empty modules and GPL headers: `addon/globalPlugins/tailscaleRemote/{__init__,tailscaleApi,grants,gatekeeper,discovery,nvdaRemoteBridge,hosting,firewall,dialogs}.py`
- [X] T004 [P] Make `tests/unit` able to import the NVDA-free modules by adding `addon/globalPlugins` to `sys.path` in `tests/unit/__init__.py`. Remove the template's placeholder test in `tests/unit/template/`
- [X] T005 Run `uv sync`. Confirm that `uv run ruff check .`, `uv run pyright` and `uv run scons` succeed on the skeleton. Adjust `pyproject.toml` pyright/ruff includes only if the template requires it

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Tailscale access, permission parsing, the gatekeeper core and the NVDA bridge. All
stories need these.

- [X] T006 [P] Implement the LocalAPI client in `addon/globalPlugins/tailscaleRemote/tailscaleApi.py`
  - Open the named pipe with ctypes `CreateFileW` using `SECURITY_SQOS_PRESENT|SECURITY_IDENTIFICATION` (research.md R4; plain `open()` fails with 401).
  - Send HTTP/1.1 with `Host: local-tailscaled.sock`; parse the response with `http.client.HTTPResponse`; use a 5 s timeout via a worker thread.
  - Provide `getStatus()` and `whois(ip, port=0)`.
  - Map responses to `TailscaleState` (data-model.md `TailscaleState.availability`, `TailscaleState.authURL`, `TailscaleState.selfNode`, `TailscaleState.keyExpired`) and `TailnetComputer` (data-model.md `TailnetComputer.stableID`, `.displayName`, `.dnsName`, `.addresses`, `.os`, `.owner`, `.online`, `.isShared`).
  - Tolerate missing fields; any unexpected shape becomes `apiError`.
  - Keep the transport in a small injectable function so tests can fake it. No NVDA imports.
- [X] T007 [P] Implement capability parsing in `addon/globalPlugins/tailscaleRemote/grants.py`
  - Constant `CAPABILITY = "ruiandrebatista.com/cap/nvda-remote"`.
  - `parseGrants(capMap) -> NvdaRemoteGrant | None` following data-model.md `NvdaRemoteGrant.role` and `NvdaRemoteGrant.confirm`, including the merge rule.
  - `hasControllable(capMap) -> bool`. No NVDA imports.
- [X] T008 [P] Unit tests in `tests/unit/test_tailscaleApi.py`: BackendState mapping for all values (research.md R5), InUseOtherUser/401, missing pipe, expired key, peer parsing with OS `"windows"`, and shared or tagged peers, all with a fake transport
- [X] T009 [P] Unit tests in `tests/unit/test_grants.py`: no capability, default role and confirm, several values merged with confirm being false only if all are false, unknown role ignored, `controllable` only
- [X] T010 Implement the gatekeeper core in `addon/globalPlugins/tailscaleRemote/gatekeeper.py`, per contracts/gatekeeper-protocol.md.
  - Listener on given addresses at port 6838, IPv4 and IPv6, on a daemon accept thread.
  - First-byte demux (`0x16` means relay, `{` means preflight), with a 10 s first-byte timeout.
  - Per-connection whois via an injected `whois` callable; refuse non-tailnet, subnet-routed and ungranted callers (research.md R7).
  - `nvts_probe` → `nvts_available` or `nvts_refuse`.
  - `nvts_hello` handling:
    - `nvts_pending` + an injected `askConsent(caller) -> Future[bool]` with a 30 s timeout;
    - then `nvts_admit` carrying data-model.md `HostingState.channelKey`;
    - or `nvts_refuse` with codes `not_permitted|declined|timeout|busy|unsupported_version`.
  - Admissions table (data-model.md `HostingState.admissions`: 60 s for the first connection, then the life of the session).
  - Relay to `127.0.0.1:localServerPort` with two copy threads; close both sides when either closes.
  - Callbacks `onAdmitted(caller)` and `onSessionClosed(caller)`; log refusals without secrets (FR-019).
  - `stop()` closes everything. No NVDA imports; the logger is injected.
- [X] T011 Unit tests in `tests/unit/test_gatekeeper.py`, using a real loopback listener with fake whois and consent:
  - probe permitted and not permitted;
  - hello with confirm=false gives admit;
  - confirm=true gives pending, then admit, decline, or timeout (shortened timeout);
  - TLS-looking first byte without admission is closed;
  - with admission, bytes are relayed both ways to a fake backend;
  - garbage first byte is closed;
  - oversized preflight line is closed;
  - `busy` when the busy flag is set.
- [X] T012 Implement `addon/globalPlugins/tailscaleRemote/nvdaRemoteBridge.py`, the only module that imports `_remoteClient` (research.md R1, cite NVDA file:line in comments). It provides:
  - `selfCheck() -> str | None`, which verifies `RemoteClient.connect`, that `LocalRelayServer.__init__` takes `bindHost`/`bindHost6`, and `ConnectionInfo.insecure`;
  - `remoteEnabled()` and `enableRemote()` (sets `config.conf["remote"]["enabled"]` and calls `_remoteClient.initialize()`, as at `settingsDialogs.py:4194`);
  - `client()`, `isBusy()` (connected or connecting);
  - `startLoopbackServer(key) -> port` (`LocalRelayServer(0, key, bindHost="127.0.0.1", bindHost6="::1")`, run on a daemon thread, real port read from `serverSocket.getsockname()`) and `stopLoopbackServer()`;
  - `connectFollowerLocal(port, key)` and `connectLeader(ip, port, key)`, both with `insecure=True` (research.md R3);
  - `disconnect()`.
- [X] T013 Implement the plugin shell in `addon/globalPlugins/tailscaleRemote/__init__.py`.
  - `GlobalPlugin` registers the config spec `[tailscaleRemote] allowControl = boolean(default=False)` (data-model.md `HostingState.allowControl`).
  - Do nothing in secure mode or on the secure desktop.
  - Run `selfCheck()` at start and store the result for FR-018 messages.
  - Create the Tools → "Remote over Tailscale" submenu holder (items are added per story).
  - Script category "Remote over Tailscale". Clean up in `terminate()`.

**Checkpoint**: foundation ready; `uv run python -m unittest discover -s tests` passes.

---

## Phase 3: User Story 1 - Control a tailnet computer picked from a list (Priority: P1) 🎯 MVP

**Goal**: pick a permitted computer from a spoken list and get connected as controller.

**Independent Test**: quickstart.md Scenario 1, steps 3–7 (needs a host from US2, or any
computer running the gatekeeper).

- [X] T014 [P] [US1] Implement `addon/globalPlugins/tailscaleRemote/discovery.py`.
  - Take the status, keep online Windows peers, and probe each gatekeeper in parallel (2 s timeout, `nvts_probe`).
  - Fold in optional `controllable` peers (whois `hasControllable`) as offline or unavailable entries.
  - Return entries sorted per data-model.md `ControllableComputer` (fields `available`, `busy`).
  - Also provide `requestSession(ip, onPending) -> admit|refuse` for the preflight `nvts_hello`, with a 40 s timeout.
  - No NVDA imports; the socket factory is injectable.
- [X] T015 [P] [US1] Unit tests in `tests/unit/test_discovery.py`: filtering by OS and online state, the probe-result merge, sorting, controllable-only offline entries, and requestSession handling admit, pending then admit, refuse codes, and timeout, all against a fake gatekeeper
- [X] T016 [US1] Implement the computer list dialog in `addon/globalPlugins/tailscaleRemote/dialogs.py`, per contracts/ui.md "Computer list dialog".
  - wx dialog with a list, Connect (default), Refresh, Help and Close.
  - Entry text `<name>, <online|offline>, <owner>`; offline entries announce and stay.
  - Discovery runs on a worker thread, with `wx.CallAfter` updates.
  - Empty state shows the state text and focuses Help.
- [X] T017 [US1] Implement the connect flow in `addon/globalPlugins/tailscaleRemote/__init__.py`.
  - Menu item "Connect to a Tailscale computer…" and an unassigned gesture.
  - Pre-checks, in order: self-check, Remote enabled (offer `enableRemote`), not busy, Tailscale state.
  - Open the dialog; on choose, call `requestSession` (announce "Waiting for <name> to accept" on pending), then `nvdaRemoteBridge.connectLeader`.
  - Announce "Connected to <name>" when the leader transport connects, and the refusal reasons per contracts/ui.md (FR-010).

**Checkpoint**: with a peer running the gatekeeper, US1 works end to end.

---

## Phase 4: User Story 2 - Make this computer available to be controlled (Priority: P1)

**Goal**: "Allow control over Tailscale" hosts a session that only policy-permitted callers can
join, with consent when the grant says so.

**Independent Test**: quickstart.md Scenarios 1 (hosting side), 2 and 3.

- [X] T018 [P] [US2] Implement firewall block-rule detection in `addon/globalPlugins/tailscaleRemote/firewall.py`. Read the rules through the `HNetCfg.FwPolicy2` COM API (implemented this way instead of parsing `netsh` output, because the COM API does not depend on the Windows display language; reading works without admin rights), and return True if any enabled inbound Block rule's Program equals the running `sys.executable` path (case-insensitive) (research.md R8). On any failure return None
- [X] T019 [US2] Implement `addon/globalPlugins/tailscaleRemote/hosting.py`: the HostingState lifecycle (data-model.md `HostingState.allowControl`, `.listening`, `.boundAddresses`, `.localServerPort`, `.channelKey`, `.admissions`).
  - Start condition: allowControl is on, Tailscale is running, Remote is enabled, and NVDA is not busy.
  - Start sequence:
    1. Generate the key with `secrets.token_urlsafe(32)`.
    2. `startLoopbackServer`.
    3. `connectFollowerLocal`.
    4. Start the gatekeeper on the self Tailscale addresses, with the `busy` flag wired to the bridge.
  - Poll status every 5 s to rebind when addresses change and to tear down when Tailscale stops.
  - Teardown in reverse order.
  - Warn once if `firewall.py` reports a block rule.
- [X] T020 [US2] Implement the consent prompt in `addon/globalPlugins/tailscaleRemote/dialogs.py`, per contracts/ui.md "Consent prompt". NVDA `MessageDialog` with Allow and Deny (Deny is default), showing the caller's user and machine names. It auto-denies after 30 s with an announcement, and resolves the gatekeeper's Future from the GUI thread
- [X] T021 [US2] Wire hosting into `addon/globalPlugins/tailscaleRemote/__init__.py`.
  - Checkable menu item "Allow control over Tailscale" and an unassigned toggle gesture, both announcing the state (FR-012).
  - Start hosting at startup if allowControl is on.
  - Announce "<user> on <machine> is now controlling this computer" and "<user> disconnected" from the gatekeeper callbacks (FR-011).

**Checkpoint**: US1 + US2 together form the MVP (quickstart.md Scenarios 1–3).

---

## Phase 5: User Story 3 - Clear guidance when not ready (Priority: P2)

**Goal**: every failure state is spoken with a next step (FR-013, FR-014).

**Independent Test**: quickstart.md Scenario 4.

- [X] T022 [US3] Add a state-to-message mapping in `addon/globalPlugins/tailscaleRemote/dialogs.py` covering every row of contracts/ui.md "Messages". Each entry has a translatable message plus an action: open `https://tailscale.com/download`, start `tailscale-ipn.exe` from the install folder, open `authURL`, `enableRemote`, or open help. Use it in the connect flow and in the hosting toggle
- [X] T023 [P] [US3] Write the help page `addon/doc/en/readme.md`: what the add-on does, requirements (NVDA 2026.1+, Tailscale), the policy examples and limits copied from contracts/tailnet-policy.md, the firewall block-rule fix for administrators, and troubleshooting. Mirror the essentials into the root `readme.md`
- [X] T024 [US3] Add a "Tailscale Remote help" menu item and an unassigned "Report Tailscale Remote status" gesture in `addon/globalPlugins/tailscaleRemote/__init__.py`. The status report speaks the Tailscale state, whether hosting is on, and the current peer

**Checkpoint**: all failure states are announced.

---

## Phase 6: User Story 4 - Live updates and reconnection (Priority: P3)

**Goal**: the list updates in place; dropped sessions resume.

**Independent Test**: quickstart.md Scenario 6.

- [X] T025 [US4] In `addon/globalPlugins/tailscaleRemote/dialogs.py`, refresh the open computer list every 5 s. Diff the entries by `stableID`, keep focus and selection, and announce changes with `ui.message`, for example "<name> is now online"
- [X] T026 [US4] In `addon/globalPlugins/tailscaleRemote/gatekeeper.py`, keep the admission alive for the life of the session so that NVDA's own reconnector (`transport.py` ConnectorThread) can re-relay after a brief drop. Add a test for reconnect-within-session to `tests/unit/test_gatekeeper.py`

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T027 [P] Make every user-facing string translatable with `_()` and translator comments, and run the template's l10n checks (FR-020)
- [X] T028 [P] Update `changelog.md` for 0.1.0 with the minimum NVDA 2026.1 note (Constitution: Technical Constraints)
- [X] T029 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run python -m unittest discover -s tests` and `uv run scons`, and fix any findings
- [ ] T030 Follow quickstart.md scenarios 1–6 by hand on two Windows machines with NVDA (needs the user; report results)

---

## Dependencies & Execution Order

- Setup (T001–T005) → Foundational (T006–T013) → stories.
- US1 (T014–T017) and US2 (T018–T021) both depend only on Foundational. An end-to-end check
  needs both.
- US3 (T022–T024) builds on the US1/US2 flows. US4 (T025–T026) builds on US1's dialog and the
  gatekeeper.
- Within Foundational: T006 and T007 run in parallel, then T008 and T009; T010 → T011; T012 and
  T013 follow T006.

## Parallel Example: Foundational

```text
Task: "Implement LocalAPI client in tailscaleApi.py" (T006)
Task: "Implement capability parsing in grants.py" (T007)
```

## Parallel Example: User Story 1

```text
Task: "Implement discovery.py" (T014)
Task: "Unit tests in tests/unit/test_discovery.py" (T015)
```

## Implementation Strategy

1. Setup and Foundational, then US1 and US2: the MVP. Validate with quickstart.md
   Scenarios 1–3.
2. Then US3 (guidance), then US4 (live updates).
3. T030 needs two real Windows machines and is left to the user.
