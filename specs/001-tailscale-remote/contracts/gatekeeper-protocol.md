# Contract: Gatekeeper Protocol

The gatekeeper is the add-on's listener on the controlled computer. It is the only thing reachable
from the tailnet; NVDA's own relay server listens on loopback only.

## Listener

- Port: **TCP 6838** on each Tailscale address of this computer (IPv4 and IPv6). It is not 6837,
  so it never conflicts with NVDA's own "host a session" server, which binds 6837 on all
  interfaces.
- It is bound only while `allowControl` is on and Tailscale is `running` (data-model
  HostingState). It is rebound when Tailscale addresses change.
- On every accepted connection the gatekeeper first calls Tailscale whois on the peer address. If
  whois fails, the peer is not a tailnet node, the node is shared in from another tailnet without
  an explicit grant, or no `controller` grant applies, the socket is closed. A preflight
  connection gets a `refuse` message before the close.

## Demultiplexing

It peeks at the first byte:

- `0x16` (TLS handshake record) means an **NVDA Remote connection**. See "Relay" below.
- `{` means a **preflight** request. See below.
- Anything else, or nothing within 10 s: the socket is closed.

## Preflight (plain JSON lines over the tailnet; WireGuard encrypts the link)

Request from the controller's add-on, as one line terminated by `\n`, at most 4 KiB:

```json
{"type": "nvts_hello", "version": 1}
```

A **probe** request is used to build the computer list. It never shows a prompt or reveals the
channel key:

```json
{"type": "nvts_probe", "version": 1}
```

The answer is `{"type": "nvts_available", "version": 1, "host": "<display name>", "busy": false}`
if the caller has a `controller` grant, otherwise `nvts_refuse` with `not_permitted`. The socket
is then closed.

Responses to `nvts_hello`, as one line each:

| Message | Meaning |
|---------|---------|
| `{"type": "nvts_pending"}` | Consent prompt shown on the controlled computer. Sent immediately when `confirm` is true; the final answer follows. |
| `{"type": "nvts_admit", "version": 1, "port": 6838, "channel": "<key>", "host": "<display name>"}` | Admitted. The caller may now open NVDA Remote on the same port with this channel key, as leader. |
| `{"type": "nvts_refuse", "reason": "<code>"}` | Refused. Codes: `not_permitted`, `declined`, `timeout` (30 s consent), `busy` (this computer is already in another Remote session it does not own), `unsupported_version`. |

Unknown fields are ignored. A higher `version` from the client is answered with
`unsupported_version` only if the server cannot speak any version the client lists. v1 has a
single version.

## Relay

- A TLS connection is relayed only if its peer address has a live admission (data-model
  `admissions`) and a fresh whois still maps the address to the same node with a `controller`
  grant. Otherwise the socket is closed.
- Relaying copies bytes in both directions to NVDA's `LocalRelayServer` on
  `127.0.0.1:<localServerPort>`. The gatekeeper never terminates TLS: the TLS session runs
  between NVDA on the controller and NVDA's relay server on the controlled computer.
- When either side closes, both are closed.

## Controller side

1. Send preflight to `<target Tailscale IP>:6838`, then wait up to 40 s (30 s consent plus
   margin). Announce "waiting for <host> to accept" on `nvts_pending`.
2. On `nvts_admit`, call NVDA `RemoteClient.connect(ConnectionInfo(hostname=<IP>, port=6838,
   key=<channel>, mode=LEADER, insecure=True))`.
3. On `nvts_refuse` or a connection error, announce the mapped FR-010 reason and do not start
   NVDA Remote.

`insecure=True` with no trusted fingerprint skips certificate checks without prompting
(`transport.py`, `TCPTransport.run` / `createOutboundSocket`, NVDA 2026.3.1). This is safe
because the peer has already been authenticated by WireGuard node keys and whois.
