# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import unittest

from tailscaleRemote.grants import CAPABILITY, ControllerGrant, controllerGrant, hasControllable


class TestControllerGrant(unittest.TestCase):
	def test_absent(self):
		self.assertIsNone(controllerGrant(None))
		self.assertIsNone(controllerGrant({}))
		self.assertIsNone(controllerGrant({"other.example/cap/x": [{}]}))

	def test_defaults(self):
		self.assertEqual(controllerGrant({CAPABILITY: [{}]}), ControllerGrant(shouldConfirm=True))
		self.assertEqual(controllerGrant({CAPABILITY: [None]}), ControllerGrant(shouldConfirm=True))

	def test_no_confirm(self):
		self.assertEqual(
			controllerGrant({CAPABILITY: [{"confirm": False}]}), ControllerGrant(shouldConfirm=False),
		)

	def test_merge_confirm_safest_wins(self):
		caps = {CAPABILITY: [{"confirm": False}, {"confirm": True}]}
		self.assertEqual(controllerGrant(caps), ControllerGrant(shouldConfirm=True))
		caps = {CAPABILITY: [{"confirm": False}, {"role": "controller", "confirm": False}]}
		self.assertEqual(controllerGrant(caps), ControllerGrant(shouldConfirm=False))

	def test_non_bool_confirm_is_safe(self):
		self.assertEqual(
			controllerGrant({CAPABILITY: [{"confirm": "no"}]}), ControllerGrant(shouldConfirm=True),
		)

	def test_unknown_role_ignored(self):
		self.assertIsNone(controllerGrant({CAPABILITY: [{"role": "admin", "confirm": False}]}))

	def test_controllable_only_is_not_controller(self):
		caps = {CAPABILITY: [{"role": "controllable"}]}
		self.assertIsNone(controllerGrant(caps))
		self.assertTrue(hasControllable(caps))

	def test_malformed_value_is_safe_default(self):
		self.assertEqual(controllerGrant({CAPABILITY: "yes"}), ControllerGrant(shouldConfirm=True))


class TestHasControllable(unittest.TestCase):
	def test_absent(self):
		self.assertFalse(hasControllable(None))
		self.assertFalse(hasControllable({CAPABILITY: [{}]}))

	def test_mixed(self):
		self.assertTrue(hasControllable({CAPABILITY: [{}, {"role": "controllable"}]}))


if __name__ == "__main__":
	unittest.main()
