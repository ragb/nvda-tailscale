# Research: NVDA Remote over Tailscale

NVDA references are to tag `release-2026.3.1` in nvaccess/nvda (local clone `../nvda-dev/nvda`,
remote `upstream`). The local clone's checked-out branch `e2e-encryption` is a fork and was NOT
used as a reference. Tailscale references are to `main` and to tailscale.com docs, December 2026.

## R1. Driving NVDA Remote without patching

- **Decision**: Use NVDA's built-in remote client through three existing entry points:
  - `_remoteClient._remoteClient`: the module-level `RemoteClient` instance (`source/_remoteClient/__init__.py`).
  - `RemoteClient.connect(ConnectionInfo)` (`client.py:208`), on both sides.
  - `server.LocalRelayServer(port, password, bindHost, bindHost6)` (`server.py:297`), on the
    controlled side, constructed by the add-on with `bindHost="127.0.0.1"`, `bindHost6="::1"` and
    an ephemeral port. Its `run()` goes on a daemon thread, the same way
    `RemoteClient.startControlServer` does it (`client.py:534-544`). The add-on keeps its own
    reference and calls `close()` on teardown.
- The controlled computer's NVDA connects to the loopback server as FOLLOWER with
  `insecure=True`. This is exactly NVDA's own self-hosted autoconnect path
  (`client.py:95-112`).
- **Rationale**: there is no monkeypatching (user requirement, Constitution IV). `startControlServer`
  cannot be used as-is because it binds all interfaces (`server.py:301-302` defaults), which would
  expose the server off the tailnet (Constitution V, FR-004).
- **Private API surface** (Constitution II): `_remoteClient._remoteClient`, `RemoteClient.connect`,
  `RemoteClient.isConnected`, `RemoteClient.isConnecting`, `RemoteClient.leaderTransport`/`followerTransport`
  (`transport.transportConnected`/`transportDisconnected` extension points),
  `connectionInfo.ConnectionInfo`/`ConnectionMode`, `server.LocalRelayServer`. These were checked
  at release-2025.1, 2025.2, 2025.3, 2026.1 and 2026.3.1; `connect`, `startControlServer`,
  `bindHost` and `insecure` are present in all of them. The add-on supports only 2026.1 and later
  (Constitution 1.1.0).
- **Alternatives rejected**: patching `startControlServer` to pass `bindHost` (a patch, and it
  still uses one shared key); subclassing `LocalRelayServer` to run whois in
  `acceptNewConnection` (`server.py:382`). The second blocks the select loop during the consent
  prompt, and new sockets added from another thread are not seen until the next 60 s select
  timeout (`server.py:363-368`).

## R2. Gatekeeper in front of a loopback relay server

- **Decision**: The add-on listens on the Tailscale addresses, TCP 6838. It does a whois check,
  an optional consent prompt and a preflight that returns a per-hosting random channel key. It
  then relays the TLS stream byte-for-byte to the loopback `LocalRelayServer`. See
  [contracts/gatekeeper-protocol.md](contracts/gatekeeper-protocol.md).
- **Rationale**:
  - Refusal happens before any NVDA Remote byte (FR-003).
  - The consent wait runs on the gatekeeper's thread, not NVDA's.
  - The controller gets precise failure reasons (FR-010).
  - A random key means other local processes cannot join the loopback server, since
    `Client.do_join` checks the channel (`server.py:522-532`).
  - Port 6838 avoids conflicts with NVDA's own hosting on 6837.
- **Alternatives rejected**: a fixed channel key (any local process could join the loopback
  server); terminating TLS in the gatekeeper (duplicates NVDA's certificate handling).

## R3. Certificates

- **Decision**: The controller connects with `ConnectionInfo(insecure=True)` and no fingerprint.
- **Evidence**: `TCPTransport.run` (`transport.py:331-370`) only checks a fingerprint when
  `_trustedFingerprint` is set. `createOutboundSocket` (`transport.py:459-463`) sets
  `CERT_NONE` and does not check the hostname, and no certificate prompt is raised (FR-009).
- **Rationale**: WireGuard node keys authenticate both ends, and whois authorises the caller.
  TLS is kept as defence in depth.

## R4. Talking to Tailscale from NVDA

- **Decision**: Send HTTP/1.1 directly over the Windows named pipe
  `\\.\pipe\ProtectedPrefix\Administrators\Tailscale\tailscaled`.
  - Open it with `CreateFileW(..., GENERIC_READ|GENERIC_WRITE, OPEN_EXISTING,
    SECURITY_SQOS_PRESENT|SECURITY_IDENTIFICATION)` through ctypes, wrapped with
    `msvcrt.open_osfhandle` and `open(fd, "r+b", buffering=0)`. Use one request per connection.
  - **The spike showed that plain `open(path)` fails** with HTTP 401 "Unable to impersonate
    using a named pipe until data has been read from that pipe". With the SQOS flags, which match
    go-winio, `status` and `whois` (including `CapMap`) return 200 for a non-admin user (G5 Go).
  - Send `Host: local-tailscaled.sock` with no `Origin` or `Referer`.
  - Use the stdlib only (`http.client`'s response parser over a socket-like wrapper).
  - Endpoints: `GET /localapi/v0/status`, `GET /localapi/v0/whois?addr=<ip>:<port>`.
- **Sources**: `paths/paths.go`, `safesocket/pipe_windows.go` (the pipe's access rule allows Built-in Users), and
  `ipn/localapi/localapi.go` (CSRF rule: empty or `local-tailscaled.sock` Host, no Origin or Referer).
- **Rationale**: no admin rights are needed. No dependency on `tailscale.exe` or its install
  path, and the CLI calls the same API anyway. No third-party Python packages are needed
  (Constitution, Technical Constraints).
- **Stability**: LocalAPI is not a stable API. All parsing lives in one module (`tailscaleApi`),
  is tolerant of missing fields, and any unexpected shape maps to `apiError` (FR-018 style
  degradation).
- **Polling vs watch-ipn-bus**: poll `status` every 5 s while a dialog is open or hosting is on.
  The streaming bus is not needed for v1 (Story 4 is P3).

## R5. Tailscale state mapping (FR-013)

- `BackendState` values: NoState, InUseOtherUser, NeedsLogin, NeedsMachineAuth, Stopped,
  Starting, Running (`ipn/backend.go`).
- A missing pipe means Tailscale is not installed or not running. A `Tailscale` service present
  but stopped means not running.
- `Self.KeyExpiry` and `Expired` give the expired-key state. `AuthURL` gives the login link.
- Peer `OS` is `"windows"` for Windows peers (`version/prop.go`, `hostinfo/hostinfo.go`).

## R6. Permissions and listing (Q1 decision)

- **Decision**: A single `controller` grant with `ip: ["tcp:6838"]` exposes a computer, and the
  `confirm` flag carries the Q2 decision. The list is built by probing online Windows peers' gatekeepers
  (`nvts_probe`). An optional reverse `controllable` grant lists offline computers. See
  [contracts/tailnet-policy.md](contracts/tailnet-policy.md).
- **Evidence**:
  - whois CapMap = `PeerCaps(src)`, meaning what src may do to this node
    (`ipn/localapi/localapi.go`, `ipn/ipnlocal/node_backend.go`).
  - A node cannot read its own permissions on a destination, because filters live on the
    destination (`tailcfg/tailcfg.go`).
  - whois works without a live connection, since it maps an IP through the netmap
    (`ipn/ipnlocal/local.go`).
  - Grants and app capabilities work on all plans, including Personal
    (tailscale.com/docs/features/access-control/acls, docs/reference/examples/grants).
  - Personal allows at most 3 groups (tailscale.com/pricing).
- **Rationale**: one grant per relationship is the least the admin can type (Constitution III).
  Probing also shows only computers that are actually allowing control right now.
- **Alternatives rejected**:
  - A mandatory reverse grant: doubles policy setup, and the doc says app caps need network
    access.
  - Tags: they remove a device's user identity.
  - Tailscale Services: they need tagged devices, admin approval and a recent version.

## R7. Identity edge cases

- Subnet routers apply SNAT, so whois names the router (kb/1019). The gatekeeper refuses callers
  whose whois node is not the peer address's own node, or that advertise subnet routes, unless
  the grant names them explicitly.
- Shared-in nodes (`ShareeNode`) and tagged nodes are allowed only via an explicit grant. This
  works naturally, because whois CapMap is empty otherwise.
- Same-user devices are always visible to each other, but visibility is never used as
  permission.
- If another Windows user owns Tailscale (InUseOtherUser), the add-on reports that and stops.

## R8. Windows Firewall (go/no-go gate G2) — GO (spike T001, 2026-12-07)

**Spike result** (Windows 11, standard non-admin user, Tailscale 1.104.7, Tailscale adapter
profile Private, Wi-Fi profile Public):

- A program with no firewall rules, a freshly installed CPython 3.13.12 in a new path, listened
  for 25 s on the Tailscale IPv4 and IPv6 addresses on port 6838. **No prompt was shown and no
  rule was created.**
- Control: the same program listening on `0.0.0.0` **did** trigger a prompt, and Windows created
  inbound **Block** rules (TCP and UDP, Private and Public) for that program. So the test can
  detect prompts.
- Conclusion: binding only to Tailscale addresses needs no prompt and no admin rights. G2 is
  **Go**.

**New risk found**: block rules for a program override `Tailscale-In`. NVDA's own "host a session"
mode binds all interfaces (`server.py:301-302`), so it can trigger the prompt. A standard user
who cancels it gets inbound Block rules for nvda.exe, and those would silently block the
gatekeeper.

- **Mitigation**: when hosting starts, the add-on reads the firewall rules through the
  `HNetCfg.FwPolicy2` COM API and looks for enabled inbound Block rules whose program is the
  running nvda.exe. Reading works without admin rights (verified during implementation). The COM
  API is used instead of `netsh` because its output does not depend on the Windows display
  language.
- If any are found, it announces this and offers help text explaining how an administrator
  removes them. It never edits the firewall itself.

Not tested: an inbound connection from a second Windows peer, since none was online during the
spike. Covered by quickstart Scenario 1.

Earlier notes kept for reference:

- Known: Tailscale sets its adapter to Private and adds the rule `Tailscale-In`, which allows
  inbound traffic to the Tailscale IP for the private and domain profiles with no program
  restriction (`wgengine/router/osrouter/router_windows.go`, `ifconfig_windows.go`).
- Unknown: whether Windows still shows the "allow app" prompt the first time nvda.exe listens.
  For non-admin users, that prompt creates block rules, which override allow rules.
- **Decision**: Task T001 is a spike on a clean Windows 11 machine, standard user, NVDA 2026.1+.
  Bind a socket in the NVDA Python console to the Tailscale IP on 6838 and connect from a peer.
  - **Go**: no prompt, and the connection succeeds.
  - **No-go fallback 1**: on first enable, guide the user to accept the prompt once. This is
    acceptable only if the prompt appears once and works without admin rights.
  - **No-go fallback 2**: reverse the direction so the controlled computer dials out. Not
    designed in v1.
  - If neither works easily, hosting over Tailscale is dropped, per Constitution III.

## Go/no-go gates (Constitution III)

| Gate | Status |
|------|--------|
| G1 Grants/app caps on the free plan | **Go** (R6) |
| G2 No firewall prompt or admin rights to listen | **Go**: spike T001 (R8); detect existing nvda.exe block rules |
| G3 Controller can list its computers with no extra setup | **Go**: probing needs only the one grant (R6) |
| G4 No NVDA patching needed | **Go** (R1–R3) |
| G5 Non-admin LocalAPI access from Python | **Go**: spike T001, with the CreateFileW SQOS flags (R4) |
