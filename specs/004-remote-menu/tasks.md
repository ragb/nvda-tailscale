# Tasks: Add-on items in NVDA's Remote menu

**Input**: Design documents from `specs/004-remote-menu/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ui.md, quickstart.md

**Tests**: Unit tests for the NVDA-free wrapping helper (the menu itself is tested by hand,
quickstart.md).

## Phase 1: Setup

- [X] T001 Confirm the baseline passes (`uv run python -m unittest discover -s tests`, `uv run ruff check .`, `uv run pyright`) before changes

## Phase 2: Foundational (blocks all stories)

- [X] T002 [P] Write tests for wrapping a module function (before/after order, after skipped when the original raises, original's result and exceptions passed through, callback errors go to onError and never stop the original, undo restores the original, undo after another wrapper makes ours pass-through) in tests/unit/test_functionHooks.py
- [X] T003 Implement `wrapFunction(owner, name, *, before, after, onError) -> undo` in addon/globalPlugins/tailscaleRemote/functionHooks.py (NVDA-free, per research R4/R5) so T002 passes
- [X] T004 Add `watchRemoteAccess(onStarted, onStopping, onStopped) -> bool`, `unwatchRemoteAccess()` and `remoteMenu()` to addon/globalPlugins/tailscaleRemote/nvdaRemoteBridge.py using functionHooks; extend `selfCheck` for `terminate`; update the module docstring to name the wrap with NVDA citations (research R1–R3, data-model.md RemoteAccessWatch)

## Phase 3: User Story 1 - Connect and disconnect from one menu (P1) 🎯 MVP

**Goal**: The add-on's items are at the end of NVDA's Remote menu; no Tools submenu.

**Independent Test**: quickstart.md Scenario 1.

- [X] T005 [US1] Replace `_createMenu` with `_attachMenu(menu)`/`_detachMenu()`/`_syncMenu()` in addon/globalPlugins/tailscaleRemote/__init__.py: separator plus Connect, Allow (checkable), Policy, Help appended to the Remote menu and bound on sysTrayIcon; detach removes, unbinds and destroys them, and tolerates an already-destroyed menu (data-model.md MenuAttachment; contracts/ui.md)
- [X] T006 [US1] Rename the help item label to "Remote over Tailscale &help" with its translator comment, and keep the Allow item's check mark in sync in `_onHostingStatusChanged` when attached, in addon/globalPlugins/tailscaleRemote/__init__.py
- [X] T007 [US1] Remove the Tools submenu creation and its teardown from `GlobalPlugin.__init__`/`terminate` in addon/globalPlugins/tailscaleRemote/__init__.py; update the class docstring

## Phase 4: User Story 2 - Items follow Remote Access on and off (P1)

**Goal**: Items appear when Remote Access starts and are removed before it stops; never
duplicated; fallback via the hosting poll.

**Independent Test**: quickstart.md Scenario 2.

- [X] T008 [US2] In addon/globalPlugins/tailscaleRemote/__init__.py, call `watchRemoteAccess` in `__init__` when the add-on is active (onStarted → `_syncMenu` + `hosting.poke`, onStopping → `_detachMenu`, onStopped → `hosting.poke`), sync once via `wx.CallAfter`, and on `terminate` unwatch then detach (FR-004, FR-005, FR-008)
- [X] T009 [US2] Add an `onPoll` callback to `Hosting` called on the GUI thread at each reconcile in addon/globalPlugins/tailscaleRemote/hosting.py, and use it for `_syncMenu` only when watching failed (FR-007)

## Phase 5: User Story 3 - Gestures with Remote Access off (P2)

**Goal**: Gestures unchanged; after "turn it on?" → Yes the items appear.

**Independent Test**: quickstart.md Scenario 3.

- [X] T010 [US3] Verify `_offerEnableRemote` in addon/globalPlugins/tailscaleRemote/__init__.py goes through the wrapped `initialize` (nvdaRemoteBridge.enableRemote) so the items appear, and that `_ensureUsable` still guards the gestures; adjust if not

## Phase 6: Polish & Cross-Cutting

- [X] T011 [P] Update readme.md: "Use" names Tools → Remote Access and says items appear only while Remote Access is on; add a short "Why not NVDA's own Connect?" section (FR-012, FR-013, research R6)
- [X] T012 [P] Add changelog entries for the menu move in changelog.md
- [X] T013 Run unittest, ruff, pyright, check every new string has a translator comment (`uv run scons pot`), build with `uv run scons` and open the installer
- [X] T014 Manual validation: quickstart.md Scenarios 1–4 with NVDA and speech (user)

## Dependencies

- T001 → T002 → T003 → T004 → US1 (T005–T007) → US2 (T008–T009) → US3 (T010) → Polish.
- T011 and T012 can run any time after T004.

## Parallel Opportunities

- T002 alongside T001; T011 and T012 together.

## Implementation Strategy

MVP is US1 + US2 together (US1 alone would leave items lost after Remote Access is turned off
and on). US3 is a verification of existing behaviour.

## Phase 7: Change requested during implementation

- [X] T015 [US1] Put the four items in a "&Tailscale" submenu at the end of the Remote menu instead of directly in it (spec FR-001 as amended), in addon/globalPlugins/tailscaleRemote/__init__.py; update contracts/ui.md, quickstart.md, readme.md and changelog.md

## Phase 8: Convergence

- [X] T016 Log once when Remote Access is running but NVDA's Remote menu cannot be found, in `_syncMenu` in addon/globalPlugins/tailscaleRemote/__init__.py per Edge Cases / plan: Constitution IV guard (partial)
- [X] T017 Record that addon/installTasks.py (ask before installing without Tailscale) and the gatekeeper accept-loop fix in addon/globalPlugins/tailscaleRemote/gatekeeper.py are separate user-requested changes outside this feature, listed in changelog.md per spec scope (unrequested)
