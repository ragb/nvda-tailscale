# Data Model: Add-on items in NVDA's Remote menu

No stored data. Runtime state only.

## MenuAttachment (in `GlobalPlugin`)

| Field | Meaning |
|-------|---------|
| `remoteMenu` | The NVDA Remote menu the items are in, or `None` when not attached |
| `items` | The separator and the Tailscale submenu item added to the Remote menu; empty when not attached |
| `boundIDs` | IDs of the four submenu items whose handlers are bound on the system tray icon |
| `allowItem` | The Allow control item, to update its check mark; `None` when not attached |

Rules:

- Attached only while the add-on is active (`_inactiveReason is None`) and Remote Access runs.
- At most one attachment; `remoteMenu` is always the menu currently held by NVDA's
  `RemoteClient`, or `None` (FR-006).
- Detached before NVDA's `RemoteMenu.terminate` runs (FR-005) or, in the fallback, as soon as
  the menu it points at is no longer NVDA's current one.

## RemoteAccessWatch (in `nvdaRemoteBridge`)

| Field | Meaning |
|-------|---------|
| `undo` | Functions restoring `_remoteClient.initialize`/`terminate`; empty when not watching |

States: not watching → watching (`watchRemoteAccess` succeeded) → not watching
(`unwatchRemoteAccess`). If `watchRemoteAccess` fails, the plugin uses the poll fallback (FR-007).
