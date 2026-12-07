# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import types
import unittest
from typing import Any

from tailscaleRemote.functionHooks import wrapFunction


def _module(calls: list[str]) -> Any:
	module = types.SimpleNamespace()

	def start(value: int = 1) -> int:
		calls.append("original")
		return value * 2

	def fail() -> None:
		calls.append("original")
		raise ValueError("boom")

	module.start = start
	module.fail = fail
	return module


class TestWrapFunction(unittest.TestCase):
	def setUp(self) -> None:
		self.calls: list[str] = []
		self.errors: list[BaseException] = []
		self.module = _module(self.calls)

	def _wrap(self, name: str, **kwargs: Any) -> Any:
		return wrapFunction(self.module, name, onError=self.errors.append, **kwargs)

	def test_order_and_result(self):
		self._wrap("start", before=lambda: self.calls.append("before"), after=lambda: self.calls.append("after"))
		self.assertEqual(self.module.start(5), 10)
		self.assertEqual(self.calls, ["before", "original", "after"])

	def test_after_skipped_when_original_raises(self):
		self._wrap("fail", after=lambda: self.calls.append("after"))
		with self.assertRaises(ValueError):
			self.module.fail()
		self.assertEqual(self.calls, ["original"])

	def test_callback_errors_never_stop_the_original(self):
		def broken() -> None:
			raise RuntimeError("callback")

		self._wrap("start", before=broken, after=broken)
		self.assertEqual(self.module.start(), 2)
		self.assertEqual(self.calls, ["original"])
		self.assertEqual(len(self.errors), 2)

	def test_undo_restores_the_original(self):
		original = self.module.start
		undo = self._wrap("start", before=lambda: self.calls.append("before"))
		undo()
		self.assertIs(self.module.start, original)
		undo()
		self.assertIs(self.module.start, original)

	def test_undo_under_another_wrapper_becomes_pass_through(self):
		undo = self._wrap("start", before=lambda: self.calls.append("ours"))
		ours = self.module.start

		def theirs(*args: Any, **kwargs: Any) -> Any:
			self.calls.append("theirs")
			return ours(*args, **kwargs)

		self.module.start = theirs
		undo()
		self.assertIs(self.module.start, theirs)
		self.assertEqual(self.module.start(3), 6)
		self.assertEqual(self.calls, ["theirs", "original"])

	def test_missing_function(self):
		with self.assertRaises(AttributeError):
			self._wrap("absent")


if __name__ == "__main__":
	unittest.main()
