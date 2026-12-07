# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import json
import socket
import threading
import unittest
from typing import Any

from tailscaleRemote import discovery
from tailscaleRemote.discovery import ProbeResult, SessionAdmit, SessionRefuse
from tailscaleRemote.grants import CAPABILITY
from tailscaleRemote.tailscaleApi import Availability, TailnetComputer, TailscaleState, WhoIs


def _peer(
	stableID: str, name: str, *, os: str = "windows", isOnline: bool = True, ip: str = "",
) -> TailnetComputer:
	return TailnetComputer(
		stableID=stableID,
		displayName=name,
		dnsName=f"{name}.ts.net",
		addresses=(ip or f"100.64.0.{len(stableID)}",),
		os=os,
		owner="Owner",
		isOnline=isOnline,
	)


class TestDiscover(unittest.TestCase):
	def setUp(self) -> None:
		self.peers = (
			_peer("a", "zeta", ip="100.64.0.1"),
			_peer("b", "alpha", ip="100.64.0.2"),
			_peer("c", "linuxbox", os="linux", ip="100.64.0.3"),
			_peer("d", "sleepy", isOnline=False, ip="100.64.0.4"),
			_peer("e", "denied", ip="100.64.0.5"),
		)
		self.state = TailscaleState(Availability.RUNNING, peers=self.peers)
		self.probed: list[str] = []

	def probe(self, ip: str) -> ProbeResult:
		self.probed.append(ip)
		if ip == "100.64.0.5":
			return ProbeResult(isAvailable=False, refusal="not_permitted")
		return ProbeResult(isAvailable=True, isBusy=ip == "100.64.0.1")

	def test_probes_online_windows_only_and_sorts(self):
		entries = discovery.discover(self.state, probeFn=self.probe)
		self.assertEqual(sorted(self.probed), ["100.64.0.1", "100.64.0.2", "100.64.0.5"])
		self.assertEqual([e.name for e in entries], ["alpha", "zeta"])
		self.assertTrue(entries[1].isBusy)

	def test_controllable_reverse_grant_lists_offline(self):
		def whois(ip: str) -> WhoIs | None:
			caps = {CAPABILITY: [{"role": "controllable"}]} if ip == "100.64.0.4" else {}
			return WhoIs(node=_peer("x", "x"), userDisplayName="", userLogin="", capMap=caps)

		entries = discovery.discover(self.state, probeFn=self.probe, whoisFn=whois)
		self.assertEqual([e.name for e in entries], ["alpha", "zeta", "sleepy"])
		self.assertFalse(entries[2].isAvailable)

	def test_empty(self):
		self.assertEqual(discovery.discover(TailscaleState(Availability.RUNNING), probeFn=self.probe), [])


class FakeGatekeeper:
	"""Serves one scripted reply sequence per connection."""

	def __init__(self, replies: list[dict[str, Any]], closeAfter: bool = True) -> None:
		self.sock = socket.create_server(("127.0.0.1", 0))
		self.port = self.sock.getsockname()[1]
		self.replies = replies
		self.closeAfter = closeAfter
		self.requests: list[dict[str, Any]] = []
		threading.Thread(target=self._serve, daemon=True).start()

	def _serve(self) -> None:
		try:
			conn, _ = self.sock.accept()
		except OSError:
			return
		with conn:
			line = conn.makefile("rb").readline()
			self.requests.append(json.loads(line))
			for reply in self.replies:
				conn.sendall(json.dumps(reply).encode() + b"\n")
			if not self.closeAfter:
				conn.recv(1)

	def close(self) -> None:
		self.sock.close()


class TestRequestSession(unittest.TestCase):
	def run_session(self, replies: list[dict[str, Any]], **kw: Any):
		gk = FakeGatekeeper(replies, **kw)
		self.addCleanup(gk.close)
		pending: list[bool] = []
		result = discovery.requestSession("127.0.0.1", lambda: pending.append(True), port=gk.port, timeout=1)
		return gk, pending, result

	def test_admit(self):
		gk, pending, result = self.run_session(
			[{"type": "nvts_admit", "version": 1, "port": 6838, "channel": "k", "host": "family-pc"}],
		)
		self.assertEqual(gk.requests, [{"type": "nvts_hello", "version": 1}])
		self.assertEqual(result, SessionAdmit(port=6838, channel="k", hostName="family-pc"))
		self.assertEqual(pending, [])

	def test_pending_then_admit(self):
		_, pending, result = self.run_session(
			[{"type": "nvts_pending"}, {"type": "nvts_admit", "port": 6838, "channel": "k", "host": "h"}],
		)
		self.assertEqual(pending, [True])
		self.assertIsInstance(result, SessionAdmit)

	def test_refuse_codes(self):
		for code in ("not_permitted", "declined", "timeout", "busy"):
			with self.subTest(code=code):
				_, _, result = self.run_session([{"type": "nvts_refuse", "reason": code}])
				self.assertEqual(result, SessionRefuse(code))

	def test_bad_admit(self):
		_, _, result = self.run_session([{"type": "nvts_admit", "port": 6838}])
		self.assertEqual(result, SessionRefuse("protocol_error"))

	def test_timeout_without_answer(self):
		_, _, result = self.run_session([{"type": "nvts_pending"}], closeAfter=False)
		self.assertEqual(result, SessionRefuse("unreachable"))

	def test_unreachable(self):
		s = socket.create_server(("127.0.0.1", 0))
		port = s.getsockname()[1]
		s.close()
		result = discovery.requestSession("127.0.0.1", lambda: None, port=port, timeout=1)
		self.assertEqual(result, SessionRefuse("unreachable"))


class TestProbe(unittest.TestCase):
	def test_available(self):
		gk = FakeGatekeeper([{"type": "nvts_available", "version": 1, "host": "h", "busy": True}])
		self.addCleanup(gk.close)
		result = discovery.probe("127.0.0.1", port=gk.port, timeout=1)
		self.assertEqual(result, ProbeResult(isAvailable=True, isBusy=True, hostName="h"))
		self.assertEqual(gk.requests[0]["type"], "nvts_probe")

	def test_refused(self):
		gk = FakeGatekeeper([{"type": "nvts_refuse", "reason": "not_permitted"}])
		self.addCleanup(gk.close)
		self.assertEqual(
			discovery.probe("127.0.0.1", port=gk.port, timeout=1),
			ProbeResult(isAvailable=False, refusal="not_permitted"),
		)


if __name__ == "__main__":
	unittest.main()
