---

description: "Task list for Allow Control After NVDA Starts"
---

# Tasks: Allow Control After NVDA Starts

**Input**: Design documents from `specs/003-startup-setting/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ui.md, quickstart.md

**Tests**: no new unit tests (plan.md Testing: NVDA-facing logic, validated with quickstart.md).
The existing unit tests must keep passing.

## Format: `[ID] [P?] [Story] Description`

Paths are relative to the repository root; the package is `addon/globalPlugins/tailscaleRemote/`.

---

## Phase 1: Setup

- [X] T001 Confirm the baseline is green: `uv run ruff check .`, `uv run pyright`, `uv run python -m unittest discover -s tests`

---

## Phase 2: Foundational (blocks all stories)

- [X] T002 In addon/globalPlugins/tailscaleRemote/__init__.py add `allowControlAtStartup` and `configVersion` to the `[tailscaleRemote]` config spec, per data-model.md `allowControlAtStartup` and `configVersion` (keep the deprecated `allowControl` key)
- [X] T003 In addon/globalPlugins/tailscaleRemote/hosting.py replace the saved `allowControl()`/`setAllowControl()` with `allowControlAtStartup()`/`setAllowControlAtStartup()` and an in-memory `Hosting.enabled` flag initialised from the startup option, per data-model.md "Session state"; `setEnabled()` and the poller use only `Hosting.enabled` (FR-003, FR-004)

---

## Phase 3: User Story 1 - Allow control whenever NVDA starts (P1) 🎯 MVP

**Independent Test**: quickstart.md Scenario 1 and Scenario 4.

- [X] T004 [US1] Create `TailscaleRemotePanel(SettingsPanel)` in addon/globalPlugins/tailscaleRemote/settingsPanel.py per contracts/ui.md "Settings category": checkbox and explanation through `BoxSizerHelper`, `onSave()` writes only `allowControlAtStartup` (FR-001, FR-005, FR-008)
- [X] T005 [US1] Register the panel in `NVDASettingsDialog.categoryClasses` in `GlobalPlugin.__init__` and remove it in `terminate()` in addon/globalPlugins/tailscaleRemote/__init__.py, also when the add-on is inactive but not on secure screens (research R1, R3)

---

## Phase 4: User Story 2 - Allow control only for now (P2)

**Independent Test**: quickstart.md Scenario 2.

- [X] T006 [US2] In addon/globalPlugins/tailscaleRemote/__init__.py make the menu item check state and `toggleAllowControl()` use `Hosting.enabled`, and say "Allowing control over Tailscale until NVDA restarts" when the startup option is unchecked (contracts/ui.md "Menu item and gesture")

---

## Phase 5: User Story 3 - Existing users keep working (P3)

**Independent Test**: quickstart.md Scenario 3.

- [X] T007 [US3] Add `migrateConfig()` in addon/globalPlugins/tailscaleRemote/hosting.py per data-model.md "Migration", and call it in `GlobalPlugin.__init__` before `Hosting` is created in addon/globalPlugins/tailscaleRemote/__init__.py (FR-006)

---

## Phase 6: Polish & Cross-Cutting

- [X] T008 Add "Allowed automatically when NVDA starts." to the status command in addon/globalPlugins/tailscaleRemote/__init__.py (FR-009)
- [X] T009 [P] Update readme.md: "Let others control this computer" explains the menu toggle (until NVDA restarts) and the Settings option; update the feature 001 UI contract in specs/001-tailscale-remote/contracts/ui.md to point to this feature
- [X] T010 [P] Add a 2026.12.7 entry to changelog.md and set `addon_version` and `addon_changelog` in buildVars.py
- [X] T011 Run ruff, ruff format check, pyright, the unit tests, `uv run scons` and `uv run scons pot`; check every new string has a translator comment
- [X] T012 Manual validation by the user: quickstart.md Scenarios 1–4

---

## Dependencies & Execution Order

- T001 → T002 → T003 → stories. US1 (T004–T005), US2 (T006) and US3 (T007) all need T003.
- T005, T006, T007 and T008 all edit `__init__.py`, so they run in sequence.
- T009 and T010 can run in parallel with each other.

## Implementation Strategy

All stories ship together in 2026.12.7: Story 2 changes the meaning of the existing menu item, and
Story 3 keeps existing users working, so releasing Story 1 alone would break them.

## Phase 7: Convergence

- [X] T013 Set `panelDescription` on `TailscaleRemotePanel` in addon/globalPlugins/tailscaleRemote/settingsPanel.py to the explanation and show it with a `wx.StaticText` at the top of the panel, as NVDA's own panels do, so NVDA announces it as the category's description when the user moves into the category; update specs/003-startup-setting/contracts/ui.md to match, per FR-008 and FR-007 (partial)
