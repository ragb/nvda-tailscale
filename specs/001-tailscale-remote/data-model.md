# Data Model: NVDA Remote over Tailscale

All entities are in memory unless marked **persisted**. Nothing is stored about peers between
NVDA sessions except the local availability setting.

## TailscaleState

Snapshot of the local Tailscale client, refreshed on demand and while dialogs are open.

| Field | Type | Notes |
|-------|------|-------|
| `availability` | enum | `notInstalled`, `notRunning`, `inUseByOtherUser`, `needsLogin`, `needsMachineAuth`, `stopped`, `starting`, `running`, `apiError` |
| `authURL` | str or None | Login URL when `needsLogin` |
| `selfNode` | TailnetComputer or None | This computer, when `running` |
| `keyExpired` | bool | From self node; reported as its own failure state (FR-013) |

Derivation: pipe missing → `notInstalled` (or `notRunning` if the Tailscale service exists);
HTTP 401/403 with "already in use" → `inUseByOtherUser`; otherwise map `BackendState`.

## TailnetComputer

| Field | Type | Notes |
|-------|------|-------|
| `stableID` | str | Tailscale stable node ID; identity key |
| `displayName` | str | Host name as shown in Tailscale |
| `dnsName` | str | MagicDNS name without trailing dot |
| `addresses` | list[str] | Tailscale IPv4 first, then IPv6 |
| `os` | str | Only `windows` peers are candidates |
| `owner` | str | User display name / login, or tag list for tagged nodes |
| `online` | bool | |
| `isShared` | bool | Shared in from another tailnet |

## NvdaRemoteGrant

Parsed value of the custom app capability `ruiandrebatista.com/cap/nvda-remote` (name is a
constant; see [contracts/tailnet-policy.md](contracts/tailnet-policy.md)). A capability value is a
list of parameter objects; several grants can apply to one pair of machines.

| Field | Type | Notes |
|-------|------|-------|
| `role` | `"controller"` (default when absent) or `"controllable"` | `controller`: the caller may control this computer. `controllable`: optional reverse grant that lets the controller list this computer while it is offline. |
| `confirm` | bool, default `true` | Only meaningful for `controller`; whether the controlled user must accept |

Merge rule when several values apply: `controller` is granted if any value grants it; `confirm`
is `false` only if every `controller` value says `false` (safest wins). Unknown fields are
ignored; a value with an unknown `role` is ignored.

## ControllableComputer (list entry)

A `TailnetComputer` that is listed for the current user. A computer qualifies in either of two
ways:

1. **Probe (primary):** it is online and Windows, and its gatekeeper answers `nvts_probe` with
   `nvts_available`. Probes run in parallel with a 2 s timeout. A machine whose policy blocks the
   port times out silently and is not listed.
2. **Reverse grant (optional, only for listing offline machines):** whois on its address shows a
   `controllable` value. Such machines are listed as offline, or as "not allowing control" when
   they are online but the probe fails.

Fields added to TailnetComputer: `available` (probe answered), `busy`. Online and available
entries are sorted first, then by `displayName`.

## IncomingConnection

| Field | Type | Notes |
|-------|------|-------|
| `peerAddress` | (ip, port) | From the accepted socket |
| `caller` | TailnetComputer + user display name | From whois |
| `grant` | NvdaRemoteGrant or None | From whois CapMap |
| `state` | enum | see transitions |

State transitions:

```text
accepted ──whois fails / not tailnet / no controller grant──▶ refused (logged)
accepted ──grant ok, confirm=false──────────────────────────▶ admitted
accepted ──grant ok, confirm=true──▶ awaitingConsent
awaitingConsent ──user accepts──▶ admitted
awaitingConsent ──user declines / 30 s timeout──▶ refused (logged)
admitted ──either side closes──▶ closed
```

The transitions above run during the **preflight** request. `admitted` returns the channel key to
the caller and records an admission. A later TLS (NVDA Remote) connection from the same tailnet
address is re-checked with whois (same node, grant still present, admission not expired) and
then relayed byte-for-byte to NVDA's loopback relay server; nothing reaches NVDA before that.

## HostingState

| Field | Type | Notes |
|-------|------|-------|
| `allowControl` | bool, **persisted**, default `false` | `config.conf["tailscaleRemote"]["allowControl"]` |
| `listening` | bool | Gatekeeper bound to the Tailscale address(es) |
| `boundAddresses` | list[str] | Rebound when Tailscale addresses change |
| `localServerPort` | int | Ephemeral loopback port of NVDA's relay server |
| `channelKey` | str | Random (32 bytes, url-safe) per hosting start; handed only to callers admitted by the preflight (see [contracts/gatekeeper-protocol.md](contracts/gatekeeper-protocol.md)), so other local processes cannot join the loopback server |
| `admissions` | dict[ip → expiry] | Callers admitted by preflight; their TLS connections are relayed. Entry lasts 60 s for the first connection, then for the life of the session (reconnects allowed while the session lives) |

Transitions: `allowControl` on + Tailscale `running` → start local relay server on loopback,
connect this NVDA as follower to it, bind gatekeeper. Tailscale stops, `allowControl` off, NVDA
Remote disabled, or another Remote session starts → tear down in reverse order and announce.

## Session (controller side)

Wraps NVDA's own leader session. The add-on only records which `TailnetComputer` it targets so
it can announce "connected to <displayName>" and map failures to FR-010 reasons.
