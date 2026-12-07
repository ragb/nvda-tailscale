# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Run callbacks around a module-level function, and undo it.

No NVDA imports. Used to follow NVDA starting and stopping things that have no extension point.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

Callback = Callable[[], None]


def wrapFunction(
	owner: Any,
	name: str,
	*,
	before: Callback | None = None,
	after: Callback | None = None,
	onError: Callable[[BaseException], None],
) -> Callable[[], None]:
	"""Replace ``owner.name`` with a wrapper that runs ``before`` and ``after`` around it.

	The original always runs and its result or exception is passed through. ``after`` runs only
	when the original returned normally. Exceptions from the callbacks are given to ``onError``
	and otherwise ignored.

	:raises AttributeError: ``owner`` has no callable ``name``.
	:return: A function that undoes the wrapping. If ``owner.name`` has been wrapped again
		since, the wrapper is left in place but no longer runs the callbacks.
	"""
	original = getattr(owner, name)
	if not callable(original):
		raise AttributeError(f"{name} is not callable")
	isActive = True

	def runCallback(callback: Callback | None) -> None:
		if callback is None or not isActive:
			return
		try:
			callback()
		except Exception as e:  # noqa: BLE001 - a callback must never break the wrapped function
			onError(e)

	@functools.wraps(original)
	def wrapper(*args: Any, **kwargs: Any) -> Any:
		runCallback(before)
		result = original(*args, **kwargs)
		runCallback(after)
		return result

	setattr(owner, name, wrapper)

	def undo() -> None:
		nonlocal isActive
		isActive = False
		if getattr(owner, name, None) is wrapper:
			setattr(owner, name, original)

	return undo
