# Contract: User Interface (Startup Option)

All strings translatable. NVDA helpers only (Constitution 1.2.0).

## Settings category: `SettingsPanel` subclass, title "Remote over Tailscale"

| Control | Type | Notes |
|---------|------|-------|
| Description | `panelDescription` + `wx.StaticText` at the top | "When Allow control over Tailscale when NVDA starts is checked, people allowed by your tailnet policy can control this computer whenever NVDA is running. This takes effect the next time NVDA starts. To allow control right now, use Allow control over Tailscale in the Tools menu." NVDA announces it when the user moves into the category |
| "Allow control over Tailscale when NVDA &starts" | `wx.CheckBox` via `BoxSizerHelper.addItem` | Initial value from `allowControlAtStartup`; saved in `onSave()` |

Saving never changes the current session (FR-005).

## Menu item and gesture (changed meaning)

- "Allow control over Tailscale" (checkable menu item) and its gesture now show and change the
  **current session** only (FR-004).
- When turned on while the startup option is unchecked, the spoken message adds: "until NVDA
  restarts" ("Allowing control over Tailscale until NVDA restarts").

## Status command

After the hosting status, add "Allowed automatically when NVDA starts." when the startup option
is checked (FR-009).
