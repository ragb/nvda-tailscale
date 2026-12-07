# Implementation Plan: Add-on items in NVDA's Remote menu

**Branch**: `004-remote-menu` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-remote-menu/spec.md`

## Summary

Move the add-on's four menu items from a "Remote over Tailscale" submenu in Tools to the end of
NVDA's own Remote Access menu, after a separator, shown only while Remote Access runs. NVDA has
no notification for Remote Access starting or stopping (research R1), so the add-on wraps
`_remoteClient.initialize` and `_remoteClient.terminate`: after `initialize` it adds its items,
before `terminate` it removes them (NVDA's `RemoteMenu.terminate` destroys the whole menu, R2).
The wrapping is done by a small NVDA-free helper, installed and removed only by
`nvdaRemoteBridge`, the one module that touches `_remoteClient`. If wrapping is not possible,
the hosting poll (every 5 s) keeps the items in sync. The help gains a short section on why to
use the add-on rather than NVDA's own Connect to a Tailscale address.

## Technical Context

**Language/Version**: Python 3.13 (NVDA 2026.1+)

**Primary Dependencies**: NVDA (`gui`, `wx`, private `_remoteClient`); no new dependencies

**Storage**: None (no new config)

**Testing**: `unittest` for the NVDA-free wrapping helper; manual NVDA test (quickstart.md) for
the menu

**Target Platform**: Windows, NVDA 2026.1 – 2026.3.1

**Project Type**: NVDA add-on (global plugin)

**Performance Goals**: Items present as soon as Remote Access has started (same main-thread
call); fallback within 5 s

**Constraints**: Never prevent Remote Access from starting or stopping; never leave duplicate
items; restore NVDA's functions exactly when the add-on terminates

**Scale/Scope**: 4 menu items and a separator; 2 wrapped functions

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Template conformance**: No layout or tooling change. New module
  `addon/globalPlugins/tailscaleRemote/functionHooks.py` is ordinary add-on code. PASS.
- **II. Verified against NVDA source**: All behaviour cited in research.md at
  `release-2026.1`/`release-2026.3.1`. Private symbols used, new in this feature:
  `_remoteClient.initialize`, `_remoteClient.terminate` (`__init__.py`, wrapped),
  `RemoteClient.menu` (`client.py:67-69`), `RemoteMenu` as a `wx.Menu` attached to Tools
  (`menu.py:19-87`) and destroyed in `RemoteMenu.terminate` (`menu.py:89-112`). PASS.
- **III. Effortless UX (go/no-go)**: GO. Connect and Disconnect live in one menu (SC-001);
  items appear the moment Remote Access is on; nothing to configure. Acceptance criteria are
  the spec's scenarios and SC-001..SC-004. With Remote Access off the add-on is reachable only by
  its gestures, which offer to turn Remote Access on; this is the user's explicit choice.
- **IV. Extend, do not fork**: Integration grows by one point: wrapping two module functions.
  It stays in `nvdaRemoteBridge` (the one module touching `_remoteClient`), is guarded by
  `selfCheck` (now also checks `terminate` and `RemoteClient.menu`), always calls NVDA's
  original, isolates our callbacks with `try/except`, and is undone on terminate (R4, R5). NVDA's
  Remote menu items are not touched; relay-based Remote is unaffected. The bridge docstring's
  "Nothing in NVDA is patched" is updated to name the wrap. PASS (see Complexity Tracking).
- **V. Security**: No network, secret or listener change. PASS.
- **Technical constraints (GUI helpers)**: NVDA has no helper for adding items to another
  component's menu; plain `wx.Menu.AppendSeparator`/`Append`/`AppendCheckItem` and
  `sysTrayIcon.Bind`, exactly as `RemoteMenu` itself does (`menu.py`). Missing helper recorded.
- **Translatable strings**: Item labels keep their translator comments; the help item label
  becomes "Remote over Tailscale &help" for consistency with the category name.

Post-design re-check: unchanged, PASS.

## Project Structure

### Documentation (this feature)

```text
specs/004-remote-menu/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/ui.md
└── tasks.md
```

### Source Code (repository root)

```text
addon/globalPlugins/tailscaleRemote/
├── functionHooks.py      # NEW, NVDA-free: wrap a module function with before/after callbacks; undo
├── nvdaRemoteBridge.py   # watchRemoteAccess()/unwatchRemoteAccess(), remoteMenu(); selfCheck additions
├── __init__.py           # menu items attached to / removed from the Remote menu; _syncMenu
└── hosting.py            # onPoll callback (fallback sync), called on the GUI thread each poll
tests/unit/
└── test_functionHooks.py # NEW
readme.md                 # menu location; "Why not NVDA's own Connect?"
changelog.md
```

**Structure Decision**: Existing single add-on package. The generic wrapping logic is NVDA-free
so it can be unit tested; only `nvdaRemoteBridge` applies it to `_remoteClient`.

## Design

1. `functionHooks.wrapFunction(owner, name, *, before=None, after=None, onError) -> undo`:
   replaces `owner.name` with a wrapper that runs `before()`, the original, then `after()` (only
   if the original returned normally), returning the original's result and re-raising its
   exceptions. Callback exceptions go to `onError` and are otherwise ignored. `undo()` restores
   the original if `owner.name` is still the wrapper, else makes the wrapper pass-through.
2. `nvdaRemoteBridge.watchRemoteAccess(onStarted, onStopping, onStopped) -> bool`: wraps
   `initialize` (after → `onStarted`) and `terminate` (before → `onStopping`, after →
   `onStopped`); returns `False` if the module does not have them. `unwatchRemoteAccess()` undoes
   both. `remoteMenu()` returns `_remoteClient._remoteClient.menu` or `None`.
3. `GlobalPlugin`: `_syncMenu()` is idempotent. It compares the menu it is attached to with
   `remoteMenu()` (when the add-on is active and Remote Access running). If they differ, it
   detaches: it removes its items and unbinds them, and if the old menu was already destroyed it
   just drops its references. It then attaches to the current menu: separator, Connect, Allow
   (checked state from hosting), Policy, Help. `onStarted` → `_syncMenu()` and `hosting.poke()`;
   `onStopping` → `_detachMenu()`; `onStopped` → `hosting.poke()`. `_syncMenu` also runs once
   via `wx.CallAfter` at start-up and, in fallback mode, on every hosting poll.
4. `terminate`: unwatch, then detach.
5. No change to gestures; `_ensureUsable` still offers to turn Remote Access on.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| Wrapping two NVDA functions (a patch, Principle IV) | NVDA offers no notification for Remote Access starting/stopping, and our items must be removed before NVDA destroys its menu (R1, R2) | Polling alone is up to 5 s late and lets NVDA destroy our items; `post_configSave`/`postSave` do not fire reliably (R1) |
