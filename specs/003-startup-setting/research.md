# Research: Allow Control After NVDA Starts

All NVDA references were checked at `release-2026.1` and `release-2026.3.1` in nvaccess/nvda
(Constitution II).

## R1. Settings category

- **Decision**: subclass `gui.settingsDialogs.SettingsPanel` (`title`, `makeSettings(sizer)`,
  `onSave()`), and add it to `gui.settingsDialogs.NVDASettingsDialog.categoryClasses` when the
  plugin loads; remove it in `terminate()`. This is how NVDA's own optional panels are added
  (`categoryClasses.append(...)`, settingsDialogs.py L6180–6191 at 2026.1).
- Controls through `guiHelper.BoxSizerHelper`: one `wx.CheckBox` (NVDA adds checkboxes with
  `addItem`, as in `RemoteSettingsPanel`) and an explanatory `wx.StaticText`.
- **Model**: `RemoteSettingsPanel` has "Automatically &connect after NVDA starts"
  (`[remote][controlServer] autoconnect`), which is separate from connecting now and does not
  connect when checked. This feature follows the same model (spec Assumptions).
- **Alternative rejected**: a checkbox dialog of our own: it would invent UI that NVDA already
  provides (Constitution 1.2.0).

## R2. Configuration and migration

- Feature 001 saves `[tailscaleRemote] allowControl` and the hosting poller reads it, which is
  why Allow control silently resumes after a restart (`hosting.py` `allowControl()`).
- **Decision**:
  - New key `allowControlAtStartup = boolean(default=False)`: the startup option.
  - New key `configVersion = integer(default=0)`.
  - Session state is an in-memory flag on `Hosting`, initialised from `allowControlAtStartup`
    when the plugin starts. The menu and gesture change only that flag (FR-004).
  - Migration (FR-006): at plugin start, if `configVersion < 1`, copy `allowControl` into
    `allowControlAtStartup`, set `allowControl = False` and `configVersion = 1`. The old key
    stays in the spec so that old values can still be read.
- Configuration profiles: the value read at startup is whatever configuration is active when
  the plugin loads (normally the normal configuration), as for NVDA Remote's `autoconnect`.

## R3. Secure screens and inactive add-on

- Unchanged from feature 001: on secure screens the plugin returns before creating `Hosting`,
  so the startup option has no effect there. When the add-on is inactive, the panel is still
  registered and saves the value (spec Edge Cases).
