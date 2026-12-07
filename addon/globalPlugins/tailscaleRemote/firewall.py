# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownLambdaType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false
# wx, comtypes and parts of NVDA have no type information; strict "unknown type" checks are
# disabled only in the modules that talk to them. NVDA-free modules stay fully strict.

"""Detect Windows Firewall rules that would silently block the gatekeeper.

Listening only on the Tailscale address triggers no firewall prompt, because Tailscale's
``Tailscale-In`` rule allows it. However, an inbound *Block* rule for nvda.exe (created when a standard user dismisses
the prompt NVDA's own "host" mode can raise) overrides that allow rule.

Rules are read through the ``HNetCfg.FwPolicy2`` COM API, which works without administrator
rights and, unlike ``netsh`` output, does not depend on the Windows display language.
This module only reads rules; it never changes the firewall.
"""

from __future__ import annotations

import os
import sys
from typing import Any

NET_FW_RULE_DIR_IN = 1
NET_FW_ACTION_BLOCK = 0
RPC_E_CHANGED_MODE = -2147417850
"""COM is already initialised on the thread with a different concurrency model."""


def _normalise(path: str) -> str:
	return os.path.normcase(os.path.normpath(os.path.expandvars(path)))


def hasInboundBlockRule(program: str | None = None) -> bool | None:
	"""Whether an enabled inbound Block rule applies to ``program`` (default: this process).

	Returns ``None`` if the rules could not be read. Must be called on a worker thread: COM is
	initialised for the call, as NVDA's own background threads do (``watchdog.py``).
	"""
	target = _normalise(program or sys.executable)
	try:
		import comtypes  # pyright: ignore[reportMissingImports]
	except ImportError:
		return None
	try:
		comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
		mustUninitialize = True
	except OSError as e:
		if e.winerror != RPC_E_CHANGED_MODE:
			return None
		# COM is already initialised on this thread, in another mode; use it as it is.
		mustUninitialize = False
	try:
		return _scanRules(target)
	except Exception:  # noqa: BLE001
		return None
	finally:
		# _scanRules has returned, so its COM objects are released before COM is uninitialised.
		if mustUninitialize:
			comtypes.CoUninitialize()


def _scanRules(target: str) -> bool:
	import comtypes.client  # pyright: ignore[reportMissingImports]

	policy: Any = comtypes.client.CreateObject("HNetCfg.FwPolicy2")
	for rule in policy.Rules:
		appName = rule.ApplicationName
		if not appName or _normalise(str(appName)) != target:
			continue
		if rule.Enabled and rule.Direction == NET_FW_RULE_DIR_IN and rule.Action == NET_FW_ACTION_BLOCK:
			return True
	return False
