# Implementation Plan: Allow Control After NVDA Starts

**Branch**: `003-startup-setting` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-startup-setting/spec.md`

## Summary

Split feature 001's single saved "Allow control" flag into:

- a **startup option** in a new "Remote over Tailscale" category of NVDA's Settings, built
  as an NVDA `SettingsPanel` and saved as `allowControlAtStartup`; and
- a **session state** held in memory by `Hosting`, which the menu item and gesture change.

A one-time migration carries `allowControl = True` from 0.2.0 into the startup option, so
helped computers keep working after the update. The status command and help page describe both.

## Technical Context

**Language/Version**: Python 3.13 (NVDA 2026.1+, Constitution 1.2.0).

**Primary Dependencies**: NVDA `gui.settingsDialogs` (`SettingsPanel`,
`NVDASettingsDialog.categoryClasses`), `gui.guiHelper`, `config`. No new packages.

**Storage**: NVDA configuration, section `[tailscaleRemote]` (see [data-model.md](data-model.md)).

**Testing**: the session/startup logic is small and lives in NVDA-facing modules; it is
validated by hand with [quickstart.md](quickstart.md). The existing unit tests must keep passing.

**Target Platform**: Windows, NVDA 2026.1–2026.3.1.

**Project Type**: an extension of the existing NVDA global plugin.

**Performance Goals**: none beyond feature 001 (Allow control starts within one poll, 5 s, of
Tailscale being ready).

**Constraints**: no dialogs at startup (FR-002); the menu never writes the configuration
(FR-004); saving the panel never changes the session (FR-005).

**Scale/Scope**: one panel with one option, about 100 changed lines.

## Constitution Check

*GATE: checked before Phase 0 and re-checked after Phase 1.*

| Principle | Check | Result |
|-----------|-------|--------|
| I. Template conformance | Same package and tooling | Pass |
| II. Verify, don't assume | `SettingsPanel`, `categoryClasses` and Remote Access's `autoconnect` model checked at 2026.1 and 2026.3.1 (research R1) | Pass |
| III. Effortless UX | One checkbox where NVDA users already look; existing users migrated silently | Pass |
| IV. Extend, don't fork | Public settings-panel registration only; no NVDA internals touched | Pass |
| V. Secure by default | Default off; "now" no longer silently becomes "always"; secure screens unchanged | Pass |
| Tech: only new NVDA | No shims | Pass |
| Tech: NVDA GUI helpers | `SettingsPanel` + `BoxSizerHelper` | Pass |

Re-check after Phase 1: no violations. This resolves the Constitution 1.2.0 follow-up on
"Allow control" and feature 002's deferred T026 item.

## Project Structure

### Documentation (this feature)

```text
specs/003-startup-setting/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/ui.md
├── checklists/requirements.md
└── tasks.md            # /speckit-tasks
```

### Source Code (changes to the existing add-on)

```text
addon/globalPlugins/tailscaleRemote/
├── hosting.py          # CHANGED: config keys + migration; session flag `enabled` on Hosting
├── settingsPanel.py    # NEW: TailscaleRemotePanel(SettingsPanel)
└── __init__.py         # CHANGED: config spec, migration call, panel registration, menu/status use session state
readme.md               # CHANGED: "now" vs "when NVDA starts"
changelog.md, buildVars.py  # 2026.12.7
```

**Structure Decision**: the panel is its own module, so `__init__.py` stays a thin wiring
layer. Configuration access stays in `hosting.py`, which already owns it.

## Complexity Tracking

No violations to justify.
