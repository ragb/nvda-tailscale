# Research: Add-on items in NVDA's Remote menu

All NVDA references were checked in `../nvda-dev/nvda` at `release-2026.1` and
`release-2026.3.1`. `_remoteClient/__init__.py` and `_remoteClient/menu.py` are identical in both
tags; line numbers below are from `release-2026.3.1`.

## R1. Is there an extension point for Remote Access starting or stopping?

**Decision**: No. Follow it by wrapping `_remoteClient.initialize` and `_remoteClient.terminate`.

**Findings**:

- `_remoteClient/__init__.py`: `initialize()` creates `RemoteClient()` (and returns early when
  `getRemoteConfig()["enabled"]` is false); `terminate()` calls `_remoteClient.terminate()` and
  sets the module global to `None`. No `extensionPoints` are defined or notified.
- The only extension points in `_remoteClient` are the transport Actions in `transport.py:150-162`
  (connect/disconnect of a session, not Remote Access itself).
- Callers: `core.py:936-938` (`import _remoteClient; _remoteClient.initialize()`) at startup,
  `core.py:569,586` (`_terminate(_remoteClient)`, which calls `module.terminate()`) at exit, and
  `gui/settingsDialogs.py:4190-4196` (`import _remoteClient` then `_remoteClient.initialize()` /
  `.terminate()`) when "Enable Remote Access" changes. Every caller looks the function up on the
  module at call time, so replacing the module attribute is seen by all of them.
- `config.post_configSave` (`config/__init__.py:69`) does not help: pressing OK in Settings runs
  `_doSave` (`settingsDialogs.py:775-778`), which does not save the configuration to disk.
- A `SettingsPanel.postSave` of our own runs only for panels that were opened
  (`settingsDialogs.py:771-773`, `catIdToInstanceMap`).

**Alternatives considered**: polling only (up to 5 s late, and NVDA destroys our items with its
menu instead of us removing them); `post_configSave` and `postSave` (do not fire reliably).
Polling is kept as the fallback when wrapping is not possible.

## R2. Where is the Remote menu and how is it destroyed?

**Decision**: Use `_remoteClient._remoteClient.menu` (a `wx.Menu`); append a separator and our
items to it; remove them in the wrapper around `terminate` before NVDA's code runs.

**Findings**:

- `client.py:67-69`: `self.menu: RemoteMenu | None = None`, set to `RemoteMenu(self)` unless on
  the secure desktop.
- `menu.py:19-87`: `RemoteMenu(wx.Menu)` appends its five items and attaches itself to
  `sysTrayIcon.toolsMenu` with `AppendSubMenu(self, "R&emote Access")`. Item handlers are bound
  with `sysTrayIcon.Bind(wx.EVT_MENU, handler, item)`, the same way the add-on binds today.
- `menu.py:89-112`: `terminate()` removes and destroys only its own five items, removes the
  submenu from Tools, then `self.Destroy()`. Anything else still in the menu is destroyed with
  it, so our items must be removed before this runs.
- `client.py:114-122`: `RemoteClient.terminate()` calls `self.menu.terminate()` and sets
  `self.menu = None`.
- Access keys in the Remote menu: `&Send clipboard`, `Copy &link`, `S&end control+alt+delete`;
  `Connect...`/`Disconnect` and `Mute remote` have none. Ours (`&Connect`, `&Allow`, `&policy`,
  `&help`) do not clash.

## R3. Order of add-on and Remote Access start and stop

**Decision**: Install the wrappers in `GlobalPlugin.__init__`; also sync once after start-up for
the case where Remote Access was already running (add-ons reloaded at run time).

**Findings**: `core.py:934` `globalPluginHandler.initialize()` runs before `core.py:938`
`_remoteClient.initialize()`, so the wrapper sees Remote Access start with NVDA. At exit,
`core.py` terminates `globalPluginHandler` before `_remoteClient` (`_terminate` calls at
`core.py:582` and `586`), so the add-on removes its items and wrappers before NVDA stops Remote
Access. Both functions run on the main (wx) thread.

## R4. Restoring the wrapped functions

**Decision**: On add-on terminate, put the original back only if the module attribute is still
our wrapper; otherwise (someone wrapped on top of us) switch our wrapper to pass-through.

**Rationale**: Never break a later wrapper's chain; never call our callbacks after terminate.

## R5. Errors in our callbacks

**Decision**: The wrappers always call NVDA's function; our callbacks run in `try/except` and
only log. A failure in the add-on can never stop Remote Access from starting or stopping.

## R6. Why use the add-on rather than NVDA's Connect with a Tailscale address (FR-013)

NVDA's own Connect can reach a Tailscale address directly: one computer hosts (Remote settings,
"Host control server", a port) and the other connects to its `100.x` address with the key. That
works, but: the hosting computer listens on all its networks (`client.py:541` creates
`LocalRelayServer(serverPort, channel)`, whose `bindHost`/`bindHost6` default to all interfaces,
`server.py:301-309`), anyone who learns the key can join, the key is typed and shared, there
is no list of computers, and nobody is asked to accept. The add-on fixes each of these. The help
gets a short "Why not NVDA's own Connect?" section.
