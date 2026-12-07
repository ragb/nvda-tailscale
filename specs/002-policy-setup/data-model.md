# Data Model: Set Up Tailnet Policy

Everything here is in memory for a single run of the command. Nothing is persisted.

## AccessPlan

The user's answers (spec Key Entity "Access plan").

| Field | Type | Rules |
|-------|------|-------|
| `scope` | `"self"` / `"helpers"` | Required |
| `confirm` | bool | Default `True` for `helpers`, `False` for `self` |
| `helpers` | tuple[str, ...] | Login emails or `tag:` names. Required, with at least 1, when `scope == "helpers"`; must be empty for `self` |
| `helped` | tuple[str, ...] | Login emails or `tag:` names. Required, with at least 1, when `scope == "helpers"`; must not overlap `helpers` |
| `listOffline` | bool | Default `False`. Adds the reverse `controllable` rule |

Validation:
- Each entry is either `tag:<name>` (lowercase letters, digits and `-`) or contains exactly one
  `@` with non-empty parts.
- Duplicates are removed while keeping order.
- `autogroup:*` is never accepted as free text. `self` scope uses `autogroup:member` →
  `autogroup:self`.

## GeneratedRuleSet

| Field | Type | Notes |
|-------|------|-------|
| `grants` | list[dict] | 1 or 2 grant objects; see [contracts/policy-rules.md](contracts/policy-rules.md) |
| `text` | str | HuJSON snippet with the leading comment, ready to paste inside `"grants": [ … ]` |

The spoken summary is built in the UI module from the AccessPlan, because it needs translation.

## PolicySnapshot

| Field | Type | Notes |
|-------|------|-------|
| `text` | str | Raw HuJSON exactly as returned |
| `etag` | str | From the `ETag` response header; sent back as `If-Match` |
| `externallyManaged` | bool | From settings `aclsExternallyManagedOn` |
| `externalLink` | str or None | From settings `aclsExternalLink` |

## ApplyOutcome

An enum with a detail string. Each value maps to one spoken message in
[contracts/ui.md](contracts/ui.md).

`applied`, `alreadyPresent`, `cancelled`, `externallyManaged`, `invalidToken` (401),
`forbidden` (403), `conflict` (412), `validationFailed` (400 or a validate message),
`tailnetNotFound` (404), `rateLimited` (429), `networkError`, `unknownResult` (connection lost
during save), `serverError` (5xx or anything else).

State flow for "Apply it for me":

```text
token entered ─▶ read settings ─▶ externallyManaged? ─yes─▶ externallyManaged (offer copy-paste)
                      │no
                      ▼
               read policy (text, etag) ─▶ equivalent grants present? ─yes─▶ alreadyPresent
                      │no
                      ▼
               insert grants ─▶ validate ─fail─▶ validationFailed
                      │ok
                      ▼
               confirm with user ─no─▶ cancelled
                      │yes
                      ▼
               save with If-Match ─412─▶ conflict (offer: start again from the new policy)
                      │200
                      ▼
               compare response to sent text ─▶ applied (warn if different)
```

The token is a local variable of the apply function. It is passed to each request and then
dropped. It is never stored in an attribute, the configuration or the log.
