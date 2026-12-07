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

"""Hosting lifecycle: making this computer available to be controlled.

While "Allow control over Tailscale" is on and Tailscale is
running, this computer hosts a session:

1. NVDA's own relay server listens on loopback with a random channel key.
2. This NVDA joins it as the controlled side (follower).
3. The gatekeeper listens on the Tailscale addresses and relays admitted callers to it.

NVDA allows only one Remote session at a time (``RemoteClient.doConnect`` refuses while
connected), so hosting steps aside when the user controls another computer through this add-on
and comes back when that session ends. If the user ends the hosted session from NVDA's own
Remote menu, hosting pauses until it is turned on again.

State changes happen on the GUI thread (NVDA's remote client updates wx menus); Tailscale is
polled on a worker thread.
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from enum import Enum, auto
from typing import Any

import addonHandler
import config
import ui
import wx  # pyright: ignore[reportMissingImports]
from logHandler import log

from . import dialogs, firewall, nvdaRemoteBridge, tailscaleApi
from .gatekeeper import Caller, Gatekeeper
from .tailscaleApi import Availability, TailscaleState

addonHandler.initTranslation()

CONFIG_SECTION = "tailscaleRemote"
POLL_SECONDS = 5.0
DISCONNECT_ANNOUNCE_DELAY_MS = 6_000
"""Wait before announcing a controller left, so NVDA's reconnector can resume silently."""


class HostingStatus(Enum):
	"""Whether, and how, this computer currently allows control over Tailscale."""

	OFF = auto()
	WAITING = auto()
	ACTIVE = auto()
	PAUSED = auto()
	YIELDED = auto()


def _section() -> Any:
	conf: Any = config.conf
	return conf[CONFIG_SECTION]


CONSENT_TIMEOUT_DEFAULT = 30
CONSENT_TIMEOUT_MIN = 10
CONSENT_TIMEOUT_MAX = 300

CONFIG_SPEC = {
	# Whether to allow control over Tailscale each time NVDA starts.
	"allowControlAtStartup": "boolean(default=False)",
	"configVersion": "integer(default=0)",
	# Seconds the consent prompt waits for an answer before denying.
	"consentTimeout": f"integer(default={CONSENT_TIMEOUT_DEFAULT}, min={CONSENT_TIMEOUT_MIN}, max={CONSENT_TIMEOUT_MAX})",
	# Deprecated: the saved menu state of version 0.2.0 and earlier, read once by migrateConfig().
	"allowControl": "boolean(default=False)",
}


def allowControlAtStartup() -> bool:
	"""Whether control over Tailscale is allowed automatically when NVDA starts."""
	return bool(_section()["allowControlAtStartup"])


def consentTimeout() -> int:
	"""Seconds the consent prompt waits for an answer before denying."""
	return int(_section()["consentTimeout"])


def setConsentTimeout(seconds: int) -> None:
	"""Save how long the consent prompt waits (written only by the settings panel)."""
	_section()["consentTimeout"] = seconds


def setAllowControlAtStartup(isAllowed: bool) -> None:
	"""Save the startup option (written only by the settings panel)."""
	_section()["allowControlAtStartup"] = isAllowed


def initConfig() -> None:
	"""Register the ``[tailscaleRemote]`` configuration section, then run :func:`migrateConfig`."""
	conf: Any = config.conf
	conf.spec[CONFIG_SECTION] = dict(CONFIG_SPEC)
	migrateConfig()


def migrateConfig() -> None:
	"""One-time 0.2.0 → 2026.12.7 migration: a saved "Allow control" becomes the startup option."""
	section = _section()
	if int(section["configVersion"]) >= 1:
		return
	if bool(section["allowControl"]):
		section["allowControlAtStartup"] = True
		section["allowControl"] = False
		log.info("Remote over Tailscale: moved saved Allow control to the startup option")
	section["configVersion"] = 1


class Hosting:
	"""Owns the loopback server, the hosted follower session and the gatekeeper."""

	def __init__(
		self,
		onStatusChanged: Callable[[], None] | None = None,
		onPoll: Callable[[], None] | None = None,
	) -> None:
		"""
		:param onStatusChanged: Called on the GUI thread when :attr:`status` changes.
		:param onPoll: Called on the GUI thread after each poll.
		"""
		super().__init__()
		self._onStatusChanged = onStatusChanged
		self._onPoll = onPoll
		self.status = HostingStatus.OFF
		self.reason: str = ""
		self._server: nvdaRemoteBridge.LoopbackServer | None = None
		self._gatekeeper: Gatekeeper | None = None
		self._key = ""
		self._addresses: tuple[str, ...] = ()
		self._isPaused = False
		self._hasYielded = False
		self._hasCheckedFirewall = False
		self._stopEvent = threading.Event()
		self._wake = threading.Event()
		self._pendingDisconnect: dict[str, wx.CallLater] = {}
		self.controllers: dict[str, Caller] = {}
		self.isEnabled = allowControlAtStartup()
		"""Session state: whether control is allowed right now. Never saved."""
		self._poller = threading.Thread(target=self._pollLoop, name="tailscaleRemoteHosting", daemon=True)
		self._poller.start()

	# ------------------------------------------------------------------ public API (GUI thread)

	def setEnabled(self, isEnabled: bool) -> None:
		"""Turn "Allow control over Tailscale" on or off for this NVDA session only."""
		self.isEnabled = isEnabled
		self._isPaused = False
		if not isEnabled:
			self._teardown()
			self._setStatus(HostingStatus.OFF)
		self.poke()

	def yieldForOutgoing(self) -> None:
		"""Step aside so this NVDA can control another computer; resumes when that ends."""
		if self.status is HostingStatus.ACTIVE:
			self._hasYielded = True
			self._teardown()
			self._setStatus(HostingStatus.YIELDED)

	def poke(self) -> None:
		"""Re-check state now instead of waiting for the next poll."""
		self._wake.set()

	def terminate(self) -> None:
		self._stopEvent.set()
		self._wake.set()
		self._teardown()

	# ------------------------------------------------------------------ polling

	def _pollLoop(self) -> None:
		while not self._stopEvent.is_set():
			try:
				state = tailscaleApi.getState() if self.isEnabled else None
				wx.CallAfter(self._reconcile, state)
			except Exception:
				log.exception("Remote over Tailscale: hosting poll failed")
			_discard = self._wake.wait(POLL_SECONDS)
			self._wake.clear()

	def _reconcile(self, state: TailscaleState | None) -> None:
		if self._stopEvent.is_set():
			return
		if self._onPoll is not None:
			self._onPoll()
		if state is None or not self.isEnabled:
			if self.status is not HostingStatus.OFF:
				self._teardown()
				self._setStatus(HostingStatus.OFF)
			return
		if self._isPaused:
			return
		if self.status is HostingStatus.ACTIVE:
			self._checkActive(state)
			return
		if self._hasYielded and not nvdaRemoteBridge.isIdle():
			return
		self._hasYielded = False
		self._tryStart(state)

	def _checkActive(self, state: TailscaleState) -> None:
		addresses = self._selfAddresses(state)
		if state.availability is not Availability.RUNNING or not addresses:
			self._teardown()
			guidance = dialogs.guidanceForState(state)
			self._setStatus(HostingStatus.WAITING, guidance.message if guidance else "")
			return
		if addresses != self._addresses:
			self._rebind(state, addresses)
			return
		nvdaRemoteBridge.forgetLoopbackConnections()
		server = self._server
		if server is not None and not nvdaRemoteBridge.isHostedFollower(server.port):
			if nvdaRemoteBridge.isLeaderSession():
				# The user started controlling another computer from NVDA itself.
				self._hasYielded = True
				self._teardown()
				self._setStatus(HostingStatus.YIELDED)
			elif not nvdaRemoteBridge.client() or nvdaRemoteBridge.isIdle():
				# The user ended the hosted session from NVDA's Remote menu.
				self._isPaused = True
				self._teardown()
				self._setStatus(HostingStatus.PAUSED)
				ui.message(
					# Translators: Spoken when the user ended the hosted session from NVDA's Remote menu.
					_("Allowing control over Tailscale is paused. Turn it on again to resume."),
				)

	@staticmethod
	def _selfAddresses(state: TailscaleState) -> tuple[str, ...]:
		return state.selfNode.addresses if state.selfNode is not None else ()

	def _tryStart(self, state: TailscaleState) -> None:
		guidance = dialogs.guidanceForState(state)
		addresses = self._selfAddresses(state)
		if guidance is not None or not addresses:
			self._setStatus(HostingStatus.WAITING, guidance.message if guidance else "")
			return
		if not nvdaRemoteBridge.remoteEnabled():
			# Translators: Reason hosting cannot start.
			self._setStatus(HostingStatus.WAITING, _("NVDA Remote Access is turned off."))
			return
		if not nvdaRemoteBridge.isIdle():
			# Translators: Reason hosting cannot start.
			self._setStatus(HostingStatus.WAITING, _("Another Remote Access session is in progress."))
			return
		try:
			self._key = secrets.token_urlsafe(32)
			self._server = nvdaRemoteBridge.LoopbackServer(self._key)
			nvdaRemoteBridge.connectFollowerLocal(self._server.port, self._key)
			serverPort = self._server.port
			self._gatekeeper = self._startGatekeeper(state, addresses, serverPort)
		except Exception:
			log.exception("Remote over Tailscale: could not start hosting")
			self._teardown()
			# Translators: Reason allowing control cannot start; the details are in the NVDA log.
			self._setStatus(HostingStatus.WAITING, _("Could not start. Details are in the NVDA log."))
			return
		self._addresses = addresses
		self._setStatus(HostingStatus.ACTIVE)
		self._checkFirewallOnce()

	def _startGatekeeper(
		self,
		state: TailscaleState,
		addresses: tuple[str, ...],
		serverPort: int,
	) -> Gatekeeper:
		"""Start a gatekeeper on ``addresses`` for the current loopback session."""
		selfNode = state.selfNode
		gatekeeper: Gatekeeper | None = None

		def onRelayStarted(caller: Caller, isReconnect: bool) -> None:
			wx.CallAfter(self._relayStarted, gatekeeper, caller, isReconnect)

		def onRelayClosed(caller: Caller) -> None:
			wx.CallAfter(self._relayClosed, gatekeeper, caller)

		gatekeeper = Gatekeeper(
			addresses=addresses,
			selfNodeID=selfNode.stableID if selfNode is not None else "",
			channelKey=self._key,
			backendPort=serverPort,
			whois=tailscaleApi.whois,
			askConsent=dialogs.askConsent,
			isBusy=lambda: not nvdaRemoteBridge.isHostedFollower(serverPort),
			hostName=selfNode.displayName if selfNode is not None else "",
			onRelayStarted=onRelayStarted,
			onRelayClosed=onRelayClosed,
			consentTimeout=consentTimeout,
			log=log,
		)
		gatekeeper.start()
		return gatekeeper

	def _rebind(self, state: TailscaleState, addresses: tuple[str, ...]) -> None:
		"""Listen on new Tailscale addresses, keeping NVDA's loopback session and its key."""
		log.info("Remote over Tailscale: Tailscale addresses changed, rebinding")
		server = self._server
		if server is None:
			self._teardown()
			self._tryStart(state)
			return
		if self._gatekeeper is not None:
			self._gatekeeper.stop()
			self._gatekeeper = None
		self._forgetControllers()
		try:
			self._gatekeeper = self._startGatekeeper(state, addresses, server.port)
		except Exception:
			log.exception("Remote over Tailscale: could not listen on the new Tailscale addresses")
			self._teardown()
			# Translators: Reason allowing control cannot start; the details are in the NVDA log.
			self._setStatus(HostingStatus.WAITING, _("Could not start. Details are in the NVDA log."))
			return
		self._addresses = addresses

	def _forgetControllers(self) -> None:
		"""Announce and forget controllers whose connections were closed by stopping the gatekeeper."""
		for timer in self._pendingDisconnect.values():
			timer.Stop()
		self._pendingDisconnect.clear()
		for caller in self.controllers.values():
			# Translators: Spoken when someone stops controlling this computer.
			ui.message(_("{user} disconnected").format(user=caller.userName))
		self.controllers.clear()

	def _teardown(self) -> None:
		if self._gatekeeper is not None:
			self._gatekeeper.stop()
			self._gatekeeper = None
		server = self._server
		self._server = None
		if server is not None:
			if nvdaRemoteBridge.isHostedFollower(server.port):
				nvdaRemoteBridge.disconnect()
			server.close()
		self._addresses = ()
		self.controllers.clear()
		for timer in self._pendingDisconnect.values():
			timer.Stop()
		self._pendingDisconnect.clear()

	def _setStatus(self, status: HostingStatus, reason: str = "") -> None:
		changed = (status, reason) != (self.status, self.reason)
		self.status = status
		self.reason = reason
		if changed:
			log.info(f"Remote over Tailscale: hosting {status.name} {reason}")
			if self._onStatusChanged is not None:
				self._onStatusChanged()

	def _checkFirewallOnce(self) -> None:
		if self._hasCheckedFirewall:
			return
		self._hasCheckedFirewall = True

		def check() -> None:
			if firewall.hasInboundBlockRule():
				wx.CallAfter(
					ui.message,
					# Translators: Spoken when a Windows Firewall rule blocks NVDA.
					_("Windows Firewall is blocking NVDA, so others cannot connect. See the add-on help."),
				)

		threading.Thread(target=check, name="tailscaleRemoteFirewall", daemon=True).start()

	# ------------------------------------------------------------------ gatekeeper callbacks (GUI thread)

	def _relayStarted(self, gatekeeper: Gatekeeper | None, caller: Caller, isReconnect: bool) -> None:
		if gatekeeper is not self._gatekeeper:
			return  # From a gatekeeper that has since been stopped.
		pending = self._pendingDisconnect.pop(caller.nodeID, None)
		self.controllers[caller.nodeID] = caller
		if pending is not None:
			pending.Stop()
			return
		if not isReconnect:
			ui.message(
				# Translators: Spoken when someone starts controlling this computer.
				_("{user} on {machine} is now controlling this computer").format(
					user=caller.userName,
					machine=caller.machineName,
				),
			)

	def _relayClosed(self, gatekeeper: Gatekeeper | None, caller: Caller) -> None:
		if gatekeeper is not self._gatekeeper:
			return  # From a gatekeeper that has since been stopped; already handled.

		def announce() -> None:
			self._pendingDisconnect.pop(caller.nodeID, None)
			_discard = self.controllers.pop(caller.nodeID, None)
			# Translators: Spoken when someone stops controlling this computer.
			ui.message(_("{user} disconnected").format(user=caller.userName))

		previous = self._pendingDisconnect.pop(caller.nodeID, None)
		if previous is not None:
			previous.Stop()
		self._pendingDisconnect[caller.nodeID] = wx.CallLater(DISCONNECT_ANNOUNCE_DELAY_MS, announce)
