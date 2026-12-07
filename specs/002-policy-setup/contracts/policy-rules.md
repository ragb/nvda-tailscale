# Contract: Generated Policy Rules

These rules must match feature 001's [tailnet-policy contract](../../001-tailscale-remote/contracts/tailnet-policy.md)
exactly. Constants are imported from feature 001's code and never duplicated:
`grants.CAPABILITY` and `gatekeeper.GATEKEEPER_PORT`.

## scope = self

```hujson
// Added by Remote over Tailscale (NVDA add-on): control your own computers
{
	"src": ["autogroup:member"],
	"dst": ["autogroup:self"],
	"ip":  ["tcp:6838"],
	"app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": false}]},
},
```

The `self` scope needs no reverse rule for offline listing, because `autogroup:self` already makes
each user's own computers visible. If `listOffline` is set, a reverse rule with the same
`src`/`dst` and `{"role": "controllable"}` is added, using `"ip": ["icmp"]`.

## scope = helpers

```hujson
// Added by Remote over Tailscale (NVDA add-on): helpers may control these people's computers
{
	"src": ["helper1@example.com", "helper2@example.com"],
	"dst": ["mum@example.com"],
	"ip":  ["tcp:6838"],
	"app": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": true}]},
},
```

If `listOffline` is set, the reverse rule is also added:

```hujson
{
	"src": ["mum@example.com"],
	"dst": ["helper1@example.com", "helper2@example.com"],
	"ip":  ["icmp"],
	"app": {"ruiandrebatista.com/cap/nvda-remote": [{"role": "controllable"}]},
},
```

## Formatting

- Tab indentation, with a trailing comma after each grant. HuJSON allows trailing commas, and
  they make pasting into any position safe.
- The clipboard text (Story 1) is exactly the grant objects above, with the leading comment. It
  is meant to go inside the existing `"grants": [ … ]`. If the policy has no `grants`, the paste
  instructions say to add `"grants": [` and `],` around it, and the help shows a full example.

## Equivalence (FR-009, used by "Apply it for me")

An existing grant counts as equivalent to a generated grant when all of these hold:

- `set(src)` and `set(dst)` are equal (string comparison, case-insensitive for emails).
- `ip` contains `tcp:6838`, `tcp:*` or `*` (for a controller rule), or anything at all (for
  a reverse rule).
- `app[CAPABILITY]` contains a value with the same role, where an absent role means
  controller, and with the same effective `confirm`.

Only generated grants without an equivalent are inserted. If none remain, the outcome is
`alreadyPresent`.
