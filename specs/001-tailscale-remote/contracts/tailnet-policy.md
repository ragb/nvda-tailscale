# Contract: Tailnet Policy

A computer is exposed for NVDA Remote only by a grant in the tailnet policy (spec FR-001/FR-002).
The add-on reads these grants. It never writes them.

## Capability

- Name: `ruiandrebatista.com/cap/nvda-remote`. This is a domain the project controls; Tailscale
  requires the `{domain}/{path}` form and reserves `tailscale.com`.
- Value: a list of JSON objects, which Tailscale treats as opaque.

| Field | Type | Default | Meaning |
|-------|------|---------|---------|
| `role` | `"controller"` / `"controllable"` | `"controller"` | See data-model NvdaRemoteGrant |
| `confirm` | bool | `true` | `controller` only: ask the controlled user to accept |

## Rules the add-on relies on

- A `controller` grant has `src` = who may control and `dst` = the computers that may be
  controlled. It MUST include `"ip": ["tcp:6838"]`, the gatekeeper port. Without it the
  gatekeeper is unreachable, and the Tailscale docs say app capabilities apply only where network
  access exists.
- The controlled computer reads the grant with whois on the caller (CapMap = what the caller may
  do to this computer).
- An optional `controllable` grant goes the other way (`src` = controlled computers, `dst` =
  controllers). It is only needed to list offline computers. Give it `"ip": ["icmp"]` (or the
  gatekeeper port) so it has network-level access.

## Examples (paste into the policy file's `grants` array)

Control your own Windows computers without a prompt:

```json
{
  "src": ["autogroup:member"],
  "dst": ["autogroup:self"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": false}]}
}
```

Helpers may control family computers, and the family member must accept:

```json
{
  "src": ["group:helpers"],
  "dst": ["alice@example.com", "bob@example.com"],
  "ip":  ["tcp:6838"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": true}]}
}
```

Optional reverse grant, so helpers see family computers in the list even when they are offline:

```json
{
  "src": ["alice@example.com", "bob@example.com"],
  "dst": ["group:helpers"],
  "ip":  ["icmp"],
  "app": {"ruiandrebatista.com/cap/nvda-remote": [{"role": "controllable"}]}
}
```

## Limits to state in help (FR-014)

- These grants work on all Tailscale plans, including the free Personal plan. Personal allows up
  to 3 groups, so list users directly if you need more.
- `autogroup:self` covers only user-owned devices, not tagged ones.
- Machines shared in from another tailnet need an explicit grant naming them.
- Connections that arrive through a subnet router are refused (spec edge case).
