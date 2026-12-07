# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import json
import socket
import threading
import time
import unittest
from concurrent.futures import Future
from dataclasses import replace
from typing import Any

from tailscaleRemote.gatekeeper import (
	MAX_CONNECTIONS,
	Caller,
	CallerLeft,
	ConsentTimedOut,
	Gatekeeper,
)
from tailscaleRemote.grants import CAPABILITY
from tailscaleRemote.tailscaleApi import TailnetComputer, WhoIs

LOCAL = "127.0.0.1"


def _who(caps: dict[str, Any] | None, addresses: tuple[str, ...] = (LOCAL,)) -> WhoIs:
	return WhoIs(
		node=TailnetComputer(
			stableID="nA",
			displayName="helper-pc",
			dnsName="helper-pc.ts.net",
			addresses=addresses,
			os="windows",
			owner="Helper",
			isOnline=True,
		),
		userDisplayName="Helper",
		userLogin="helper@example.com",
		capMap=caps or {},
	)


class EchoBackend:
	"""Stands in for NVDA's loopback relay server: echoes bytes back, upper-cased."""

	def __init__(self) -> None:
		self.sock = socket.create_server((LOCAL, 0))
		self.port = self.sock.getsockname()[1]
		self.connections = 0
		threading.Thread(target=self._loop, daemon=True).start()

	def _loop(self) -> None:
		while True:
			try:
				conn, _ = self.sock.accept()
			except OSError:
				return
			self.connections += 1
			threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

	def _serve(self, conn: socket.socket) -> None:
		with conn:
			while data := conn.recv(4096):
				conn.sendall(data.upper())

	def close(self) -> None:
		self.sock.close()


class GatekeeperTestBase(unittest.TestCase):
	caps: dict[str, Any] | None = {CAPABILITY: [{"confirm": False}]}
	whoAddresses: tuple[str, ...] = (LOCAL,)

	def setUp(self) -> None:
		self.backend = EchoBackend()
		self.busy = False
		self.consent: Future[bool] | None = None
		self.consentCallers: list[Caller] = []
		self.started: list[tuple[Caller, bool]] = []
		self.closed: list[Caller] = []
		self.whoisResult: WhoIs | None = _who(self.caps, self.whoAddresses)
		self.gk = Gatekeeper(
			addresses=[LOCAL],
			selfNodeID="nSelf",
			port=0,
			channelKey="secret-key",
			backendPort=self.backend.port,
			whois=lambda ip: self.whoisResult,
			askConsent=self._ask,
			isBusy=lambda: self.busy,
			hostName="family-pc",
			onRelayStarted=lambda c, r: self.started.append((c, r)),
			onRelayClosed=self.closed.append,
			consentTimeout=0.5,
			firstByteTimeout=0.5,
			admissionTTL=2.0,
			reconnectGrace=2.0,
		)
		self.gk.start()

	def tearDown(self) -> None:
		self.gk.stop()
		self.backend.close()

	def _ask(self, caller: Caller) -> "Future[bool]":
		self.consentCallers.append(caller)
		self.consent = Future()
		return self.consent

	def connect(self) -> socket.socket:
		s = socket.create_connection((LOCAL, self.gk.port), timeout=3)
		self.addCleanup(s.close)
		return s

	def request(self, msg: dict[str, Any], sock: socket.socket | None = None) -> socket.socket:
		s = sock or self.connect()
		s.sendall(json.dumps(msg).encode() + b"\n")
		return s

	def readMsg(self, s: socket.socket) -> dict[str, Any] | None:
		buf = b""
		while b"\n" not in buf:
			chunk = s.recv(4096)
			if not chunk:
				return None
			buf += chunk
		return json.loads(buf.split(b"\n", 1)[0])

	def readAll(self, s: socket.socket) -> list[dict[str, Any]]:
		f = s.makefile("rb")
		return [json.loads(line) for line in f]

	def hello(self) -> dict[str, Any]:
		msgs = self.readAll(self.request({"type": "nvts_hello", "version": 1}))
		return msgs[-1]

	def relayRoundTrip(self, payload: bytes = b"\x16hello") -> bytes:
		s = self.connect()
		s.sendall(payload)
		received = b""
		try:
			while len(received) < len(payload):
				chunk = s.recv(4096)
				if not chunk:
					break
				received += chunk
		except ConnectionResetError:
			pass  # closed by the gatekeeper with our unread bytes pending
		s.close()
		return received


class TestNoConfirm(GatekeeperTestBase):
	def test_probe_permitted(self):
		msgs = self.readAll(self.request({"type": "nvts_probe", "version": 1}))
		self.assertEqual(msgs, [{"type": "nvts_available", "version": 1, "host": "family-pc", "busy": False}])

	def test_probe_reports_busy(self):
		self.busy = True
		msgs = self.readAll(self.request({"type": "nvts_probe", "version": 1}))
		self.assertTrue(msgs[0]["busy"])

	def test_hello_admits_without_prompt(self):
		msg = self.hello()
		self.assertEqual(msg["type"], "nvts_admit")
		self.assertEqual(msg["channel"], "secret-key")
		self.assertEqual(msg["port"], self.gk.port)
		self.assertEqual(self.consentCallers, [])

	def test_hello_busy(self):
		self.busy = True
		self.assertEqual(self.hello(), {"type": "nvts_refuse", "reason": "busy"})

	def test_unsupported_version(self):
		msgs = self.readAll(self.request({"type": "nvts_hello", "version": 0}))
		self.assertEqual(msgs, [{"type": "nvts_refuse", "reason": "unsupported_version"}])

	def test_relay_requires_admission(self):
		self.assertEqual(self.relayRoundTrip(), b"")
		self.assertEqual(self.backend.connections, 0)

	def test_relay_after_admission(self):
		self.hello()
		self.assertEqual(self.relayRoundTrip(b"\x16abc"), b"\x16ABC")
		self.assertEqual(len(self.started), 1)
		self.assertFalse(self.started[0][1])
		self.assertEqual(self.started[0][0].userName, "Helper")

	def test_reconnect_within_session(self):
		self.hello()
		self.assertEqual(self.relayRoundTrip(b"\x16one"), b"\x16ONE")
		deadline = time.time() + 2
		while not self.closed and time.time() < deadline:
			time.sleep(0.02)
		self.assertEqual(len(self.closed), 1)
		# NVDA's reconnector comes back without a new preflight.
		self.assertEqual(self.relayRoundTrip(b"\x16two"), b"\x16TWO")
		self.assertTrue(self.started[-1][1])

	def test_admission_expires(self):
		self.gk._admissionTTL = 0.0  # pyright: ignore[reportPrivateUsage]
		self.hello()
		time.sleep(0.05)
		self.assertEqual(self.relayRoundTrip(), b"")

	def assertClosedByPeer(self, s: socket.socket) -> None:
		try:
			self.assertEqual(s.recv(10), b"")
		except ConnectionResetError:
			pass  # closed with our unread bytes pending

	def test_garbage_first_byte_closed(self):
		s = self.connect()
		s.sendall(b"GET / HTTP/1.1\r\n\r\n")
		self.assertClosedByPeer(s)

	def test_oversized_preflight_closed(self):
		s = self.connect()
		s.sendall(b"{" + b"x" * 5000)
		self.assertClosedByPeer(s)

	def test_silent_client_closed(self):
		s = self.connect()
		s.settimeout(3)
		self.assertEqual(s.recv(10), b"")

	def test_rejects_wildcard_bind(self):
		with self.assertRaises(ValueError):
			Gatekeeper(
				addresses=["0.0.0.0"],
				selfNodeID="nSelf",
				channelKey="k",
				backendPort=1,
				whois=lambda ip: None,
				askConsent=self._ask,
				isBusy=lambda: False,
				hostName="x",
			)


class TestNotPermitted(GatekeeperTestBase):
	caps = None

	def test_probe_refused(self):
		msgs = self.readAll(self.request({"type": "nvts_probe", "version": 1}))
		self.assertEqual(msgs, [{"type": "nvts_refuse", "reason": "not_permitted"}])

	def test_hello_refused(self):
		self.assertEqual(self.hello(), {"type": "nvts_refuse", "reason": "not_permitted"})

	def test_not_a_tailnet_node(self):
		self.whoisResult = None
		self.assertEqual(self.hello(), {"type": "nvts_refuse", "reason": "not_permitted"})


class TestSelfConnection(GatekeeperTestBase):
	def test_connection_from_this_computer_refused(self):
		# A local process connecting to this computer's own Tailscale address: whois names this
		# computer, which carries the "own computers" grant without confirmation.
		self.whoisResult = replace(self.whoisResult, node=replace(self.whoisResult.node, stableID="nSelf"))
		self.assertEqual(self.hello(), {"type": "nvts_refuse", "reason": "not_permitted"})
		self.assertEqual(self.consentCallers, [])
		self.assertEqual(self.relayRoundTrip(), b"")


class TestSubnetRouted(GatekeeperTestBase):
	whoAddresses = ("100.64.0.9",)

	def test_address_not_owned_by_node_refused(self):
		self.assertEqual(self.hello(), {"type": "nvts_refuse", "reason": "not_permitted"})


class TestConfirm(GatekeeperTestBase):
	caps = {CAPABILITY: [{}]}

	def _startHello(self) -> socket.socket:
		s = self.request({"type": "nvts_hello", "version": 1})
		self.assertEqual(self.readMsg(s), {"type": "nvts_pending"})
		deadline = time.time() + 2
		while self.consent is None and time.time() < deadline:
			time.sleep(0.01)
		return s

	def test_allow(self):
		s = self._startHello()
		assert self.consent is not None
		self.assertEqual(self.consentCallers[0].machineName, "helper-pc")
		self.consent.set_result(True)
		self.assertEqual(self.readMsg(s)["type"], "nvts_admit")

	def test_decline(self):
		s = self._startHello()
		assert self.consent is not None
		self.consent.set_result(False)
		self.assertEqual(self.readMsg(s), {"type": "nvts_refuse", "reason": "declined"})

	def test_timeout(self):
		s = self._startHello()
		self.assertEqual(self.readMsg(s), {"type": "nvts_refuse", "reason": "timeout"})

	def test_caller_hangs_up_while_asking(self):
		s = self._startHello()
		consent = self.consent
		assert consent is not None
		s.close()
		deadline = time.time() + 3
		while not consent.done() and time.time() < deadline:
			time.sleep(0.02)
		self.assertIsInstance(consent.exception(), CallerLeft)
		self.assertEqual(self.relayRoundTrip(), b"")

	def test_timeout_ends_the_prompt(self):
		s = self._startHello()
		consent = self.consent
		assert consent is not None
		self.assertEqual(self.readMsg(s), {"type": "nvts_refuse", "reason": "timeout"})
		self.assertIsInstance(consent.exception(), ConsentTimedOut)

	def test_one_prompt_at_a_time_per_caller(self):
		first = self._startHello()
		self.assertEqual(self.hello(), {"type": "nvts_refuse", "reason": "pending"})
		self.assertEqual(len(self.consentCallers), 1)
		assert self.consent is not None
		self.consent.set_result(True)
		self.assertEqual(self.readMsg(first)["type"], "nvts_admit")

	def test_probe_never_prompts(self):
		msgs = self.readAll(self.request({"type": "nvts_probe", "version": 1}))
		self.assertEqual(msgs[0]["type"], "nvts_available")
		self.assertEqual(self.consentCallers, [])


class TestConsentTimeoutSetting(GatekeeperTestBase):
	caps = {CAPABILITY: [{}]}

	def test_read_each_time(self):
		seconds = [0.2]
		self.gk._consentTimeout = lambda: seconds[0]  # pyright: ignore[reportPrivateUsage]
		start = time.monotonic()
		self.assertEqual(self.hello(), {"type": "nvts_refuse", "reason": "timeout"})
		self.assertLess(time.monotonic() - start, 0.45)


class TestLimits(GatekeeperTestBase):
	def test_connections_over_the_limit_are_closed(self):
		held = [self.connect() for _ in range(MAX_CONNECTIONS)]
		time.sleep(0.2)
		extra = self.connect()
		extra.settimeout(2)
		self.assertEqual(extra.recv(1), b"")
		for s in held:
			s.close()


class TestDefaultSocketTimeout(GatekeeperTestBase):
	"""NVDA sets a default socket timeout at startup; the gatekeeper must keep accepting past it."""

	def setUp(self) -> None:
		previous = socket.getdefaulttimeout()
		socket.setdefaulttimeout(0.2)
		self.addCleanup(socket.setdefaulttimeout, previous)
		super().setUp()

	def test_still_accepts_after_a_quiet_spell(self):
		time.sleep(0.5)
		msgs = self.readAll(self.request({"type": "nvts_probe", "version": 1}))
		self.assertEqual(msgs[0]["type"], "nvts_available")


if __name__ == "__main__":
	unittest.main()
