# Feature Specification: Allow Control After NVDA Starts

**Feature Branch**: `003-startup-setting`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Add a 'Remote over Tailscale' category to NVDA's Settings dialog
with an option 'Allow control over Tailscale after NVDA starts', like NVDA Remote Access's
'Automatically connect after NVDA starts'. Today the Allow control menu toggle is persisted and
silently resumes on startup; separate the two: the menu item/gesture turns allowing control on
or off for now, and the settings option decides whether it is turned on automatically when NVDA
starts. Existing users who had Allow control on keep it on at startup. Use NVDA's SettingsPanel
and helpers (Constitution 1.2.0); this also resolves the deferred feature 001 follow-up about
moving Allow control into a settings panel."

## Context

In feature 001, "Allow control over Tailscale" is a checkable menu item and a gesture. Its
state is saved, so after NVDA restarts the computer quietly allows control again. Nothing in
NVDA's Settings tells the user this will happen. NVDA's own Remote Access puts the equivalent
choice in its Settings category ("Automatically connect after NVDA starts"), separate from
connecting now. This feature makes Remote over Tailscale work the same way, so the startup
behaviour is visible and chosen on purpose (Constitution III and V).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Choose to allow control whenever NVDA starts (Priority: P1)

A person who is helped regularly, for example a family member, wants their helpers to be able
to connect at any time without anyone at this computer doing anything. They open NVDA's
Settings, go to the "Remote over Tailscale" category, check "Allow control over Tailscale after
NVDA starts", and press OK. From then on, each time NVDA starts, this computer allows control
over Tailscale, as permitted by the tailnet policy.

**Why this priority**: This is what the user asked for, and the main reason to allow control
at all for unattended help.

**Independent Test**: Check the option, restart NVDA, and confirm that the status command says
"Allowing control over Tailscale" and that a permitted helper can connect without touching this
computer.

**Acceptance Scenarios**:

1. **Given** the option is checked, **When** NVDA starts, **Then** this computer allows
   control over Tailscale without any user action.
2. **Given** the option is unchecked, **When** NVDA starts, **Then** this computer does not
   allow control until the user turns it on from the menu or gesture.
3. **Given** the Settings dialog is open, **When** the user moves to the "Remote over
   Tailscale" category, **Then** the option is announced with its label and checked state,
   like any other NVDA setting.

---

### User Story 2 - Allow control only for now (Priority: P2)

A person wants someone to help them once. They turn on "Allow control over Tailscale" from
the Tools menu (or its gesture). Allowing control lasts until they turn it off or NVDA
restarts. After a restart, it is off again unless the startup option is checked.

**Why this priority**: It separates "now" from "always", which is the core of the change, and
it is the safer default for occasional help.

**Independent Test**: With the startup option unchecked, turn on Allow control from the menu,
restart NVDA, and confirm that it is off.

**Acceptance Scenarios**:

1. **Given** the startup option is unchecked, **When** the user turns on Allow control from
   the menu and then restarts NVDA, **Then** Allow control is off after the restart.
2. **Given** the startup option is checked, **When** the user turns Allow control off from the
   menu, **Then** it stays off for the rest of this NVDA session, and is on again after the
   next restart.
3. **Given** the user turns Allow control on or off from the menu or gesture, **Then** the
   startup option in Settings is not changed.

---

### User Story 3 - Keep working for existing users (Priority: P3)

A person who used version 0.2.0 or earlier with Allow control on updates the add-on. Their
computer keeps allowing control when NVDA starts, as before, and the new Settings option shows
as checked.

**Why this priority**: Existing helped computers must not silently stop accepting help after
an update.

**Independent Test**: With Allow control on in the old version, install the new version,
restart NVDA, and confirm that control is allowed and the startup option is checked.

**Acceptance Scenarios**:

1. **Given** Allow control was on before updating, **When** NVDA starts with the new version,
   **Then** control is allowed and the startup option is checked.
2. **Given** Allow control was off before updating, **When** NVDA starts with the new version,
   **Then** control is not allowed and the startup option is unchecked.

---

### Edge Cases

- NVDA runs on a secure screen (sign-in or UAC screen): control is never allowed there,
  whatever the option says, as in feature 001.
- NVDA Remote Access is turned off in NVDA's settings when NVDA starts with the startup option
  checked: the add-on behaves as when Allow control is turned on today, waiting and explaining
  in the status command, without showing a dialog at startup.
- Tailscale is not running or not signed in at startup: Allow control waits and starts working
  once Tailscale is ready, without dialogs at startup.
- The user checks the startup option while Allow control is currently off: the current session
  is not changed; the option applies from the next start. The option's description says so.
- The user unchecks the startup option while Allow control is on: control stays allowed for
  the rest of this session, and is off after the next restart.
- Portable copies and multiple Windows accounts: each NVDA configuration has its own setting.
- The add-on is inactive (unsupported NVDA internals): the Settings category is still shown,
  and the option is saved, but it has no effect until the add-on can work.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: NVDA's Settings dialog MUST have a "Remote over Tailscale" category containing a
  checkbox "Allow control over Tailscale when NVDA starts", unchecked by default.
- **FR-002**: When NVDA starts with the option checked, the add-on MUST allow control over
  Tailscale automatically, with the same checks and permissions as turning it on from the menu
  (feature 001), and MUST NOT show any dialog at startup.
- **FR-003**: When NVDA starts with the option unchecked, the add-on MUST NOT allow control
  until the user turns it on.
- **FR-004**: The menu item and gesture "Allow control over Tailscale" MUST change only the
  current NVDA session. They MUST NOT change the startup option.
- **FR-005**: Changing the startup option MUST NOT change whether control is allowed in the
  current session.
- **FR-006**: On the first start after updating, users whose saved Allow control state was on
  MUST get the startup option checked; everyone else MUST get it unchecked. This happens once.
- **FR-007**: The category MUST look and behave like NVDA's own settings categories: keyboard
  operable, announced by NVDA, translatable, and saved with NVDA's configuration. Because it
  only matters at startup, the value in effect when NVDA starts is the one used.
- **FR-008**: The category MUST briefly explain the option, including that it applies from the
  next start and that the tailnet policy still decides who may connect.
- **FR-009**: The help page and the status command MUST reflect the new behaviour: the help
  explains both "now" and "when NVDA starts", and the status says when control is allowed
  automatically at startup.

### Key Entities

- **Startup option**: whether to allow control over Tailscale each time NVDA starts. Saved in
  NVDA's configuration.
- **Session state**: whether this computer allows control right now. Not saved; starts from the
  startup option each time NVDA starts.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can find and turn on the startup option from NVDA's Settings, using only
  speech and the keyboard, in under 1 minute.
- **SC-002**: In testing, with the option checked, a permitted helper can connect after every
  NVDA restart (10 of 10) with no action on the controlled computer.
- **SC-003**: In testing, with the option unchecked, control is never allowed after a restart
  (10 of 10), even if it was turned on from the menu before the restart.
- **SC-004**: 100% of users who had Allow control on before updating still allow control after
  the update, without changing anything.

## Assumptions

- The startup option follows NVDA Remote Access's model, where "Automatically connect after NVDA
  starts" is separate from connecting now and does not connect immediately when checked.
- Only one option is needed in the category for now. Other add-on settings may be added to the
  same category later.
- The menu item stays a checkable item showing the current session state, so users can see and
  change it quickly. Feature 001's gesture for it is kept (user decision, 2026-12-07).
- This resolves the deferred follow-up from Constitution 1.2.0 and feature 002's T026: the
  persistent choice moves into a settings panel, and the menu keeps the quick "now" toggle.
