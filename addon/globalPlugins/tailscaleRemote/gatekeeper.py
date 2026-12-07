# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""The gatekeeper: the only listener reachable from the tailnet on the controlled computer.

No NVDA imports:
Tailscale lookups, consent and NVDA state are injected so the module can be unit-tested.

Each accepted connection is checked with Tailscale whois before anything else. Preflight
requests (plain JSON lines, first byte ``{``) authorise a caller and return the channel key.
NVDA Remote connections (first byte ``0x16``, a TLS handshake) from an admitted caller are relayed
byte-for-byte to NVDA's loopback relay server; TLS is never terminated here.
"""

from __future__ import annotations

import json
import logging
import select
import socket
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Any

from .grants import controllerGrant
from .tailscaleApi import WhoIs

GATEKEEPER_PORT = 6838
PROTOCOL_VERSION = 1
MAX_PREFLIGHT_BYTES = 4096
TLS_HANDSHAKE = 0x16

REFUSE_NOT_PERMITTED = "not_permitted"
REFUSE_DECLINED = "declined"
REFUSE_TIMEOUT = "timeout"
REFUSE_BUSY = "busy"
REFUSE_UNSUPPORTED_VERSION = "unsupported_version"
REFUSE_PENDING = "pending"
"""The caller is already waiting for an answer to an earlier request."""

MAX_CONNECTIONS = 32
"""Simultaneous connections, including active relays; further connections are closed at once."""
REFUSAL_LOG_INTERVAL = 60.0
"""Log a refusal from the same address at most this often, so repeated probes do not flood the log."""
HANGUP_CHECK_INTERVAL = 0.5
"""How often, while waiting for consent, to check whether the caller has hung up."""


class ConsentTimedOut(Exception):
	"""Set on a consent future when nobody answered in time."""


class CallerLeft(Exception):
	"""Set on a consent future when the caller hung up before an answer."""


@dataclass(frozen=True)
class Caller:
	"""An authenticated tailnet caller."""

	ip: str
	nodeID: str
	machineName: str
	userName: str
	shouldConfirm: bool


WhoisFn = Callable[[str], WhoIs | None]
ConsentFn = Callable[[Caller], "Future[bool]"]


@dataclass
class _Admission:
	nodeID: str
	caller: Caller
	expiresAt: float | None
	"""Monotonic deadline for the next relay connection; ``None`` while a relay is active."""
	activeRelays: int = 0
	hasRelayed: bool = False


def _family(address: str) -> socket.AddressFamily:
	return socket.AF_INET6 if ":" in address else socket.AF_INET


class Gatekeeper:
	"""Listener on the Tailscale addresses that authorises callers and relays NVDA Remote.

	:param addresses: Tailscale IPs to bind to (never wildcard addresses).
	:param selfNodeID: Tailscale stable node ID of this computer; callers from it are refused.
	:param channelKey: The key of NVDA's loopback relay channel, handed to admitted callers.
	:param backendPort: The port of NVDA's loopback relay server.
	:param whois: Tailscale whois for an IP.
	:param askConsent: Shows the consent prompt; the future resolves to True to allow.
	:param isBusy: Whether this computer is in another Remote session it does not own.
	:param hostName: Name announced to callers.
	:param onRelayStarted: ``(caller, isReconnect)`` when a relay starts.
	:param onRelayClosed: ``(caller)`` when a relay ends.
	:param consentTimeout: Seconds to wait for an answer to the consent prompt, or a function
		returning them, read each time a prompt is shown.
	"""

	def __init__(
		self,
		*,
		addresses: Sequence[str],
		selfNodeID: str,
		channelKey: str,
		backendPort: int,
		whois: WhoisFn,
		askConsent: ConsentFn,
		isBusy: Callable[[], bool],
		hostName: str,
		onRelayStarted: Callable[[Caller, bool], None] | None = None,
		onRelayClosed: Callable[[Caller], None] | None = None,
		log: logging.Logger | None = None,
		port: int = GATEKEEPER_PORT,
		backendHost: str = "127.0.0.1",
		consentTimeout: float | Callable[[], float] = 30.0,
		firstByteTimeout: float = 10.0,
		admissionTTL: float = 60.0,
		reconnectGrace: float = 30.0,
	) -> None:
		for addr in addresses:
			if addr in ("", "0.0.0.0", "::"):
				raise ValueError("The gatekeeper must not bind to wildcard addresses")
		self.addresses = tuple(addresses)
		self._selfNodeID = selfNodeID
		self.port = port
		self._channelKey = channelKey
		self._backend = (backendHost, backendPort)
		self._whois = whois
		self._askConsent = askConsent
		self._isBusy = isBusy
		self._hostName = hostName
		self._onRelayStarted = onRelayStarted
		self._onRelayClosed = onRelayClosed
		self._log = log or logging.getLogger(__name__)
		self._consentTimeout = consentTimeout
		self._firstByteTimeout = firstByteTimeout
		self._admissionTTL = admissionTTL
		self._reconnectGrace = reconnectGrace
		super().__init__()
		self._lock = threading.Lock()
		self._admissions: dict[str, _Admission] = {}
		self._listeners: list[socket.socket] = []
		self._connections: set[socket.socket] = set()
		self._isRunning = False
		self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
		self._pendingConsents: set[str] = set()
		"""Node IDs of callers waiting for an answer to the consent prompt."""
		self._lastRefusalLog: dict[str, float] = {}

	# ------------------------------------------------------------------ lifecycle

	@property
	def boundAddresses(self) -> tuple[str, ...]:
		"""The addresses the gatekeeper is listening on."""
		return tuple(str(s.getsockname()[0]) for s in self._listeners)

	def start(self) -> None:
		"""Bind all addresses. Raises :class:`OSError` if none could be bound."""
		errors: list[OSError] = []
		for addr in self.addresses:
			sock = socket.socket(_family(addr), socket.SOCK_STREAM)
			# NVDA sets a default socket timeout at startup (core.py); without this, accept()
			# would time out after a quiet spell and end the accept loop.
			sock.settimeout(None)
			try:
				sock.setsockopt(
					socket.SOL_SOCKET,
					getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR),
					1,
				)
				sock.bind((addr, self.port))
				sock.listen(8)
				if self.port == 0:
					# Ephemeral port (tests): every further address uses the same port.
					self.port = int(sock.getsockname()[1])
			except OSError as e:
				sock.close()
				self._log.warning(f"Gatekeeper could not bind {addr}:{self.port}: {e}")
				errors.append(e)
				continue
			self._listeners.append(sock)
		if not self._listeners:
			raise errors[0] if errors else OSError("No addresses to bind")
		self._isRunning = True
		for sock in self._listeners:
			threading.Thread(
				target=self._acceptLoop,
				args=(sock,),
				name="tailscaleRemoteGatekeeper",
				daemon=True,
			).start()
		self._log.info(f"Gatekeeper listening on {self.boundAddresses} port {self.port}")

	def stop(self) -> None:
		"""Close listeners and all connections."""
		self._isRunning = False
		for sock in self._listeners:
			_closeQuietly(sock)
		self._listeners.clear()
		with self._lock:
			conns = list(self._connections)
			self._connections.clear()
			self._admissions.clear()
		for conn in conns:
			_closeQuietly(conn)

	# ------------------------------------------------------------------ accept / dispatch

	def _acceptLoop(self, listener: socket.socket) -> None:
		while self._isRunning:
			try:
				conn, addr = listener.accept()
			except OSError:
				if self._isRunning:
					self._log.exception("Gatekeeper: stopped accepting connections")
				break
			if not self._slots.acquire(blocking=False):
				self._logRefusal(str(addr[0]), "too many connections")
				_closeQuietly(conn)
				continue
			threading.Thread(
				target=self._handle,
				args=(conn, str(addr[0])),
				name="tailscaleRemoteGatekeeperConn",
				daemon=True,
			).start()

	def _track(self, conn: socket.socket) -> None:
		with self._lock:
			self._connections.add(conn)

	def _untrack(self, conn: socket.socket) -> None:
		with self._lock:
			self._connections.discard(conn)
		_closeQuietly(conn)

	def _handle(self, conn: socket.socket, ip: str) -> None:
		ip = ip.split("%", 1)[0]
		self._track(conn)
		try:
			conn.settimeout(self._firstByteTimeout)
			try:
				first = conn.recv(1, socket.MSG_PEEK)
			except OSError:
				return
			if not first:
				return
			caller = self._authorise(ip)
			if first[0] == TLS_HANDSHAKE:
				if caller is None:
					return
				self._relay(conn, caller)
			elif first == b"{":
				self._preflight(conn, ip, caller)
			else:
				self._log.info(f"Gatekeeper: closing connection from {ip} with unknown protocol")
		except Exception:
			self._log.exception(f"Gatekeeper: error handling connection from {ip}")
		finally:
			self._untrack(conn)
			self._slots.release()

	def _logRefusal(self, ip: str, reason: str) -> None:
		now = time.monotonic()
		with self._lock:
			last = self._lastRefusalLog.get(ip)
			if last is not None and now - last < REFUSAL_LOG_INTERVAL:
				return
			self._lastRefusalLog[ip] = now
		self._log.warning(f"Gatekeeper: refused {ip}: {reason}")

	def _authorise(self, ip: str) -> Caller | None:
		who = self._whois(ip)
		if who is None:
			self._logRefusal(ip, "not a tailnet node")
			return None
		if ip not in who.node.addresses:
			# The address is not the node's own (e.g. a subnet router): identity is unreliable.
			self._logRefusal(ip, f"address does not belong to node {who.node.displayName}")
			return None
		if who.node.stableID == self._selfNodeID:
			# A local process connecting to this computer's own Tailscale address. Admitting it
			# would let any program, or another Windows user, take control without consent.
			self._logRefusal(ip, "connection from this computer itself")
			return None
		grant = controllerGrant(who.capMap)
		if grant is None:
			self._logRefusal(ip, f"{who.callerName} on {who.node.displayName} has no NVDA Remote grant")
			return None
		return Caller(
			ip=ip,
			nodeID=who.node.stableID,
			machineName=who.node.displayName,
			userName=who.callerName,
			shouldConfirm=grant.shouldConfirm,
		)

	# ------------------------------------------------------------------ preflight

	def _preflight(self, conn: socket.socket, ip: str, caller: Caller | None) -> None:
		request = _readLine(conn, MAX_PREFLIGHT_BYTES)
		if request is None:
			return
		msgType = request.get("type")
		if msgType not in ("nvts_probe", "nvts_hello"):
			return
		if caller is None:
			_send(conn, type="nvts_refuse", reason=REFUSE_NOT_PERMITTED)
			return
		version = request.get("version", PROTOCOL_VERSION)
		if not isinstance(version, int) or version < PROTOCOL_VERSION:
			_send(conn, type="nvts_refuse", reason=REFUSE_UNSUPPORTED_VERSION)
			return
		busy = self._isBusy()
		if msgType == "nvts_probe":
			_send(conn, type="nvts_available", version=PROTOCOL_VERSION, host=self._hostName, busy=busy)
			return
		if busy:
			_send(conn, type="nvts_refuse", reason=REFUSE_BUSY)
			return
		if caller.shouldConfirm:
			with self._lock:
				isAlreadyAsking = caller.nodeID in self._pendingConsents
				self._pendingConsents.add(caller.nodeID)
			if isAlreadyAsking:
				_send(conn, type="nvts_refuse", reason=REFUSE_PENDING)
				return
			try:
				_send(conn, type="nvts_pending")
				isAllowed = self._waitForConsent(conn, caller)
			finally:
				with self._lock:
					self._pendingConsents.discard(caller.nodeID)
			if isAllowed is None:
				return
			if not isAllowed:
				self._log.info(f"Gatekeeper: {caller.userName} on {caller.machineName} declined")
				_send(conn, type="nvts_refuse", reason=REFUSE_DECLINED)
				return
		with self._lock:
			existing = self._admissions.get(ip)
			if existing is not None and existing.nodeID == caller.nodeID and existing.activeRelays:
				existing.caller = caller
			else:
				self._admissions[ip] = _Admission(
					nodeID=caller.nodeID,
					caller=caller,
					expiresAt=time.monotonic() + self._admissionTTL,
				)
		self._log.info(f"Gatekeeper: admitted {caller.userName} on {caller.machineName}")
		_send(
			conn,
			type="nvts_admit",
			version=PROTOCOL_VERSION,
			port=self.port,
			channel=self._channelKey,
			host=self._hostName,
		)

	def _consentTimeoutSeconds(self) -> float:
		timeout = self._consentTimeout
		return float(timeout() if callable(timeout) else timeout)

	def _waitForConsent(self, conn: socket.socket, caller: Caller) -> bool | None:
		"""Ask for consent and wait for the answer.

		Returns ``True`` or ``False`` for the answer, or ``None`` if there is none: the prompt timed
		out (the caller is told) or the caller hung up. Either way the prompt is closed by ending
		the future with :class:`ConsentTimedOut` or :class:`CallerLeft`.
		"""
		future = self._askConsent(caller)
		deadline = time.monotonic() + self._consentTimeoutSeconds()
		while True:
			remaining = deadline - time.monotonic()
			try:
				return future.result(timeout=max(0.0, min(HANGUP_CHECK_INTERVAL, remaining)))
			except FutureTimeoutError:
				pass
			except Exception:
				self._log.exception("Gatekeeper: consent prompt failed")
				return False
			if remaining <= 0:
				if _endConsent(future, ConsentTimedOut()):
					self._log.info(
						f"Gatekeeper: consent timed out for {caller.userName} on {caller.machineName}",
					)
					_send(conn, type="nvts_refuse", reason=REFUSE_TIMEOUT)
					return None
			elif _hasHungUp(conn) and _endConsent(future, CallerLeft()):
				self._log.info(f"Gatekeeper: {caller.userName} on {caller.machineName} hung up while asking")
				return None

	# ------------------------------------------------------------------ relay

	def _claimAdmission(self, caller: Caller) -> tuple[_Admission, bool] | None:
		with self._lock:
			admission = self._admissions.get(caller.ip)
			if admission is None or admission.nodeID != caller.nodeID:
				return None
			if admission.activeRelays == 0 and (
				admission.expiresAt is None or admission.expiresAt < time.monotonic()
			):
				del self._admissions[caller.ip]
				return None
			isReconnect = admission.hasRelayed
			admission.activeRelays += 1
			admission.hasRelayed = True
			admission.expiresAt = None
			return admission, isReconnect

	def _releaseAdmission(self, admission: _Admission) -> None:
		with self._lock:
			admission.activeRelays -= 1
			if admission.activeRelays <= 0:
				admission.activeRelays = 0
				admission.expiresAt = time.monotonic() + self._reconnectGrace

	def _relay(self, conn: socket.socket, caller: Caller) -> None:
		claimed = self._claimAdmission(caller)
		if claimed is None:
			self._log.warning(f"Gatekeeper: refused NVDA Remote connection from {caller.ip}: not admitted")
			return
		admission, isReconnect = claimed
		try:
			backend = socket.create_connection(self._backend, timeout=5)
		except OSError:
			self._log.exception("Gatekeeper: cannot reach NVDA's local relay server")
			self._releaseAdmission(admission)
			return
		self._track(backend)
		conn.settimeout(None)
		backend.settimeout(None)
		for s in (conn, backend):
			try:
				s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
			except OSError:
				pass
		if self._onRelayStarted is not None:
			self._onRelayStarted(admission.caller, isReconnect)
		other = threading.Thread(
			target=_pump,
			args=(backend, conn),
			name="tailscaleRemoteRelay",
			daemon=True,
		)
		other.start()
		_pump(conn, backend)
		other.join()
		self._untrack(backend)
		self._releaseAdmission(admission)
		if self._onRelayClosed is not None:
			self._onRelayClosed(admission.caller)


# ---------------------------------------------------------------------- helpers


def _closeQuietly(sock: socket.socket) -> None:
	try:
		sock.close()
	except OSError:
		pass


def _endConsent(future: Future[bool], reason: Exception) -> bool:
	"""End an unanswered consent request; ``False`` if it was answered in the meantime."""
	try:
		future.set_exception(reason)
	except Exception:  # noqa: BLE001 - already answered
		return False
	return True


def _hasHungUp(conn: socket.socket) -> bool:
	"""Whether the peer has closed the connection, without consuming any data."""
	try:
		readable, _w, _x = select.select([conn], [], [], 0)
		if not readable:
			return False
		return conn.recv(1, socket.MSG_PEEK) == b""
	except OSError:
		return True


def _pump(src: socket.socket, dst: socket.socket) -> None:
	"""Copy bytes from ``src`` to ``dst`` until either side closes, then close both."""
	try:
		while True:
			data = src.recv(65536)
			if not data:
				break
			dst.sendall(data)
	except OSError:
		pass
	finally:
		for s in (src, dst):
			try:
				s.shutdown(socket.SHUT_RDWR)
			except OSError:
				pass


def _readLine(conn: socket.socket, limit: int) -> dict[str, Any] | None:
	"""Read one newline-terminated JSON object of at most ``limit`` bytes."""
	buffer = b""
	while b"\n" not in buffer:
		try:
			chunk = conn.recv(limit + 1 - len(buffer))
		except OSError:
			return None
		if not chunk:
			return None
		buffer += chunk
		if len(buffer) > limit:
			return None
	line = buffer.split(b"\n", 1)[0]
	if len(line) > limit:
		return None
	try:
		obj = json.loads(line)
	except ValueError:
		return None
	return obj if isinstance(obj, dict) else None  # pyright: ignore[reportUnknownVariableType]


def _send(conn: socket.socket, **message: Any) -> None:
	try:
		conn.sendall(json.dumps(message, separators=(",", ":")).encode("utf-8") + b"\n")
	except OSError:
		pass
