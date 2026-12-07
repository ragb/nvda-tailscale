# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""The NVDA Remote Access internals the add-on relies on, checked against NVDA's real code."""

import inspect
import unittest

import _remoteClient
import config
import wx
from _remoteClient import client, menu

from tailscaleRemote import nvdaRemoteBridge


class TestSelfCheck(unittest.TestCase):
	def test_internals_match(self):
		self.assertIsNone(nvdaRemoteBridge.selfCheck())


class TestRemoteMenu(unittest.TestCase):
	def test_remote_menu_is_a_wx_menu_held_by_the_client(self):
		self.assertTrue(issubclass(menu.RemoteMenu, wx.Menu))
		self.assertIn("self.menu", inspect.getsource(client.RemoteClient.__init__))
		self.assertIn("self.menu.terminate()", inspect.getsource(client.RemoteClient.terminate))

	def test_no_menu_while_remote_access_is_off(self):
		self.assertFalse(_remoteClient.remoteRunning())
		self.assertIsNone(nvdaRemoteBridge.remoteMenu())


class TestWatchRemoteAccess(unittest.TestCase):
	def setUp(self) -> None:
		# Off, so initialize() returns without creating a client (that needs NVDA's GUI).
		config.conf["remote"]["enabled"] = False
		self.originals = (_remoteClient.initialize, _remoteClient.terminate)
		self.addCleanup(nvdaRemoteBridge.unwatchRemoteAccess)
		self.calls: list[str] = []

	def test_callbacks_run_around_nvda_and_are_undone(self):
		isWatching = nvdaRemoteBridge.watchRemoteAccess(
			onStarted=lambda: self.calls.append("started"),
			onStopping=lambda: self.calls.append("stopping"),
			onStopped=lambda: self.calls.append("stopped"),
		)
		self.assertTrue(isWatching)
		_remoteClient.initialize()
		_remoteClient.terminate()
		self.assertEqual(self.calls, ["started", "stopping", "stopped"])
		nvdaRemoteBridge.unwatchRemoteAccess()
		self.assertIs(_remoteClient.initialize, self.originals[0])
		self.assertIs(_remoteClient.terminate, self.originals[1])


class TestLoopbackServer(unittest.TestCase):
	def test_binds_to_loopback_only(self):
		server = nvdaRemoteBridge.LoopbackServer("test-key")
		self.addCleanup(server.close)
		relay = server._server  # pyright: ignore[reportPrivateUsage]
		self.assertEqual(relay.serverSocket.getsockname()[0], "127.0.0.1")
		self.assertEqual(relay.serverSocket6.getsockname()[0], "::1")


if __name__ == "__main__":
	unittest.main()
