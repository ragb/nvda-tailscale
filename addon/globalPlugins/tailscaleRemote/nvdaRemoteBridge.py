# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownLambdaType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false
# wx, comtypes and parts of NVDA have no type information; strict "unknown type" checks are
# disabled only in the modules that talk to them. NVDA-free modules stay fully strict.

"""The ONLY module that touches NVDA's private ``_remoteClient`` package.

Every NVDA symbol used here was verified in nvaccess/nvda at ``release-2026.1`` and
``release-2026.3.1`` (line numbers below), and is unchanged in ``release-2026.3.2``:

- ``_remoteClient._remoteClient``, ``remoteRunning()``, ``initialize()``, ``terminate()``
  (``__init__.py``). They are what start-up, exit and the Remote settings panel call, each
  looking the function up on the module (``core.py:938``, ``core.py:586``,
  ``gui/settingsDialogs.py:4194-4196``). NVDA has no notification for Remote Access starting or
  stopping, so :func:`watchRemoteAccess` wraps ``initialize`` and ``terminate``; this is the
  only change made to NVDA, and it is undone by :func:`unwatchRemoteAccess`.
- ``RemoteClient.menu`` (``client.py:67-69``), the ``wx.Menu`` that ``RemoteMenu.terminate``
  destroys with everything in it (``menu.py:89-112``).
- ``RemoteClient.connect(ConnectionInfo)`` (``client.py:208``), ``disconnect(_silent=)``
  (``client.py:267``), ``leaderTransport``/``followerTransport`` (``client.py:50-51``),
  ``isConnected()`` (``client.py:768``), ``isConnecting`` property (``client.py:785``).
- ``ConnectionInfo(hostname, mode, key, port, insecure)`` and ``ConnectionMode``
  (``connectionInfo.py``). ``insecure=True`` with no fingerprint skips certificate checks without
  a prompt (``transport.py:331-370``, ``459-463``).
- ``server.LocalRelayServer(port, password, bindHost, bindHost6)`` with ``run()``/``close()``
  and ``serverSocket`` (``server.py:297-349``, ``351``, ``416``), run on a daemon thread like
  ``RemoteClient.startControlServer`` (``client.py:534-544``).
- Transports expose ``address`` and ``transportConnected``/``transportDisconnected`` Actions
  (``transport.py:127-140``).

:func:`selfCheck` verifies these at startup; if anything is missing the add-on disables its
Tailscale features.
"""

from __future__ import annotations

import inspect
import threading
from collections.abc import Callable
from typing import Any

import config
from logHandler import log

from .functionHooks import wrapFunction

LOOPBACK_V4 = "127.0.0.1"
LOOPBACK_V6 = "::1"


def _module() -> Any:
	import _remoteClient

	return _remoteClient


def _remoteConfig() -> Any:
	conf: Any = config.conf
	return conf["remote"]


def selfCheck() -> str | None:
	"""Return ``None`` if NVDA's remote client matches what this add-on expects, else a reason."""
	try:
		rc = _module()
		from _remoteClient import client, connectionInfo, server
	except ImportError as e:
		return f"NVDA Remote Access module not found: {e}"
	try:
		for name in ("initialize", "terminate", "remoteRunning"):
			if not callable(getattr(rc, name, None)):
				return f"_remoteClient.{name} missing"
		if not hasattr(rc, "_remoteClient"):
			return "_remoteClient._remoteClient missing"
		RemoteClient = client.RemoteClient
		for name in ("connect", "disconnect", "isConnected"):
			if not callable(getattr(RemoteClient, name, None)):
				return f"RemoteClient.{name} missing"
		if "_silent" not in inspect.signature(RemoteClient.disconnect).parameters:
			return "RemoteClient.disconnect signature changed"
		params = inspect.signature(server.LocalRelayServer.__init__).parameters
		for name in ("port", "password", "bindHost", "bindHost6"):
			if name not in params:
				return f"LocalRelayServer.__init__ has no {name} parameter"
		for name in ("run", "close"):
			if not callable(getattr(server.LocalRelayServer, name, None)):
				return f"LocalRelayServer.{name} missing"
		fields = getattr(connectionInfo.ConnectionInfo, "__dataclass_fields__", {})
		for name in ("hostname", "mode", "key", "port", "insecure"):
			if name not in fields:
				return f"ConnectionInfo.{name} missing"
		modes = connectionInfo.ConnectionMode
		if not (hasattr(modes, "LEADER") and hasattr(modes, "FOLLOWER")):
			return "ConnectionMode changed"
	except Exception as e:  # noqa: BLE001
		return f"Unexpected NVDA Remote Access internals: {e!r}"
	return None


def remoteEnabled() -> bool:
	"""Whether NVDA Remote Access is turned on and running."""
	try:
		return bool(_remoteConfig()["enabled"]) and bool(_module().remoteRunning())
	except Exception:  # noqa: BLE001
		return False


def enableRemote() -> bool:
	"""Turn on NVDA Remote Access the same way its settings panel does."""
	rc = _module()
	_remoteConfig()["enabled"] = True
	if not rc.remoteRunning():
		rc.initialize()
	return bool(rc.remoteRunning())


def client() -> Any | None:
	"""NVDA's running ``RemoteClient`` instance, or ``None``."""
	try:
		return _module()._remoteClient
	except Exception:  # noqa: BLE001
		return None


def remoteMenu() -> Any | None:
	"""NVDA's Remote Access menu (a ``wx.Menu`` in Tools), or ``None`` when it does not exist."""
	return getattr(client(), "menu", None)


_unwatch: list[Callable[[], None]] = []
"""Undo functions for the wrapped ``initialize`` and ``terminate``; empty when not watching."""


def watchRemoteAccess(
	onStarted: Callable[[], None],
	onStopping: Callable[[], None],
	onStopped: Callable[[], None],
) -> bool:
	"""Call back when NVDA starts or stops Remote Access, on the thread that does it (the GUI).

	``onStopping`` runs before NVDA tears Remote Access down, so items added to its menu can be
	removed first. NVDA's functions always run; errors in the callbacks are only logged.

	:return: ``False`` if NVDA's functions could not be wrapped.
	"""
	unwatchRemoteAccess()

	def onError(e: BaseException) -> None:
		log.error("Remote over Tailscale: error following Remote Access", exc_info=e)

	try:
		rc = _module()
		_unwatch.append(wrapFunction(rc, "initialize", after=onStarted, onError=onError))
		_unwatch.append(
			wrapFunction(rc, "terminate", before=onStopping, after=onStopped, onError=onError),
		)
	except Exception:  # noqa: BLE001
		log.exception("Remote over Tailscale: cannot follow Remote Access starting and stopping")
		unwatchRemoteAccess()
		return False
	return True


def unwatchRemoteAccess() -> None:
	"""Undo :func:`watchRemoteAccess`."""
	while _unwatch:
		_unwatch.pop()()


def _transportAddress(transport: Any) -> tuple[str, int] | None:
	address = getattr(transport, "address", None)
	if isinstance(address, tuple) and len(address) >= 2:
		return str(address[0]), int(address[1])
	return None


def isIdle() -> bool:
	"""No Remote session is active or connecting."""
	c = client()
	if c is None:
		return True
	return not (c.leaderTransport is not None or c.followerTransport is not None or c.isConnecting)


def isHostedFollower(localPort: int) -> bool:
	"""Whether NVDA's follower session is the one connected to our loopback server."""
	c = client()
	if c is None or c.leaderTransport is not None:
		return False
	return _transportAddress(c.followerTransport) == (LOOPBACK_V4, localPort)


def isLeaderSession() -> bool:
	"""Whether NVDA is controlling another computer right now."""
	c = client()
	return c is not None and c.leaderTransport is not None


def leaderTarget() -> tuple[str, int] | None:
	"""The address and port of the computer NVDA is controlling, if any."""
	c = client()
	if c is None:
		return None
	return _transportAddress(c.leaderTransport)


class LoopbackServer:
	"""NVDA's own relay server, bound to loopback only (never to all interfaces)."""

	def __init__(self, key: str) -> None:
		from _remoteClient import server

		super().__init__()
		self._server: Any = server.LocalRelayServer(0, key, bindHost=LOOPBACK_V4, bindHost6=LOOPBACK_V6)
		self.port: int = int(self._server.serverSocket.getsockname()[1])
		self._thread = threading.Thread(target=self._server.run, name="tailscaleRemoteLoopback", daemon=True)
		self._thread.start()
		log.info(f"Remote over Tailscale: loopback relay server on {LOOPBACK_V4}:{self.port}")

	def close(self) -> None:
		"""Stop the relay server; its thread ends on its own."""
		try:
			self._server.close()
		except Exception:
			log.exception("Remote over Tailscale: closing loopback relay server failed")


def _connectionInfo(hostname: str, port: int, key: str, isLeader: bool) -> Any:
	from _remoteClient.connectionInfo import ConnectionInfo, ConnectionMode

	mode = ConnectionMode.LEADER if isLeader else ConnectionMode.FOLLOWER
	return ConnectionInfo(hostname=hostname, mode=mode, key=key, port=port, insecure=True)


def connectFollowerLocal(port: int, key: str) -> None:
	"""Make this NVDA the controlled side of a session on our loopback server."""
	c = client()
	if c is None:
		raise RuntimeError("NVDA Remote Access is not running")
	c.connect(_connectionInfo(LOOPBACK_V4, port, key, isLeader=False))


def connectLeader(
	ip: str,
	port: int,
	key: str,
	onConnected: Callable[[], None] | None = None,
	onDisconnected: Callable[[], None] | None = None,
) -> None:
	"""Control the computer at ``ip`` through its gatekeeper.

	The callbacks are registered on NVDA ``extensionPoints.Action``s, which hold weak references,
	so they MUST be bound methods of long-lived objects. They run on the transport thread.
	"""
	c = client()
	if c is None:
		raise RuntimeError("NVDA Remote Access is not running")
	c.connect(_connectionInfo(ip, port, key, isLeader=True))
	transport = c.leaderTransport
	if transport is not None:
		if onConnected is not None:
			transport.transportConnected.register(onConnected)
		if onDisconnected is not None:
			transport.transportDisconnected.register(onDisconnected)


def forgetLoopbackConnections() -> None:
	"""Remove our loopback addresses from NVDA's recent connections.

	``RemoteClient.onConnectedAsFollower`` records every connection with
	``configuration.writeConnectionToConfig`` (``configuration.py``), which would fill
	NVDA's "Connect" dialog history with ``127.0.0.1:<random port>`` entries.
	"""
	try:
		conn = _remoteConfig()["connections"]
		entries = list(conn["lastConnected"])
		kept = [e for e in entries if not str(e).startswith(f"{LOOPBACK_V4}:")]
		if kept != entries:
			conn["lastConnected"] = kept
	except Exception:  # noqa: BLE001
		log.debugWarning("Remote over Tailscale: could not tidy recent connections", exc_info=True)


def disconnect() -> None:
	"""End NVDA's Remote sessions without NVDA's confirmation prompt or disconnect sound."""
	c = client()
	if c is not None:
		c.disconnect(_silent=True)
