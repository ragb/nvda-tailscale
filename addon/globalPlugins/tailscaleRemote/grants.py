# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Parsing of the NVDA Remote app capability from a Tailscale whois CapMap.

No NVDA imports.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

CAPABILITY = "ruiandrebatista.com/cap/nvda-remote"
"""Custom Tailscale app capability name used in tailnet policy grants."""

ROLE_CONTROLLER = "controller"
ROLE_CONTROLLABLE = "controllable"


@dataclass(frozen=True)
class ControllerGrant:
	"""The caller may control this computer."""

	shouldConfirm: bool
	"""Whether the controlled user must accept each session."""


def _values(capMap: Mapping[str, Any] | None) -> list[dict[str, Any]]:
	if not capMap:
		return []
	raw = capMap.get(CAPABILITY)
	if raw is None:
		return []
	if not isinstance(raw, list):
		# Present but malformed: treat as a single default value so the grant still applies,
		# but with the safe default (confirm).
		return [{}]
	values: list[dict[str, Any]] = []
	for item in raw:  # pyright: ignore[reportUnknownVariableType]
		if isinstance(item, dict):
			values.append(item)  # pyright: ignore[reportUnknownArgumentType]
		elif item is None:
			values.append({})
	return values


def _role(value: Mapping[str, Any]) -> str | None:
	role = value.get("role", ROLE_CONTROLLER)
	if role in (ROLE_CONTROLLER, ROLE_CONTROLLABLE):
		return role
	return None


def controllerGrant(capMap: Mapping[str, Any] | None) -> ControllerGrant | None:
	"""Merge all ``controller`` values; ``None`` if the caller may not control this computer.

	``shouldConfirm`` is ``False`` only if every controller value explicitly says ``false``.
	"""
	confirms: list[bool] = []
	for value in _values(capMap):
		if _role(value) != ROLE_CONTROLLER:
			continue
		shouldConfirm = value.get("confirm", True)
		confirms.append(shouldConfirm if isinstance(shouldConfirm, bool) else True)
	if not confirms:
		return None
	return ControllerGrant(shouldConfirm=any(confirms))


def hasControllable(capMap: Mapping[str, Any] | None) -> bool:
	"""Whether a reverse ``controllable`` value is present (used to list offline computers)."""
	return any(_role(v) == ROLE_CONTROLLABLE for v in _values(capMap))
