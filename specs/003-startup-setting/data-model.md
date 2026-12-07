# Data Model: Allow Control After NVDA Starts

## Configuration `[tailscaleRemote]`

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `allowControlAtStartup` | boolean | `False` | Startup option (spec Key Entity "Startup option"); written only by the settings panel and the migration |
| `configVersion` | integer | `0` | `1` once the 0.2.0 → 2026.12.7 migration ran |
| `allowControl` | boolean | `False` | Deprecated (feature 001). Read once by the migration, then set to `False` and never written again |

## Session state

`Hosting.isEnabled: bool`, in memory only (spec Key Entity "Session state").

- Set from `allowControlAtStartup` when `Hosting` is created at plugin start.
- Changed only by `Hosting.setEnabled()` (menu item and gesture).
- Never written to the configuration.

## Migration (runs once, at plugin start, before `Hosting` is created)

```text
configVersion < 1 ─▶ allowControlAtStartup = allowControl
                     allowControl = False
                     configVersion = 1
```
