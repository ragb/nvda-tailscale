# Feature Specification: NVDA Remote over Tailscale

**Feature Branch**: `001-tailscale-remote`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "implement nvda remote over tailscale addon. We should monkeypatch nvda
only if needed. Choice of computer etc should be guided by tailscale apis permissions etc. Requires
research both tailscale feature and nvda code." Follow-up: "machines should be exposed on tailscale
specifically for nvda remote."

## Background (research summary)

This section records what research found, so that requirements below are grounded in fact
(Constitution Principle II). Full citations belong in the plan's research notes.

- **NVDA side** (verified against NVDA `release-2026.3.1`, `source/_remoteClient`):
  - NVDA Remote is built into NVDA. A session needs one side to host a listener (NVDA's own local
    relay server) and the other side to connect, both using a shared key (channel).
  - NVDA already exposes entry points to start a session from a description of the connection and
    to start its own listener, so the add-on can drive NVDA Remote without patching it.
  - NVDA's own listener listens on all network interfaces by default. It can be told to listen on
    one address, but NVDA's "host a session" path does not do that.
  - The hosting side uses a self-signed certificate. A connection description can carry a trusted
    certificate fingerprint, which avoids the "unknown certificate" prompt.
- **Tailscale side** (Tailscale docs and source, December 2026):
  - The local Tailscale client exposes, to a normal (non-admin) Windows user: the list of tailnet
    machines (name, OS, online state, owner, tags), "who is this connection from" lookups, the
    capabilities the tailnet policy grants a connecting machine, and the local login state.
  - A tailnet admin can define a custom permission in the tailnet policy (an "app capability"
    grant, e.g. `nvda-remote` with a role such as "controller") between users, groups or tags.
  - A machine receiving a connection can read what the policy grants the caller. A machine making a
    connection cannot directly read what it is allowed to do on the target; a reverse grant (target
    is marked "controllable" by the caller) makes this visible to the caller.
  - The tailnet machine list includes machines that are not reachable for this purpose (e.g. all
    of the same user's devices), so membership alone does not mean "may connect".
  - Tailscale marks its network adapter as Private and adds an inbound firewall rule for its own
    address. Whether Windows still shows a firewall prompt for NVDA is untested.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Control a tailnet computer picked from a list (Priority: P1)

A blind user wants to control another of their computers (or a family member's or client's
computer) that has been exposed for NVDA Remote on their tailnet. They open NVDA's Remote menu,
choose "Connect via Tailscale", hear a list of the computers they are allowed to control, with
online ones first, pick one, and are connected. No host name, port, key or IP address is typed.

**Why this priority**: This is the core value and the replacement for typing relay server details.
On its own it is a usable MVP if the target already accepts connections.

**Independent Test**: With two Windows machines on one tailnet, both running NVDA with the add-on,
and the tailnet policy exposing machine B for NVDA Remote to user A: on machine A, open the list,
pick B, and confirm A controls B using speech only.

**Acceptance Scenarios**:

1. **Given** machine B is exposed for NVDA Remote to user A and is online, **When** user A opens
   "Connect via Tailscale", **Then** B is listed with its friendly name and online status, and
   choosing it starts a session in which A controls B.
2. **Given** a tailnet machine that is not exposed for NVDA Remote to user A, **When** user A
   opens the list, **Then** that machine is not listed.
3. **Given** an exposed machine that is offline, **When** user A opens the list, **Then** it is
   listed as offline (or omitted, per user setting) and choosing it explains that it is offline.
4. **Given** a session is in progress, **When** either side disconnects, **Then** both users hear
   that the session ended.

---

### User Story 2 - Make this computer available to be controlled (Priority: P1)

The owner of a computer (or the person helping them) wants it to accept NVDA Remote sessions from
the tailnet users and machines that the tailnet policy allows, and from no one else.

**Why this priority**: Without a computer that accepts connections, Story 1 cannot work. It is
P1 alongside Story 1; together they form the MVP.

**Independent Test**: On machine B, turn on "Allow control over Tailscale". From a tailnet machine
without permission, attempt a connection and confirm it is refused; from a permitted machine,
confirm it succeeds.

**Acceptance Scenarios**:

1. **Given** "Allow control over Tailscale" is on and the tailnet policy grants user A permission
   to control B, **When** A connects, **Then** the session starts and B's user hears who is
   connected (tailnet user and machine name).
2. **Given** the same setting, **When** a tailnet member without permission connects, **Then** the
   connection is refused before any NVDA Remote data is exchanged, and the attempt is logged.
3. **Given** the same setting, **When** a device on the local network (not via Tailscale) tries to
   reach the listener, **Then** it cannot connect.
4. **Given** "Allow control over Tailscale" is off, **Then** B is not reachable for NVDA Remote
   from the tailnet at all.
5. **Given** the caller's permission says confirmation is required, **When** the connection
   arrives, **Then** B's user is asked, by name of the caller and machine, to accept or decline;
   declining or no answer within 30 seconds refuses the connection.
6. **Given** the caller's permission says no confirmation is required, **When** the connection
   arrives, **Then** the session starts unattended and B's user (if present) hears who connected.

---

### User Story 3 - Clear guidance when Tailscale or permissions are not ready (Priority: P2)

A user whose Tailscale is not installed, not running, logged out, expired, or whose tailnet policy
does not yet expose any machine for NVDA Remote gets a plain-language explanation and the next
step, read by NVDA, instead of an empty list or a technical error.

**Why this priority**: Constitution Principle III requires clear failure states; most first-run
problems will be setup problems.

**Independent Test**: Stop the Tailscale service, open "Connect via Tailscale", and confirm NVDA
announces that Tailscale is not running and what to do. Repeat for logged out, and for a tailnet
with no exposed machines.

**Acceptance Scenarios**:

1. **Given** Tailscale is not installed, **When** the user opens the feature, **Then** they hear
   that Tailscale is required and are offered the download page.
2. **Given** Tailscale is installed but stopped or logged out, **Then** the user hears which and is
   offered to open the Tailscale app or login page.
3. **Given** Tailscale works but no machine is exposed for NVDA Remote to this user, **Then** the
   user hears that none are available and is offered help text explaining how a tailnet admin
   exposes a machine, including a ready-to-copy policy snippet.

---

### User Story 4 - Live updates and reconnection (Priority: P3)

While the list is open, machines coming online or going offline update in place and are announced.
If an established session drops because the network changed, it reconnects automatically as
relay-based NVDA Remote does today.

**Why this priority**: Improves comfort, but the feature is usable without it.

**Independent Test**: With the list open, take machine B offline and online again and confirm the
list and announcements update; during a session, switch machine A's network and confirm the
session resumes.

**Acceptance Scenarios**:

1. **Given** the list is open, **When** B goes offline, **Then** its entry updates and the change
   is announced without moving focus.
2. **Given** a session is active, **When** the network path changes briefly, **Then** the session
   resumes without user action.

---

### Edge Cases

- The same Windows user is signed into Tailscale on both machines (same-user devices are always
  visible to each other): permission still comes from the exposure policy, not visibility.
- A connection arrives through a subnet router or from a machine shared from another tailnet: the
  caller's identity cannot be confirmed reliably, so the connection is refused unless the policy
  explicitly grants it.
- A tagged machine (no human owner) connects: allowed only if the policy grants the tag.
- Another Windows user on the same computer owns the Tailscale session: the add-on reports that
  Tailscale is in use by another account.
- The listening port is already in use (e.g. by NVDA's own "host" mode): the user hears the
  conflict and how to resolve it.
- Windows Firewall shows a prompt or has a block rule for NVDA: detected and explained (see
  Assumptions, go/no-go risk).
- NVDA is running in secure mode, on the secure desktop, or Remote Access is disabled in NVDA
  settings: the add-on stays inactive and says why when invoked.
- NVDA's internal remote client changes in a future version and no longer matches what the add-on
  expects: the add-on disables itself and announces why; normal NVDA Remote keeps working.
- Both machines try to host at once, or a user tries to start a Tailscale session while a relay
  session is active: refused with an explanation, as NVDA does today.

## Requirements *(mandatory)*

### Functional Requirements

**Exposure and permission (guided by Tailscale)**

- **FR-001**: A computer MUST be reachable for NVDA Remote over Tailscale only when it is
  explicitly exposed for NVDA Remote in Tailscale, by a custom NVDA Remote permission in the
  tailnet policy that grants a controller role from users, groups or tags to that computer, and
  its local "Allow control over Tailscale" setting is on. An optional reverse "controllable"
  entry lets controllers also see the computer while it is offline (see plan research R6).
- **FR-002**: Who may control whom MUST be decided by the tailnet policy (users, groups, tags),
  not by add-on-specific lists, keys or passwords.
- **FR-003**: The computer being controlled MUST check, for every incoming connection, the
  caller's Tailscale identity and the permission the tailnet policy grants that caller, and MUST
  refuse connections without permission before any NVDA Remote data is exchanged.
- **FR-004**: The listener MUST accept connections only on the computer's Tailscale address(es),
  never on other network interfaces.
- **FR-005**: The list of computers MUST include only computers the current user is permitted to
  control according to the tailnet policy, not every tailnet machine.

**Connecting**

- **FR-006**: Users MUST be able to start a session by choosing a computer from a list, without
  typing a host name, IP address, port or key.
- **FR-007**: Each list entry MUST announce the computer's friendly name, its owner (user or tag),
  and online status; online computers MUST be listed first.
- **FR-008**: A session started through the add-on MUST be a standard NVDA Remote session, with
  all existing NVDA Remote features (speech, braille, keys, clipboard, sounds, secure-desktop
  handling) working as they do over a relay.
- **FR-009**: Connections MUST NOT trigger NVDA's "unknown certificate" prompt; trust MUST come
  from the Tailscale identity check.
- **FR-010**: The connecting user MUST hear "connected to <computer>" on success and a specific
  reason on failure (offline, not permitted, not accepting connections, timed out).

**Being controlled**

- **FR-011**: The controlled computer's user MUST hear who connected (tailnet user display name
  and machine name) and when the session ends.
- **FR-011a**: Whether the controlled computer's user must accept each session MUST be decided by
  the tailnet policy's NVDA Remote permission for that caller (confirm or not). If the policy does
  not say, the add-on MUST ask for confirmation (safe default).
- **FR-012**: The "Allow control over Tailscale" setting MUST be off by default and changeable
  from NVDA's settings and Remote menu, and its state MUST be announced when toggled.

**Setup and failure states**

- **FR-013**: The add-on MUST detect and announce these states with a next step: Tailscale not
  installed, not running, logged out or needing approval, key expired, used by another Windows
  account, no exposed computers available.
- **FR-014**: The add-on MUST provide help text, readable with NVDA, explaining how a tailnet
  admin exposes a computer for NVDA Remote, including a copyable policy example.
- **FR-015**: The add-on MUST NOT require administrator rights, Tailscale command-line use, or
  manual firewall changes for normal use.

**Integration and safety**

- **FR-016**: The add-on MUST use NVDA's existing Remote functionality and MUST patch NVDA
  internals only where no supported entry point exists; each patch MUST be documented with the
  NVDA source it depends on.
- **FR-017**: Relay-based NVDA Remote MUST keep working unchanged with the add-on installed.
- **FR-018**: If NVDA's Remote internals do not match the verified versions, the add-on MUST
  disable its Tailscale features and announce why, without affecting the rest of NVDA.
- **FR-019**: The add-on MUST NOT store Tailscale credentials, MUST NOT send data anywhere other
  than the local Tailscale client and the chosen peer, and MUST log refused connection attempts
  without logging secrets.
- **FR-020**: All user-facing text MUST be translatable.

### Key Entities

- **Tailnet computer**: a machine on the user's tailnet; friendly name, MagicDNS name, Tailscale
  addresses, operating system, owner (user or tag), online status.
- **NVDA Remote exposure**: the Tailscale-side declaration that a computer accepts NVDA Remote,
  and for whom; owned by the tailnet admin, read by the add-on.
- **Permission**: what the tailnet policy allows a given caller to do on a given computer
  (e.g. control it); checked on every incoming connection.
- **Session**: an NVDA Remote session between a controlling and a controlled computer, with its
  state (connecting, connected, disconnected) and the peer identity.
- **Local availability setting**: per-computer on/off switch for accepting control over Tailscale.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user with a prepared tailnet connects to a permitted computer in 4 or fewer
  keyboard actions after opening the Remote menu, compared with entering host, port, key and mode
  for a relay session.
- **SC-002**: From choosing a computer to hearing "connected" takes under 5 seconds for an online
  peer on a working tailnet in 95% of attempts.
- **SC-003**: 100% of connection attempts from tailnet members without permission, and from
  non-tailnet networks, are refused in testing.
- **SC-004**: Every failure state in FR-013 produces a spoken explanation with a next step; no
  state leaves the user with silence or an empty list.
- **SC-005**: A first-time user, given only the add-on's help text and a tailnet admin, completes
  setup and a first session with speech only, without sighted help.
- **SC-006**: All NVDA Remote features tested over a relay also pass over Tailscale.

## Assumptions

- Both computers run Windows with NVDA (a version that includes built-in Remote Access) and the
  add-on, and both are signed in to the same tailnet (or a machine shared into it).
- Tailscale is installed and managed by the user; the add-on talks only to the local Tailscale
  client and does not install, update or sign in to Tailscale itself.
- Exposing a computer requires someone with tailnet admin rights to edit the tailnet policy once;
  for personal tailnets this is the user themself.
- The local Tailscale client interface is not a guaranteed-stable API; the add-on must tolerate
  changes and fail clearly (handled like FR-018).
- Controlling a computer from macOS, Linux, iOS or Android is out of scope for v1.
- **Go/no-go risks (Constitution Principle III)** — to be confirmed during planning and before
  implementation:
  - Custom permissions in the tailnet policy (FR-001) are available on Tailscale's free Personal plan.
  - Listening on the Tailscale address does not trigger a Windows Firewall prompt or require admin
    rights for NVDA.
  - The connecting computer can learn which computers it may control (e.g. via a reverse grant)
    without extra setup steps for the user.
  If any of these fails and no equally easy alternative exists, the affected capability is
  dropped rather than shipped in a harder form.
