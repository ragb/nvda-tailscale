# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import json
import unittest
from datetime import UTC, datetime
from typing import Any

from tailscaleRemote import tailscaleApi as t
from tailscaleRemote.tailscaleApi import Availability


def _status(**overrides: Any) -> dict[str, Any]:
	base: dict[str, Any] = {
		"BackendState": "Running",
		"AuthURL": "",
		"Self": {
			"ID": "nSelf",
			"HostName": "me-pc",
			"DNSName": "me-pc.tail1.ts.net.",
			"OS": "windows",
			"UserID": 1,
			"TailscaleIPs": ["100.64.0.1", "fd7a::1"],
			"Online": True,
			"KeyExpiry": "2099-01-01T00:00:00Z",
		},
		"User": {
			"1": {"LoginName": "me@example.com", "DisplayName": "Me"},
			"2": {"LoginName": "mum@example.com", "DisplayName": "Mum"},
		},
		"Peer": {
			"key1": {
				"ID": "nMum",
				"HostName": "mum-laptop",
				"DNSName": "mum-laptop.tail1.ts.net.",
				"OS": "windows",
				"UserID": 2,
				"TailscaleIPs": ["100.64.0.2"],
				"Online": True,
			},
			"key2": {
				"ID": "nSrv",
				"HostName": "server",
				"DNSName": "server.tail1.ts.net.",
				"OS": "linux",
				"UserID": 3,
				"Tags": ["tag:server"],
				"TailscaleIPs": ["100.64.0.3"],
				"Online": False,
			},
			"key3": {
				"ID": "nShared",
				"HostName": "friend",
				"OS": "windows",
				"UserID": 9,
				"TailscaleIPs": ["100.64.0.4"],
				"ShareeNode": True,
			},
		},
	}
	base.update(overrides)
	return base


def _transport(status: int, body: bytes):
	def transport(path: str) -> tuple[int, bytes]:
		return status, body

	return transport


class TestGetState(unittest.TestCase):
	def test_backend_states(self):
		cases = {
			"NoState": Availability.STARTING,
			"InUseOtherUser": Availability.IN_USE_BY_OTHER_USER,
			"NeedsLogin": Availability.NEEDS_LOGIN,
			"NeedsMachineAuth": Availability.NEEDS_MACHINE_AUTH,
			"Stopped": Availability.STOPPED,
			"Starting": Availability.STARTING,
			"Running": Availability.RUNNING,
			"SomethingNew": Availability.API_ERROR,
		}
		for backend, expected in cases.items():
			with self.subTest(backend=backend):
				body = json.dumps(_status(BackendState=backend)).encode()
				self.assertEqual(t.getState(_transport(200, body)).availability, expected)

	def test_auth_url(self):
		body = json.dumps(_status(BackendState="NeedsLogin", AuthURL="https://login.example/x")).encode()
		self.assertEqual(t.getState(_transport(200, body)).authURL, "https://login.example/x")

	def test_in_use_other_user_http(self):
		state = t.getState(_transport(401, b"Tailscale already in use by OTHERPC\\bob"))
		self.assertEqual(state.availability, Availability.IN_USE_BY_OTHER_USER)

	def test_other_http_errors(self):
		self.assertEqual(t.getState(_transport(500, b"x")).availability, Availability.API_ERROR)
		self.assertEqual(t.getState(_transport(401, b"nope")).availability, Availability.API_ERROR)
		self.assertEqual(t.getState(_transport(200, b"not json")).availability, Availability.API_ERROR)
		self.assertEqual(t.getState(_transport(200, b"[]")).availability, Availability.API_ERROR)

	def test_missing_pipe(self):
		def missing(path: str) -> tuple[int, bytes]:
			raise t.PipeNotFoundError(2, "missing")

		self.assertEqual(
			t.getState(missing, isInstalled=lambda: False).availability, Availability.NOT_INSTALLED,
		)
		self.assertEqual(t.getState(missing, isInstalled=lambda: True).availability, Availability.NOT_RUNNING)

	def test_timeout_and_os_errors(self):
		def slow(path: str) -> tuple[int, bytes]:
			raise TimeoutError

		self.assertEqual(t.getState(slow).availability, Availability.API_ERROR)

	def test_key_expired(self):
		data = _status()
		data["Self"]["KeyExpiry"] = "2020-01-01T00:00:00Z"
		state = t.parseStatus(200, json.dumps(data).encode(), now=datetime(2026, 12, 7, tzinfo=UTC))
		self.assertTrue(state.isKeyExpired)
		data["Self"]["KeyExpiry"] = "0001-01-01T00:00:00Z"
		self.assertFalse(t.parseStatus(200, json.dumps(data).encode()).isKeyExpired)
		data["Self"]["Expired"] = True
		self.assertTrue(t.parseStatus(200, json.dumps(data).encode()).isKeyExpired)

	def test_peers(self):
		state = t.getState(_transport(200, json.dumps(_status()).encode()))
		self.assertEqual(state.selfNode.stableID, "nSelf")
		peers = {p.stableID: p for p in state.peers}
		mum = peers["nMum"]
		self.assertTrue(mum.isWindows)
		self.assertEqual(mum.owner, "Mum")
		self.assertEqual(mum.dnsName, "mum-laptop.tail1.ts.net")
		self.assertEqual(mum.primaryAddress, "100.64.0.2")
		srv = peers["nSrv"]
		self.assertTrue(srv.isTagged)
		self.assertEqual(srv.owner, "server")
		self.assertFalse(srv.isOnline)
		self.assertTrue(peers["nShared"].isShared)
		self.assertEqual(peers["nShared"].owner, "")

	def test_people(self):
		status = _status()
		status["User"]["3"] = {"LoginName": "tagged-devices", "DisplayName": "Tagged Devices"}
		status["User"]["4"] = {"LoginName": "Dad@example.com"}
		state = t.getState(_transport(200, json.dumps(status).encode()))
		self.assertEqual(state.people, ("Dad@example.com", "me@example.com", "mum@example.com", "tag:server"))
		self.assertEqual(t.TailscaleState(Availability.NOT_RUNNING).people, ())

	def test_self_login(self):
		state = t.getState(_transport(200, json.dumps(_status()).encode()))
		self.assertEqual(state.selfLogin, "me@example.com")
		status = _status()
		status["Self"]["Tags"] = ["tag:kiosk"]
		self.assertEqual(t.getState(_transport(200, json.dumps(status).encode())).selfLogin, "")
		self.assertEqual(t.TailscaleState(Availability.NOT_RUNNING).selfLogin, "")

	def test_tolerates_missing_fields(self):
		body = json.dumps({"BackendState": "Running", "Peer": {"k": {}}}).encode()
		state = t.getState(_transport(200, body))
		self.assertEqual(state.availability, Availability.RUNNING)
		self.assertIsNone(state.selfNode)
		self.assertEqual(len(state.peers), 1)
		self.assertIsNone(state.peers[0].primaryAddress)


class TestWhois(unittest.TestCase):
	def _whois(self, **node: Any) -> dict[str, Any]:
		n: dict[str, Any] = {
			"ID": 7,
			"StableID": "nMum",
			"Name": "mum-laptop.tail1.ts.net.",
			"Addresses": ["100.64.0.2/32", "fd7a::2/128"],
			"Hostinfo": {"Hostname": "mum-laptop", "OS": "windows"},
		}
		n.update(node)
		return {
			"Node": n,
			"UserProfile": {"LoginName": "mum@example.com", "DisplayName": "Mum"},
			"CapMap": {"ruiandrebatista.com/cap/nvda-remote": [{"confirm": False}]},
		}

	def test_parse(self):
		paths: list[str] = []

		def transport(path: str) -> tuple[int, bytes]:
			paths.append(path)
			return 200, json.dumps(self._whois()).encode()

		w = t.whois("100.64.0.2", 6838, transport)
		self.assertIsNotNone(w)
		assert w is not None
		self.assertEqual(paths, ["/localapi/v0/whois?addr=100.64.0.2%3A6838"])
		self.assertEqual(w.node.stableID, "nMum")
		self.assertEqual(w.node.addresses, ("100.64.0.2", "fd7a::2"))
		self.assertEqual(w.node.displayName, "mum-laptop")
		self.assertEqual(w.callerName, "Mum")
		self.assertIn("ruiandrebatista.com/cap/nvda-remote", w.capMap)

	def test_ipv6_brackets(self):
		paths: list[str] = []

		def transport(path: str) -> tuple[int, bytes]:
			paths.append(path)
			return 404, b"no match"

		self.assertIsNone(t.whois("fd7a::2", 0, transport))
		self.assertEqual(paths, ["/localapi/v0/whois?addr=%5Bfd7a%3A%3A2%5D%3A0"])

	def test_tagged_node_has_no_user(self):
		data = self._whois(Tags=["tag:kiosk"])
		w = t.parseWhois(200, json.dumps(data).encode())
		assert w is not None
		self.assertEqual(w.userDisplayName, "")
		self.assertEqual(w.callerName, "kiosk")

	def test_errors(self):
		self.assertIsNone(t.parseWhois(404, b""))
		self.assertIsNone(t.parseWhois(200, b"{}"))
		self.assertIsNone(t.parseWhois(200, b"garbage"))

		def broken(path: str) -> tuple[int, bytes]:
			raise OSError("boom")

		self.assertIsNone(t.whois("100.64.0.2", 0, broken))


if __name__ == "__main__":
	unittest.main()
