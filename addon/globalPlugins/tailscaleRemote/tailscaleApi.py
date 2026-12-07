# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Read-only client for the local Tailscale LocalAPI.

This module has no NVDA imports so it can be unit-tested outside NVDA.

The LocalAPI is reached through the Windows named pipe used by tailscaled
(tailscale/tailscale ``paths/paths.go``). The pipe MUST be opened with
``SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION`` (as go-winio does); a plain ``open()``
is rejected with HTTP 401 "Unable to impersonate using a named pipe until data has been read".

The LocalAPI is not a stable API, so parsing is tolerant: missing fields get defaults and
unexpected shapes map to :attr:`Availability.API_ERROR`.
"""

from __future__ import annotations

import http.client
import io
import json
import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import quote

PIPE_PATH = r"\\.\pipe\ProtectedPrefix\Administrators\Tailscale\tailscaled"
"""tailscaled's LocalAPI pipe on Windows."""

DEFAULT_TIMEOUT_SECONDS = 5.0


class PipeNotFoundError(OSError):
	"""The LocalAPI pipe does not exist: Tailscale is not installed or not running."""


Transport = Callable[[str], tuple[int, bytes]]
"""Performs ``GET <path>`` against the LocalAPI and returns ``(status, body)``."""


class Availability(StrEnum):
	"""Local Tailscale availability."""

	NOT_INSTALLED = "notInstalled"
	NOT_RUNNING = "notRunning"
	IN_USE_BY_OTHER_USER = "inUseByOtherUser"
	NEEDS_LOGIN = "needsLogin"
	NEEDS_MACHINE_AUTH = "needsMachineAuth"
	STOPPED = "stopped"
	STARTING = "starting"
	RUNNING = "running"
	API_ERROR = "apiError"


_BACKEND_STATES: dict[str, Availability] = {
	# ipn/backend.go: NoState, InUseOtherUser, NeedsLogin, NeedsMachineAuth, Stopped, Starting, Running
	"NoState": Availability.STARTING,
	"InUseOtherUser": Availability.IN_USE_BY_OTHER_USER,
	"NeedsLogin": Availability.NEEDS_LOGIN,
	"NeedsMachineAuth": Availability.NEEDS_MACHINE_AUTH,
	"Stopped": Availability.STOPPED,
	"Starting": Availability.STARTING,
	"Running": Availability.RUNNING,
}


@dataclass(frozen=True)
class TailnetComputer:
	"""A machine on the tailnet."""

	stableID: str
	displayName: str
	dnsName: str
	addresses: tuple[str, ...]
	os: str
	owner: str
	isOnline: bool
	isShared: bool = False
	isTagged: bool = False

	@property
	def isWindows(self) -> bool:
		"""Whether the computer runs Windows, and so can run NVDA."""
		return self.os.lower() == "windows"

	@property
	def primaryAddress(self) -> str | None:
		"""The first IPv4 Tailscale address, else the first address."""
		for addr in self.addresses:
			if ":" not in addr:
				return addr
		return self.addresses[0] if self.addresses else None


@dataclass(frozen=True)
class TailscaleState:
	"""Snapshot of the local Tailscale client."""

	availability: Availability
	authURL: str | None = None
	selfNode: TailnetComputer | None = None
	isKeyExpired: bool = False
	peers: tuple[TailnetComputer, ...] = ()
	detail: str = ""
	people: tuple[str, ...] = ()
	"""Login names of tailnet users and tags of tailnet computers, for policy setup."""
	selfLogin: str = ""
	"""Login name of the user signed in on this computer ("" if tagged or unknown)."""


@dataclass(frozen=True)
class WhoIs:
	"""Result of a LocalAPI whois lookup."""

	node: TailnetComputer
	userDisplayName: str
	userLogin: str
	capMap: Mapping[str, Any] = field(default_factory=dict[str, Any])

	@property
	def callerName(self) -> str:
		"""Human name of the caller: the user's display name, or the node's tags."""
		return self.userDisplayName or self.userLogin or self.node.owner


# ---------------------------------------------------------------------------
# Transport over the Windows named pipe


class _ReaderSock:
	"""Minimal socket-like adapter so :class:`http.client.HTTPResponse` can read from a file."""

	def __init__(self, reader: io.BufferedReader) -> None:
		super().__init__()
		self._reader = reader

	def makefile(self, *args: object, **kwargs: object) -> io.BufferedReader:
		"""Return the buffered reader, as :class:`http.client.HTTPResponse` expects of a socket."""
		return self._reader


def _pipeRequest(path: str, cancel: _PipeCancel, pipePath: str = PIPE_PATH) -> tuple[int, bytes]:
	import ctypes
	import msvcrt
	import time
	from ctypes import wintypes

	GENERIC_READ = 0x80000000
	GENERIC_WRITE = 0x40000000
	OPEN_EXISTING = 3
	SECURITY_SQOS_PRESENT = 0x00100000
	SECURITY_IDENTIFICATION = 0x00010000
	ERROR_FILE_NOT_FOUND = 2
	ERROR_PIPE_BUSY = 231
	INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

	kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
	createFile = kernel32.CreateFileW
	createFile.restype = wintypes.HANDLE
	createFile.argtypes = [
		wintypes.LPCWSTR,
		wintypes.DWORD,
		wintypes.DWORD,
		ctypes.c_void_p,
		wintypes.DWORD,
		wintypes.DWORD,
		wintypes.HANDLE,
	]
	handle = INVALID_HANDLE_VALUE
	for _attempt in range(5):
		handle = createFile(
			pipePath,
			GENERIC_READ | GENERIC_WRITE,
			0,
			None,
			OPEN_EXISTING,
			SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION,
			None,
		)
		if handle != INVALID_HANDLE_VALUE:
			break
		err = ctypes.get_last_error()
		if err == ERROR_FILE_NOT_FOUND:
			raise PipeNotFoundError(err, "Tailscale LocalAPI pipe not found")
		if err != ERROR_PIPE_BUSY:
			raise OSError(err, ctypes.FormatError(err))
		time.sleep(0.1)
	else:
		raise OSError(ERROR_PIPE_BUSY, "Tailscale LocalAPI pipe busy")
	fd = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
	with open(fd, "r+b", buffering=0) as pipe:
		if not cancel.register(handle):
			raise TimeoutError("Tailscale LocalAPI request was cancelled")
		response: http.client.HTTPResponse | None = None
		try:
			request = f"GET {path} HTTP/1.1\r\nHost: local-tailscaled.sock\r\nConnection: close\r\n\r\n"
			_discard = pipe.write(request.encode("ascii"))
			response = http.client.HTTPResponse(_ReaderSock(io.BufferedReader(pipe)))  # type: ignore[arg-type]
			response.begin()
			return response.status, response.read()
		finally:
			if response is not None:
				response.close()
			# Unregister before the handle is closed, so a late cancel never touches a reused handle.
			cancel.unregister()


class _PipeCancel:
	"""Lets the calling thread abort a pipe request that is blocked in another thread."""

	def __init__(self) -> None:
		super().__init__()
		self._lock = threading.Lock()
		self._handle: int | None = None
		self._isCancelled = False

	def register(self, handle: int) -> bool:
		"""Remember the pipe handle; ``False`` if the request was already cancelled."""
		with self._lock:
			if self._isCancelled:
				return False
			self._handle = handle
			return True

	def unregister(self) -> None:
		"""Forget the handle; called before it is closed."""
		with self._lock:
			self._handle = None

	def cancel(self) -> None:
		"""Abort any read or write in progress on the registered handle (``CancelIoEx``)."""
		import ctypes
		from ctypes import wintypes

		with self._lock:
			self._isCancelled = True
			if self._handle is None:
				return
			cancelIoEx = ctypes.WinDLL("kernel32", use_last_error=True).CancelIoEx
			cancelIoEx.restype = wintypes.BOOL
			cancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
			_discard = cancelIoEx(self._handle, None)


def pipeTransport(
	path: str,
	timeout: float = DEFAULT_TIMEOUT_SECONDS,
	pipePath: str = PIPE_PATH,
) -> tuple[int, bytes]:
	"""GET ``path`` from the LocalAPI over the named pipe, giving up after ``timeout`` seconds."""
	result: list[tuple[int, bytes]] = []
	error: list[BaseException] = []
	cancel = _PipeCancel()

	def work() -> None:
		try:
			result.append(_pipeRequest(path, cancel, pipePath))
		except BaseException as e:  # noqa: BLE001 - re-raised in the calling thread
			error.append(e)

	worker = threading.Thread(target=work, name="tailscaleLocalAPI", daemon=True)
	worker.start()
	worker.join(timeout)
	if worker.is_alive():
		# Abort the blocked read or write, so the worker thread ends and the pipe handle is closed.
		cancel.cancel()
		raise TimeoutError(f"Tailscale LocalAPI did not answer {path} within {timeout} s")
	if error:
		raise error[0]
	return result[0]


def isTailscaleInstalled() -> bool:
	"""Whether the Tailscale for Windows client appears to be installed."""
	for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
		base = os.environ.get(env)
		if base and os.path.isfile(os.path.join(base, "Tailscale", "tailscale-ipn.exe")):
			return True
	return False


def tailscaleAppPath() -> str | None:
	"""Path of the Tailscale tray app, if installed."""
	for env in ("ProgramFiles", "ProgramW6432"):
		base = os.environ.get(env)
		if base:
			path = os.path.join(base, "Tailscale", "tailscale-ipn.exe")
			if os.path.isfile(path):
				return path
	return None


# ---------------------------------------------------------------------------
# Parsing


def _str(obj: Mapping[str, Any], key: str) -> str:
	value = obj.get(key)
	return value if isinstance(value, str) else ""


def _strList(obj: Mapping[str, Any], key: str) -> tuple[str, ...]:
	value = obj.get(key)
	if not isinstance(value, list):
		return ()
	return tuple(v for v in value if isinstance(v, str))  # pyright: ignore[reportUnknownVariableType]


def _stripPrefixLen(addr: str) -> str:
	return addr.split("/", 1)[0]


def _parseTime(value: object) -> datetime | None:
	if not isinstance(value, str) or not value or value.startswith("0001-"):
		return None
	try:
		return datetime.fromisoformat(value.replace("Z", "+00:00"))
	except ValueError:
		return None


def _owner(users: Mapping[str, Any], userID: object, tags: tuple[str, ...]) -> str:
	if tags:
		return ", ".join(t.removeprefix("tag:") for t in tags)
	user = users.get(str(userID))
	if isinstance(user, dict):
		u: dict[str, Any] = user  # pyright: ignore[reportUnknownVariableType]
		return _str(u, "DisplayName") or _str(u, "LoginName")
	return ""


def _parsePeer(peer: Mapping[str, Any], users: Mapping[str, Any]) -> TailnetComputer:
	tags = _strList(peer, "Tags")
	dnsName = _str(peer, "DNSName").rstrip(".")
	return TailnetComputer(
		stableID=_str(peer, "ID"),
		displayName=_str(peer, "HostName") or dnsName.split(".", 1)[0],
		dnsName=dnsName,
		addresses=_strList(peer, "TailscaleIPs"),
		os=_str(peer, "OS"),
		owner=_owner(users, peer.get("UserID"), tags),
		isOnline=bool(peer.get("Online")),
		isShared=bool(peer.get("ShareeNode")),
		isTagged=bool(tags),
	)


def parseStatus(status: int, body: bytes, now: datetime | None = None) -> TailscaleState:
	"""Map a ``/localapi/v0/status`` response to a :class:`TailscaleState`."""
	if status in (401, 403):
		text = body.decode("utf-8", "replace")
		if "in use" in text.lower():
			return TailscaleState(Availability.IN_USE_BY_OTHER_USER, detail=text.strip())
		return TailscaleState(Availability.API_ERROR, detail=text.strip())
	if status != 200:
		return TailscaleState(Availability.API_ERROR, detail=f"HTTP {status}")
	try:
		data = json.loads(body)
	except ValueError:
		return TailscaleState(Availability.API_ERROR, detail="invalid JSON")
	if not isinstance(data, dict):
		return TailscaleState(Availability.API_ERROR, detail="unexpected status shape")
	st: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
	availability = _BACKEND_STATES.get(_str(st, "BackendState"), Availability.API_ERROR)
	usersRaw = st.get("User")
	users: dict[str, Any] = usersRaw if isinstance(usersRaw, dict) else {}  # pyright: ignore[reportUnknownVariableType]
	selfRaw = st.get("Self")
	selfNode = _parsePeer(selfRaw, users) if isinstance(selfRaw, dict) else None  # pyright: ignore[reportUnknownArgumentType]
	isKeyExpired = False
	if isinstance(selfRaw, dict):
		selfDict: dict[str, Any] = selfRaw  # pyright: ignore[reportUnknownVariableType]
		expiry = _parseTime(selfDict.get("KeyExpiry"))
		isKeyExpired = bool(selfDict.get("Expired")) or (
			expiry is not None and expiry <= (now or datetime.now(UTC))
		)
	peersRaw = st.get("Peer")
	peers: list[TailnetComputer] = []
	tags: set[str] = set()
	if isinstance(selfRaw, dict):
		tags.update(_strList(selfRaw, "Tags"))  # pyright: ignore[reportUnknownArgumentType]
	if isinstance(peersRaw, dict):
		for peer in peersRaw.values():  # pyright: ignore[reportUnknownVariableType]
			if isinstance(peer, dict):
				peers.append(_parsePeer(peer, users))  # pyright: ignore[reportUnknownArgumentType]
				tags.update(_strList(peer, "Tags"))  # pyright: ignore[reportUnknownArgumentType]
	return TailscaleState(
		availability=availability,
		authURL=_str(st, "AuthURL") or None,
		selfNode=selfNode,
		isKeyExpired=isKeyExpired,
		peers=tuple(peers),
		people=_people(users, tags),
		selfLogin=_selfLogin(selfRaw, users),  # pyright: ignore[reportUnknownArgumentType]
	)


def _selfLogin(selfRaw: object, users: Mapping[str, Any]) -> str:
	"""The signed-in user's login, as ``tailscale whoami`` shows it; "" for tagged computers."""
	if not isinstance(selfRaw, dict):
		return ""
	node: dict[str, Any] = selfRaw  # pyright: ignore[reportUnknownVariableType]
	if _strList(node, "Tags"):
		return ""
	user = users.get(str(node.get("UserID")))
	if not isinstance(user, dict):
		return ""
	login = _str(user, "LoginName")  # pyright: ignore[reportUnknownArgumentType]
	return login if "@" in login else ""


def _people(users: Mapping[str, Any], tags: set[str]) -> tuple[str, ...]:
	"""Sorted user logins (an ``@`` login, not the ``tagged-devices`` pseudo-user), then tags."""
	logins: set[str] = set()
	for user in users.values():
		if isinstance(user, dict):
			login = _str(user, "LoginName")  # pyright: ignore[reportUnknownArgumentType]
			if "@" in login:
				logins.add(login)
	return tuple(sorted(logins, key=str.lower)) + tuple(sorted(tags))


def parseWhois(status: int, body: bytes) -> WhoIs | None:
	"""Map a ``/localapi/v0/whois`` response; ``None`` if the address is not a tailnet node."""
	if status != 200:
		return None
	try:
		data = json.loads(body)
	except ValueError:
		return None
	if not isinstance(data, dict):
		return None
	who: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
	nodeRaw = who.get("Node")
	if not isinstance(nodeRaw, dict):
		return None
	node: dict[str, Any] = nodeRaw  # pyright: ignore[reportUnknownVariableType]
	hostinfoRaw = node.get("Hostinfo")
	hostinfo: dict[str, Any] = hostinfoRaw if isinstance(hostinfoRaw, dict) else {}  # pyright: ignore[reportUnknownVariableType]
	profileRaw = who.get("UserProfile")
	profile: dict[str, Any] = profileRaw if isinstance(profileRaw, dict) else {}  # pyright: ignore[reportUnknownVariableType]
	tags = _strList(node, "Tags")
	dnsName = _str(node, "Name").rstrip(".")
	displayName = _str(hostinfo, "Hostname") or _str(node, "ComputedName") or dnsName.split(".", 1)[0]
	userDisplay = "" if tags else _str(profile, "DisplayName")
	userLogin = "" if tags else _str(profile, "LoginName")
	computer = TailnetComputer(
		stableID=_str(node, "StableID") or str(node.get("ID", "")),
		displayName=displayName,
		dnsName=dnsName,
		addresses=tuple(_stripPrefixLen(a) for a in _strList(node, "Addresses")),
		os=_str(hostinfo, "OS"),
		owner=", ".join(t.removeprefix("tag:") for t in tags) if tags else (userDisplay or userLogin),
		isOnline=bool(node.get("Online", True)),
		isShared=bool(node.get("Sharer")),
		isTagged=bool(tags),
	)
	capRaw = who.get("CapMap")
	capMap: dict[str, Any] = capRaw if isinstance(capRaw, dict) else {}  # pyright: ignore[reportUnknownVariableType]
	return WhoIs(node=computer, userDisplayName=userDisplay, userLogin=userLogin, capMap=capMap)


# ---------------------------------------------------------------------------
# Public API


def getState(
	transport: Transport = pipeTransport,
	isInstalled: Callable[[], bool] = isTailscaleInstalled,
) -> TailscaleState:
	"""Return the current local Tailscale state. Never raises."""
	try:
		status, body = transport("/localapi/v0/status")
	except PipeNotFoundError:
		if isInstalled():
			return TailscaleState(Availability.NOT_RUNNING)
		return TailscaleState(Availability.NOT_INSTALLED)
	except (OSError, TimeoutError, http.client.HTTPException) as e:
		return TailscaleState(Availability.API_ERROR, detail=str(e))
	return parseStatus(status, body)


def whois(ip: str, port: int = 0, transport: Transport = pipeTransport) -> WhoIs | None:
	"""Look up the tailnet node and capabilities for ``ip``. ``None`` if unknown or on error."""
	host = f"[{ip}]" if ":" in ip else ip
	try:
		status, body = transport(f"/localapi/v0/whois?addr={quote(f'{host}:{port}', safe='')}")
	except (OSError, TimeoutError, http.client.HTTPException):
		return None
	return parseWhois(status, body)
