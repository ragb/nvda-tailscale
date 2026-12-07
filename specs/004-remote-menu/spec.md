# Feature Specification: Add-on items in NVDA's Remote menu

**Feature Branch**: `004-remote-menu`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Move the add-on's menu from NVDA's Tools menu into NVDA's Remote Access menu (Tools > Remote), shown only while Remote Access is on. Add a separator and the add-on's items at the end of the Remote menu so connecting over Tailscale sits next to NVDA's own Connect/Disconnect item; no Remote over Tailscale submenu in Tools any more. When Remote Access is off, the add-on shows no menu items at all. NVDA has no extension point for Remote Access starting/stopping, so the add-on follows NVDA starting and stopping Remote Access itself; if NVDA's internals don't match, it falls back to its existing periodic check. Gestures keep working regardless of menu placement."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Connect and disconnect from one menu (Priority: P1)

A helper opens NVDA's Remote menu. Below NVDA's own items they find "Connect to a Tailscale
computer…". They connect, and when done they open the same Remote menu and choose NVDA's
Disconnect, which is now at the top of the same menu they connected from.

**Why this priority**: This is the inconsistency the user reported: connecting was in one menu
and disconnecting in another.

**Independent Test**: With Remote Access on, open Tools → Remote; the add-on's items are at the
end, after a separator; connect to a computer, reopen Tools → Remote and disconnect.

**Acceptance Scenarios**:

1. **Given** Remote Access is on, **When** the user opens Tools → Remote, **Then** NVDA's own
   items come first, followed by a separator and a Tailscale submenu with: Connect to a
   Tailscale computer…, Allow control over Tailscale (checkable), Set up tailnet policy…, Remote
   over Tailscale help.
2. **Given** Remote Access is on, **When** the user opens Tools, **Then** there is no separate
   "Remote over Tailscale" submenu.
3. **Given** a session started from "Connect to a Tailscale computer…", **When** the user opens
   Tools → Remote, **Then** NVDA's Disconnect item ends that session.
4. **Given** the add-on's items are in the Remote menu, **When** the user turns Allow control on
   or off by gesture, **Then** the check mark on Allow control over Tailscale follows.

---

### User Story 2 - Items follow Remote Access being turned on and off (Priority: P1)

The user turns Remote Access off in NVDA's settings. The Remote menu disappears and with it the
add-on's items; nothing of the add-on remains in Tools. Later they turn Remote Access back on;
the Remote menu returns with the add-on's items, without restarting NVDA.

**Why this priority**: Without this, items would vanish for good after Remote Access is turned
off and on, or the add-on would offer actions that cannot work.

**Independent Test**: Turn Remote Access off in Settings and press OK; check Tools has no Remote
and no add-on items. Turn it on again and press OK; check Tools → Remote has the add-on's items
exactly once.

**Acceptance Scenarios**:

1. **Given** Remote Access is on, **When** the user turns it off in NVDA's settings, **Then** the
   add-on's items are gone along with NVDA's Remote menu, and no error is logged.
2. **Given** Remote Access is off, **When** the user turns it on in NVDA's settings, **Then**
   the add-on's items appear in the new Remote menu as soon as the settings are applied.
3. **Given** Remote Access is turned off and on several times, **When** the user opens Tools →
   Remote, **Then** each add-on item appears exactly once.
4. **Given** NVDA starts with Remote Access on, **When** the user opens Tools → Remote, **Then**
   the add-on's items are there.
5. **Given** NVDA starts with Remote Access off, **When** the user opens Tools, **Then** no
   add-on menu items are shown.

---

### User Story 3 - Gestures keep working with Remote Access off (Priority: P2)

A user with Remote Access off presses the gesture for Allow control. The add-on offers to turn
Remote Access on, as before. Report status works whether Remote Access is on or off.

**Why this priority**: Gestures are the only way to reach the add-on while Remote Access is off.

**Independent Test**: With Remote Access off, press the Allow control gesture: the "turn it on?"
question appears; answer Yes: Remote Access starts and the add-on's items appear in the Remote
menu.

**Acceptance Scenarios**:

1. **Given** Remote Access is off, **When** the user presses the Allow control gesture, **Then**
   the add-on asks whether to turn Remote Access on.
2. **Given** that question, **When** the user answers Yes, **Then** Remote Access starts and the
   add-on's items appear in the Remote menu.
3. **Given** Remote Access is off, **When** the user presses the Report status gesture, **Then**
   the status is reported as before.

---

### Edge Cases

- NVDA's Remote Access internals have changed so the add-on cannot follow Remote Access starting
  and stopping: the add-on still places its items in the Remote menu by checking periodically
  (within a few seconds), and never leaves duplicates.
- The Remote menu cannot be found at all while Remote Access is on: the add-on logs it once and
  shows no menu items; gestures still work.
- The add-on is turned off or NVDA exits while Remote Access is on: the add-on removes its items
  and stops following Remote Access, leaving NVDA's Remote menu as NVDA built it.
- Remote Access is turned off while a session the add-on started is in progress: NVDA ends the
  session as it does today; the add-on's items go with the menu.
- The "unavailable with this NVDA version" state: no menu items are shown; the gestures report
  the add-on is unavailable, as before.
- Another add-on also adds items to the Remote menu: the add-on only adds and removes its own
  items.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: While NVDA Remote Access is on, the add-on MUST show a "Tailscale" submenu at the
  end of NVDA's Remote menu, after a separator, holding in this order: Connect to a Tailscale
  computer…, Allow control over Tailscale (checkable), Set up tailnet policy…, Remote over
  Tailscale help. (Changed during implementation at the user's request: a submenu instead of
  four items directly in the Remote menu, to keep NVDA's menu short.)
- **FR-002**: The add-on MUST NOT add a submenu or any item to NVDA's Tools menu.
- **FR-003**: While NVDA Remote Access is off, the add-on MUST show no menu items.
- **FR-004**: When Remote Access is turned on while NVDA runs (from NVDA's settings or from the
  add-on's own offer), the add-on's items MUST appear in the new Remote menu as soon as Remote
  Access has started, without restarting NVDA.
- **FR-005**: When Remote Access is turned off, the add-on MUST remove its own items before
  NVDA removes the Remote menu, and MUST NOT log errors.
- **FR-006**: The add-on's items MUST appear at most once in the Remote menu, however often
  Remote Access is turned off and on.
- **FR-007**: If the add-on cannot follow Remote Access starting and stopping directly, it MUST
  fall back to checking with its existing periodic check, so items appear or disappear within
  that check's interval.
- **FR-008**: When the add-on terminates, it MUST remove its items and stop following Remote
  Access, restoring NVDA's behaviour exactly.
- **FR-009**: The check mark on Allow control over Tailscale MUST reflect whether control is
  allowed now, including after the items have been re-added.
- **FR-010**: The gestures (Allow control, Report status) MUST behave as before, including the
  offer to turn Remote Access on when it is off.
- **FR-011**: Every new or changed user-visible text MUST be translatable with a translator
  comment.
- **FR-012**: The help (readme) MUST describe the items as being in NVDA's Remote menu and that
  they appear only while Remote Access is on.
- **FR-013**: The help MUST explain, briefly, why to use the add-on when NVDA's own Connect can
  already reach a computer by its Tailscale address (NVDA hosting on a port, the other side
  connecting with a key): the add-on lists the computers you may control instead of you typing
  addresses and keys; it admits only people the tailnet policy allows, identified by Tailscale,
  rather than anyone who knows the key; it can ask the person at the computer to accept; it
  listens only on the Tailscale address, so nothing is exposed on other networks; and a new key
  is made each time, so no key is shared or typed.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Connecting over Tailscale and disconnecting are both done from one menu, with no
  more than one submenu opened from Tools.
- **SC-002**: After turning Remote Access off and on 5 times in a row, the Remote menu shows
  each add-on item exactly once.
- **SC-003**: The add-on's items appear in the Remote menu immediately after Remote Access is
  turned on (within the time it takes to reopen the menu), or within 5 seconds in the fallback.
- **SC-004**: Turning Remote Access off and on, and disabling the add-on, produce no errors in
  NVDA's log.

## Assumptions

- Users who want the add-on use NVDA Remote Access; with it off the add-on has nothing to
  connect or host with, so no menu presence is needed then.
- NVDA offers no notification when Remote Access starts or stops (verified in 2026.1 and
  2026.3.1); following it relies on NVDA's internal Remote Access code, which the add-on already
  depends on and checks at startup.
- Set up tailnet policy stays in the Remote menu only; with Remote Access off it is reachable
  by turning Remote Access on. No gesture is added for it.
- NVDA's Remote menu labels and its Connect/Disconnect item are NVDA's and are not changed.
