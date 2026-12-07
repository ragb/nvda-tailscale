# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Controller side: list computers this user may control and request a session.

No NVDA imports. The client half of the gatekeeper protocol: probing computers and asking
to be admitted.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from .gatekeeper import GATEKEEPER_PORT, PROTOCOL_VERSION
from .grants import hasControllable
from .tailscaleApi import TailnetComputer, TailscaleState, WhoIs

PROBE_TIMEOUT_SECONDS = 2.0
SESSION_TIMEOUT_SECONDS = 40.0
"""Consent waits up to 30 s on the controlled computer, plus margin."""

REFUSE_UNREACHABLE = "unreachable"
REFUSE_PROTOCOL = "protocol_error"

Connect = Callable[[tuple[str, int], float], socket.socket]


def _defaultConnect(address: tuple[str, int], timeout: float) -> socket.socket:
	return socket.create_connection(address, timeout=timeout)


@dataclass(frozen=True)
class ProbeResult:
	"""What a controllable computer's gatekeeper answered to a probe."""

	isAvailable: bool
	isBusy: bool = False
	hostName: str | None = None
	refusal: str | None = None


@dataclass(frozen=True)
class ControllableComputer:
	"""A computer in the list of computers the user may control."""

	computer: TailnetComputer
	isAvailable: bool
	isBusy: bool = False

	@property
	def name(self) -> str:
		"""The name shown for the computer in the list."""
		return self.computer.displayName

	@property
	def address(self) -> str | None:
		"""The Tailscale address to connect to, if the computer has one."""
		return self.computer.primaryAddress


@dataclass(frozen=True)
class SessionAdmit:
	"""The gatekeeper admitted the caller: connect to ``port`` with the ``channel`` key."""

	port: int
	channel: str
	hostName: str


@dataclass(frozen=True)
class SessionRefuse:
	"""The gatekeeper refused the caller, for the given ``reason`` code."""

	reason: str


def _exchange(
	ip: str,
	message: dict[str, Any],
	timeout: float,
	connect: Connect,
	port: int,
	onMessage: Callable[[dict[str, Any]], bool],
) -> str | None:
	"""Send one request and feed reply lines to ``onMessage`` until it returns True.

	Returns ``None`` on success or a refusal code for transport problems.
	"""
	try:
		sock = connect((ip, port), timeout)
	except OSError:
		return REFUSE_UNREACHABLE
	with sock:
		try:
			sock.settimeout(timeout)
			sock.sendall(json.dumps(message).encode("utf-8") + b"\n")
			buffer = b""
			while True:
				while b"\n" in buffer:
					line, buffer = buffer.split(b"\n", 1)
					try:
						obj = json.loads(line)
					except ValueError:
						return REFUSE_PROTOCOL
					if not isinstance(obj, dict):
						return REFUSE_PROTOCOL
					if onMessage(obj):  # pyright: ignore[reportUnknownArgumentType]
						return None
				chunk = sock.recv(4096)
				if not chunk:
					return REFUSE_UNREACHABLE
				buffer += chunk
				if len(buffer) > 4096:
					return REFUSE_PROTOCOL
		except OSError:
			return REFUSE_UNREACHABLE


def probe(
	ip: str,
	*,
	port: int = GATEKEEPER_PORT,
	timeout: float = PROBE_TIMEOUT_SECONDS,
	connect: Connect = _defaultConnect,
) -> ProbeResult:
	"""Ask a gatekeeper whether this computer may control it (never prompts its user)."""
	result: list[ProbeResult] = []

	def onMessage(msg: dict[str, Any]) -> bool:
		if msg.get("type") == "nvts_available":
			host = msg.get("host")
			result.append(
				ProbeResult(
					isAvailable=True,
					isBusy=bool(msg.get("busy")),
					hostName=host if isinstance(host, str) else None,
				),
			)
		elif msg.get("type") == "nvts_refuse":
			reason = msg.get("reason")
			result.append(
				ProbeResult(
					isAvailable=False,
					refusal=reason if isinstance(reason, str) else REFUSE_PROTOCOL,
				),
			)
		else:
			return False
		return True

	error = _exchange(
		ip,
		{"type": "nvts_probe", "version": PROTOCOL_VERSION},
		timeout,
		connect,
		port,
		onMessage,
	)
	if result:
		return result[0]
	return ProbeResult(isAvailable=False, refusal=error or REFUSE_PROTOCOL)


def requestSession(
	ip: str,
	onPending: Callable[[], None],
	*,
	port: int = GATEKEEPER_PORT,
	timeout: float = SESSION_TIMEOUT_SECONDS,
	connect: Connect = _defaultConnect,
) -> SessionAdmit | SessionRefuse:
	"""Preflight ``nvts_hello``: returns the channel key on admission or a refusal code."""
	outcome: list[SessionAdmit | SessionRefuse] = []

	def onMessage(msg: dict[str, Any]) -> bool:
		kind = msg.get("type")
		if kind == "nvts_pending":
			onPending()
			return False
		if kind == "nvts_admit":
			channel = msg.get("channel")
			admitPort = msg.get("port", port)
			host = msg.get("host")
			if not isinstance(channel, str) or not channel or not isinstance(admitPort, int):
				outcome.append(SessionRefuse(REFUSE_PROTOCOL))
			else:
				outcome.append(
					SessionAdmit(
						port=admitPort,
						channel=channel,
						hostName=host if isinstance(host, str) else ip,
					),
				)
			return True
		if kind == "nvts_refuse":
			reason = msg.get("reason")
			outcome.append(SessionRefuse(reason if isinstance(reason, str) else REFUSE_PROTOCOL))
			return True
		return False

	error = _exchange(
		ip,
		{"type": "nvts_hello", "version": PROTOCOL_VERSION},
		timeout,
		connect,
		port,
		onMessage,
	)
	if outcome:
		return outcome[0]
	return SessionRefuse(error or REFUSE_PROTOCOL)


def _sortKey(entry: ControllableComputer) -> tuple[int, str]:
	rank = 0 if entry.isAvailable and entry.computer.isOnline else 1
	return rank, entry.name.casefold()


def discover(
	state: TailscaleState,
	*,
	probeFn: Callable[[str], ProbeResult] = probe,
	whoisFn: Callable[[str], WhoIs | None] | None = None,
	maxWorkers: int = 16,
) -> list[ControllableComputer]:
	"""Build the list of computers the current user may control.

	Online Windows peers are probed in parallel; those that answer ``nvts_available`` are listed.
	If ``whoisFn`` is given, peers with a reverse ``controllable`` grant are also listed even when
	offline or not currently allowing control.
	"""
	candidates: Sequence[TailnetComputer] = [
		p for p in state.peers if p.isWindows and p.isOnline and p.primaryAddress is not None
	]

	def _probeOne(computer: TailnetComputer) -> ProbeResult:
		return probeFn(computer.primaryAddress or "")

	probed: dict[str, ProbeResult] = {}
	if candidates:
		with ThreadPoolExecutor(max_workers=min(maxWorkers, len(candidates))) as pool:
			results = pool.map(_probeOne, candidates)
			for computer, result in zip(candidates, results, strict=True):
				probed[computer.stableID] = result
	entries: list[ControllableComputer] = []
	for computer in state.peers:
		result = probed.get(computer.stableID)
		if result is not None and result.isAvailable:
			entries.append(ControllableComputer(computer=computer, isAvailable=True, isBusy=result.isBusy))
			continue
		if whoisFn is None or not computer.isWindows or computer.primaryAddress is None:
			continue
		who = whoisFn(computer.primaryAddress)
		if who is not None and hasControllable(who.capMap):
			entries.append(ControllableComputer(computer=computer, isAvailable=False))
	entries.sort(key=_sortKey)
	return entries
