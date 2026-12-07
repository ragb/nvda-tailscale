# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownLambdaType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false
# pyright: reportImportCycles=false
# wx, comtypes and parts of NVDA have no type information; strict "unknown type" checks are
# disabled only in the modules that talk to them. NVDA-free modules stay fully strict.
# reportImportCycles: pyright treats ``from . import x`` as importing the package __init__;
# that is not a runtime cycle.

"""Remote over Tailscale: NVDA Remote Access directly between computers on a Tailscale tailnet."""

from __future__ import annotations

import threading
from typing import Any, override

import addonHandler
import globalPluginHandler
import globalVars
import gui
import ui
import wx  # pyright: ignore[reportMissingImports]
from gui.message import MessageDialog, ReturnCode
from logHandler import log
from scriptHandler import script
from utils.security import isRunningOnSecureDesktop

from . import discovery, nvdaRemoteBridge, tailscaleApi
from .discovery import ControllableComputer, SessionAdmit
from .dialogs import ComputerListDialog, Guidance, guidanceForState, openHelp, refusalMessage, showGuidance
from .hosting import Hosting, HostingStatus, allowControlAtStartup, initConfig
from .policySetup import startPolicySetup
from .settingsPanel import register as registerSettingsPanel
from .settingsPanel import unregister as unregisterSettingsPanel

addonHandler.initTranslation()

# Translators: Name of the add-on's input gesture category and menu.
CATEGORY = _("Remote over Tailscale")


def _mainFrame() -> Any:
	mainFrame = gui.mainFrame
	assert mainFrame is not None
	return mainFrame


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Adds Remote over Tailscale to NVDA's Remote Access menu, the Settings dialog and the gestures.

	The menu items exist only while NVDA Remote Access runs: NVDA creates its Remote Access menu
	when Remote Access starts and destroys it, with everything in it, when Remote Access stops.
	"""

	scriptCategory = CATEGORY

	def __init__(self) -> None:
		super().__init__()
		self._inactiveReason: str | None = None
		self.hosting: Hosting | None = None
		self._remoteMenu: wx.Menu | None = None
		"""NVDA's Remote Access menu the add-on's items are in, or ``None``."""
		self._menuItems: list[wx.MenuItem] = []
		"""The separator and the Tailscale submenu item the add-on added to that menu."""
		self._boundIDs: list[int] = []
		"""IDs of the submenu's items, whose handlers are bound on the system tray icon."""
		self._allowItem: wx.MenuItem | None = None
		self._hasLoggedNoMenu = False
		self._target: ControllableComputer | None = None
		if globalVars.appArgs.secure or isRunningOnSecureDesktop():
			self._inactiveReason = "secure"
			return
		initConfig()
		registerSettingsPanel()
		problem = nvdaRemoteBridge.selfCheck()
		if problem is not None:
			log.error(f"Remote over Tailscale disabled: {problem}")
			self._inactiveReason = problem
			return
		isWatching = nvdaRemoteBridge.watchRemoteAccess(
			onStarted=self._onRemoteStarted,
			onStopping=self._detachMenu,
			onStopped=self._pokeHosting,
		)
		self.hosting = Hosting(
			onStatusChanged=self._onHostingStatusChanged,
			# Without the notifications, keep the menu in step on every poll.
			onPoll=None if isWatching else self._syncMenu,
		)
		# Remote Access may already be running when the add-on is (re)loaded.
		wx.CallAfter(self._syncMenu)

	@override
	def terminate(self) -> None:
		nvdaRemoteBridge.unwatchRemoteAccess()
		self._detachMenu()
		unregisterSettingsPanel()
		if self.hosting is not None:
			self.hosting.terminate()
			self.hosting = None
		super().terminate()

	# ------------------------------------------------------------------ menu

	def _onRemoteStarted(self) -> None:
		self._syncMenu()
		self._pokeHosting()

	def _pokeHosting(self) -> None:
		if self.hosting is not None:
			self.hosting.poke()

	def _syncMenu(self) -> None:
		"""Put the add-on's items in NVDA's current Remote Access menu, or remove them if it has none."""
		current = nvdaRemoteBridge.remoteMenu() if self._inactiveReason is None else None
		if current is None and self._inactiveReason is None and nvdaRemoteBridge.remoteEnabled():
			if not self._hasLoggedNoMenu:
				self._hasLoggedNoMenu = True
				log.warning("Remote over Tailscale: Remote Access is running but has no menu to add to")
		if current is self._remoteMenu:
			return
		self._detachMenu()
		if current is not None:
			self._attachMenu(current)

	def _attachMenu(self, menu: wx.Menu) -> None:
		"""Add a separator and the add-on's Tailscale submenu at the end of ``menu``."""
		sysTray = _mainFrame().sysTrayIcon
		submenu = wx.Menu()

		def add(item: wx.MenuItem, onChoose: Any) -> wx.MenuItem:
			self._boundIDs.append(item.GetId())
			sysTray.Bind(wx.EVT_MENU, lambda evt: onChoose(), item)
			return item

		add(
			submenu.Append(
				wx.ID_ANY,
				# Translators: Menu item that opens the list of Tailscale computers.
				_("&Connect to a Tailscale computer..."),
			),
			self.connectToComputer,
		)
		allowItem = add(
			submenu.AppendCheckItem(
				wx.ID_ANY,
				# Translators: Checkable menu item allowing this computer to be controlled over Tailscale.
				_("&Allow control over Tailscale"),
			),
			self.toggleAllowControl,
		)
		allowItem.Check(self._allowingNow())
		self._allowItem = allowItem
		add(
			submenu.Append(
				wx.ID_ANY,
				# Translators: Menu item that opens the tailnet policy setup.
				_("Set up tailnet &policy..."),
			),
			startPolicySetup,
		)
		add(
			submenu.Append(
				wx.ID_ANY,
				# Translators: Menu item that opens the add-on help.
				_("Remote over Tailscale &help"),
			),
			openHelp,
		)
		self._remoteMenu = menu
		self._menuItems = [
			menu.AppendSeparator(),
			menu.AppendSubMenu(
				submenu,
				# Translators: Name of the add-on's submenu in NVDA's Remote Access menu.
				_("&Tailscale"),
			),
		]

	def _detachMenu(self) -> None:
		"""Remove the add-on's items from NVDA's Remote Access menu, if they are there."""
		menu = self._remoteMenu
		items = self._menuItems
		boundIDs = self._boundIDs
		self._remoteMenu = None
		self._menuItems = []
		self._boundIDs = []
		self._allowItem = None
		if menu is None:
			return
		sysTray = _mainFrame().sysTrayIcon
		for itemID in boundIDs:
			_discard = sysTray.Unbind(wx.EVT_MENU, id=itemID)
		for item in items:
			try:
				_discard = menu.Remove(item)
				# Destroying the submenu's item destroys the submenu and its items too.
				item.Destroy()
			except RuntimeError:
				# NVDA already destroyed its menu, and the items with it.
				pass

	def _allowingNow(self) -> bool:
		"""Whether control is allowed right now, as shown by the menu item."""
		return self.hosting is not None and self.hosting.isEnabled

	def _onHostingStatusChanged(self) -> None:
		allowItem = self._allowItem
		if allowItem is not None:
			try:
				allowItem.Check(self._allowingNow())
			except RuntimeError:
				pass

	# ------------------------------------------------------------------ common checks

	def _ensureUsable(self) -> bool:
		"""Explain and return False if the add-on cannot work right now."""
		if self._inactiveReason == "secure":
			return False
		if self._inactiveReason is not None:
			showGuidance(
				Guidance(
					# Translators: Shown when NVDA's internals do not match what the add-on expects.
					_("Remote over Tailscale is unavailable with this NVDA version."),
				),
				CATEGORY,
			)
			return False
		if not nvdaRemoteBridge.remoteEnabled():
			self._offerEnableRemote()
			return False
		return True

	def _offerEnableRemote(self) -> None:
		dlg = MessageDialog.ask(
			# Translators: Asked when NVDA Remote Access is off.
			_("NVDA Remote Access is turned off. Turn it on?"),
			CATEGORY,
		)
		if dlg == ReturnCode.YES:
			if nvdaRemoteBridge.enableRemote():
				# Translators: Spoken after turning on NVDA Remote Access.
				ui.message(_("Remote Access turned on"))
				if self.hosting is not None:
					self.hosting.poke()

	# ------------------------------------------------------------------ connect

	def connectToComputer(self) -> None:
		"""Show the list of computers this user may control, then connect to the chosen one."""
		if not self._ensureUsable():
			return
		if nvdaRemoteBridge.isLeaderSession():
			# Translators: Spoken when already controlling another computer.
			ui.message(_("A Remote Access session is already in progress. Disconnect first."))
			return
		mainFrame = _mainFrame()
		dlg = ComputerListDialog(mainFrame, onChoose=self._onComputerChosen)
		mainFrame.prePopup()
		_discard = dlg.Show()
		mainFrame.postPopup()

	def _onComputerChosen(self, entry: ControllableComputer) -> None:
		address = entry.address
		if address is None:
			return
		self._target = entry
		# Translators: Spoken while connecting to a computer.
		ui.message(_("Connecting to {name}").format(name=entry.name))

		def onPending() -> None:
			# Translators: Spoken while the other computer's user is asked to accept.
			wx.CallAfter(ui.message, _("Waiting for {name} to accept").format(name=entry.name))

		def work() -> None:
			result = discovery.requestSession(address, onPending)
			wx.CallAfter(self._onSessionResult, entry, address, result)

		threading.Thread(target=work, name="tailscaleRemoteConnect", daemon=True).start()

	def _onSessionResult(
		self,
		entry: ControllableComputer,
		address: str,
		result: discovery.SessionAdmit | discovery.SessionRefuse,
	) -> None:
		if not isinstance(result, SessionAdmit):
			if result.reason == "not_permitted":
				showGuidance(
					Guidance(
						refusalMessage(result.reason, entry.name),
						# Translators: Button that opens the tailnet policy setup.
						_("Set up &policy..."),
						startPolicySetup,
					),
					CATEGORY,
				)
			else:
				ui.message(refusalMessage(result.reason, entry.name))
			return
		if nvdaRemoteBridge.isLeaderSession():
			return
		if self.hosting is not None:
			self.hosting.yieldForOutgoing()
		try:
			nvdaRemoteBridge.connectLeader(
				address,
				result.port,
				result.channel,
				onDisconnected=self._onLeaderDisconnected,
			)
		except Exception:
			log.exception("Remote over Tailscale: connecting as leader failed")
			ui.message(refusalMessage("unreachable", entry.name))
			if self.hosting is not None:
				self.hosting.poke()

	def _onLeaderDisconnected(self) -> None:
		# Runs on NVDA's transport thread; hosting resumes once NVDA is idle again.
		if self.hosting is not None:
			self.hosting.poke()

	# ------------------------------------------------------------------ allow control

	@script(
		# Translators: Description of the command toggling whether this computer can be controlled.
		description=_("Turns allowing control of this computer over Tailscale on or off"),
	)
	def script_toggleAllowControl(self, gesture: object) -> None:
		wx.CallAfter(self.toggleAllowControl)

	def toggleAllowControl(self) -> None:
		"""Turn allowing control over Tailscale on or off for this NVDA session only."""
		if self.hosting is None:
			_discard = self._ensureUsable()
			return
		enable = not (self.hosting.isEnabled and self.hosting.status is not HostingStatus.PAUSED)
		if enable and not self._ensureUsable():
			self._onHostingStatusChanged()
			return
		self.hosting.setEnabled(enable)
		self._onHostingStatusChanged()
		if enable:
			if allowControlAtStartup():
				# Translators: Spoken when this computer starts allowing control over Tailscale.
				ui.message(_("Allowing control over Tailscale"))
			else:
				# Translators: Spoken when allowing control is turned on only until NVDA restarts.
				ui.message(_("Allowing control over Tailscale until NVDA restarts"))
			threading.Thread(target=self._warnIfTailscaleNotReady, daemon=True).start()
		else:
			# Translators: Spoken when this computer stops allowing control over Tailscale.
			ui.message(_("No longer allowing control over Tailscale"))

	def _warnIfTailscaleNotReady(self) -> None:
		guidance = guidanceForState(tailscaleApi.getState())
		if guidance is not None:
			wx.CallAfter(showGuidance, guidance, CATEGORY)

	# ------------------------------------------------------------------ status

	@script(
		# Translators: Description of the command reporting Remote over Tailscale status.
		description=_("Reports the Remote over Tailscale status"),
	)
	def script_reportStatus(self, gesture: object) -> None:
		if self._inactiveReason is not None:
			# Translators: Status when the add-on is inactive.
			ui.message(_("Remote over Tailscale is unavailable."))
			return
		# Hosting state is changed on the GUI thread, so read it here; only the Tailscale query,
		# which can take a few seconds, runs on a worker thread.
		localParts = [self._hostingStatusText()]
		if allowControlAtStartup():
			# Translators: Status: control is allowed automatically each time NVDA starts.
			localParts.append(_("Allowed automatically when NVDA starts."))
		target = nvdaRemoteBridge.leaderTarget()
		if target is not None and self._target is not None and target[0] == self._target.address:
			# Translators: Status: which computer is being controlled.
			localParts.append(_("Controlling {name}.").format(name=self._target.name))
		threading.Thread(
			target=self._reportStatus,
			args=(localParts,),
			name="tailscaleRemoteStatus",
			daemon=True,
		).start()

	def _reportStatus(self, localParts: list[str]) -> None:
		"""Add the Tailscale state to the status and speak it. Runs on a worker thread."""
		state = tailscaleApi.getState()
		guidance = guidanceForState(state)
		parts: list[str] = []
		if guidance is not None:
			parts.append(guidance.message)
		elif state.selfNode is not None:
			# Translators: Status: Tailscale connected, with this computer's name.
			parts.append(_("Tailscale connected as {name}.").format(name=state.selfNode.displayName))
		parts.extend(localParts)
		wx.CallAfter(ui.message, " ".join(p for p in parts if p))

	def _hostingStatusText(self) -> str:
		hosting = self.hosting
		if hosting is None or hosting.status is HostingStatus.OFF:
			# Translators: Status: not allowing control.
			return _("Not allowing control over Tailscale.")
		if hosting.status is HostingStatus.ACTIVE:
			if hosting.controllers:
				names = ", ".join(c.userName for c in hosting.controllers.values())
				# Translators: Status: who is controlling this computer.
				return _("Being controlled by {names}.").format(names=names)
			# Translators: Status: allowing control and waiting for connections.
			return _("Allowing control over Tailscale.")
		if hosting.status is HostingStatus.PAUSED:
			# Translators: Status: hosting paused.
			return _("Allowing control over Tailscale is paused.")
		if hosting.status is HostingStatus.YIELDED:
			# Translators: Status: hosting will resume after the current session.
			return _("Allowing control over Tailscale resumes when this session ends.")
		# Translators: Status: hosting waiting, with the reason.
		return _("Allowing control over Tailscale is waiting: {reason}").format(reason=hosting.reason)
