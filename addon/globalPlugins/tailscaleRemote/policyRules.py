# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Generate NVDA Remote grants for the tailnet policy, and detect existing equivalent grants.

No NVDA imports. Turns the user's answers into tailnet policy grants, using the same
capability and roles that :mod:`grants` reads.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .gatekeeper import GATEKEEPER_PORT
from .grants import CAPABILITY, ROLE_CONTROLLABLE, ROLE_CONTROLLER

COMMENT_PREFIX = "// Added by Remote over Tailscale (NVDA add-on): "
AUTOGROUP_MEMBER = "autogroup:member"
AUTOGROUP_SELF = "autogroup:self"
CONTROLLER_IP = f"tcp:{GATEKEEPER_PORT}"
REVERSE_IP = "icmp"

_TAG_RE = re.compile(r"^tag:[a-z0-9-]+$")


class Scope(StrEnum):
	"""Whose computers the rules are for."""

	SELF = "self"
	HELPERS = "helpers"


class PlanField(StrEnum):
	"""The AccessPlan field a validation problem refers to."""

	HELPERS = "helpers"
	HELPED = "helped"
	OVERLAP = "overlap"


def normalizeEntry(entry: str) -> str:
	"""Trim an email or tag; tags are lower-cased, emails keep their case."""
	entry = entry.strip()
	if entry.lower().startswith("tag:"):
		return entry.lower()
	return entry


def isValidEntry(entry: str) -> bool:
	"""``tag:<lowercase letters, digits, ->`` or an address with exactly one ``@`` and both parts."""
	if entry.lower().startswith("autogroup:"):
		return False
	if entry.startswith("tag:"):
		return bool(_TAG_RE.match(entry))
	local, at, domain = entry.partition("@")
	return bool(at and local and domain and "@" not in domain and not any(c.isspace() for c in entry))


def normalizeEntries(entries: Iterable[str]) -> tuple[str, ...]:
	"""Normalize, drop empty entries and remove duplicates (case-insensitive), keeping order."""
	seen: set[str] = set()
	result: list[str] = []
	for raw in entries:
		entry = normalizeEntry(raw)
		if entry and entry.lower() not in seen:
			seen.add(entry.lower())
			result.append(entry)
	return tuple(result)


@dataclass(frozen=True)
class AccessPlan:
	"""The user's answers."""

	scope: Scope
	shouldConfirm: bool
	helpers: tuple[str, ...] = ()
	helped: tuple[str, ...] = ()
	shouldListOffline: bool = False

	@staticmethod
	def defaultConfirm(scope: Scope) -> bool:
		"""Default for ``shouldConfirm``: ask for helpers, not for the user's own computers."""
		return scope is Scope.HELPERS

	def normalized(self) -> AccessPlan:
		"""A copy with the fields that do not apply to the scope cleared, and entries normalised."""
		if self.scope is Scope.SELF:
			return AccessPlan(Scope.SELF, self.shouldConfirm, (), (), self.shouldListOffline)
		return AccessPlan(
			self.scope,
			self.shouldConfirm,
			normalizeEntries(self.helpers),
			normalizeEntries(self.helped),
			self.shouldListOffline,
		)

	def validate(self) -> tuple[PlanField, str] | None:
		"""The first problem as ``(field, offending entry or "")``; ``None`` if the plan is valid."""
		plan = self.normalized()
		if plan.scope is Scope.SELF:
			return None
		for fieldName, entries in ((PlanField.HELPERS, plan.helpers), (PlanField.HELPED, plan.helped)):
			if not entries:
				return (fieldName, "")
			for entry in entries:
				if not isValidEntry(entry):
					return (fieldName, entry)
		helpers = {e.lower() for e in plan.helpers}
		for entry in plan.helped:
			if entry.lower() in helpers:
				return (PlanField.OVERLAP, entry)
		return None


@dataclass(frozen=True)
class Rule:
	"""One grant with the comment placed above it."""

	comment: str
	grant: Mapping[str, Any]


@dataclass(frozen=True)
class GeneratedRuleSet:
	"""The grants and their HuJSON snippet."""

	rules: tuple[Rule, ...] = field(default_factory=tuple[Rule, ...])

	@property
	def grants(self) -> list[Mapping[str, Any]]:
		"""The grants to add, in order."""
		return [r.grant for r in self.rules]

	@property
	def text(self) -> str:
		"""The HuJSON text of all rules, ready to paste into the policy file."""
		return "".join(formatRule(r) for r in self.rules)

	def __len__(self) -> int:
		return len(self.rules)


def _grant(src: Sequence[str], dst: Sequence[str], ip: str, value: Mapping[str, Any]) -> dict[str, Any]:
	return {"src": list(src), "dst": list(dst), "ip": [ip], "app": {CAPABILITY: [dict(value)]}}


def generate(plan: AccessPlan) -> GeneratedRuleSet:
	"""Build the grants for a valid plan."""
	plan = plan.normalized()
	if plan.validate() is not None:
		raise ValueError("invalid access plan")
	if plan.scope is Scope.SELF:
		src: Sequence[str] = (AUTOGROUP_MEMBER,)
		dst: Sequence[str] = (AUTOGROUP_SELF,)
		comment = COMMENT_PREFIX + "control your own computers"
	else:
		src = plan.helpers
		dst = plan.helped
		comment = COMMENT_PREFIX + "helpers may control these people's computers"
	rules = [Rule(comment, _grant(src, dst, CONTROLLER_IP, {"confirm": plan.shouldConfirm}))]
	if plan.shouldListOffline:
		rules.append(
			Rule(
				COMMENT_PREFIX + "list these computers while they are offline",
				_grant(dst, src, REVERSE_IP, {"role": ROLE_CONTROLLABLE}),
			),
		)
	return GeneratedRuleSet(tuple(rules))


def _dumps(value: Any) -> str:
	return json.dumps(value, ensure_ascii=False)


def formatRule(rule: Rule) -> str:
	"""HuJSON text of one rule: comment, tab-indented object, trailing comma, newline."""
	g = rule.grant
	lines = [
		rule.comment,
		"{",
		f'\t"src": {_dumps(g["src"])},',
		f'\t"dst": {_dumps(g["dst"])},',
		f'\t"ip":  {_dumps(g["ip"])},',
		f'\t"app": {_dumps(g["app"])},',
		"},",
	]
	return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------- equivalence


def _strSet(value: object) -> frozenset[str] | None:
	if not isinstance(value, list):
		return None
	items: list[str] = []
	for item in value:  # pyright: ignore[reportUnknownVariableType]
		if not isinstance(item, str):
			return None
		items.append(item.lower())
	return frozenset(items)


def _capValues(grant: Mapping[str, Any]) -> list[Mapping[str, Any]]:
	app = grant.get("app")
	if not isinstance(app, dict):
		return []
	raw = app.get(CAPABILITY)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
	if not isinstance(raw, list):
		return []
	values: list[Mapping[str, Any]] = []
	for item in raw:  # pyright: ignore[reportUnknownVariableType]
		if isinstance(item, dict):
			values.append(item)  # pyright: ignore[reportUnknownArgumentType]
		elif item is None:
			values.append({})
	return values


def _role(value: Mapping[str, Any]) -> str:
	role = value.get("role", ROLE_CONTROLLER)
	return role if isinstance(role, str) else ""


def _confirm(value: Mapping[str, Any]) -> bool:
	shouldConfirm = value.get("confirm", True)
	return shouldConfirm if isinstance(shouldConfirm, bool) else True


def _ipAllowsGatekeeper(ip: object) -> bool:
	if not isinstance(ip, list):
		return False
	accepted = {CONTROLLER_IP, "tcp:*", "*", str(GATEKEEPER_PORT)}
	return any(isinstance(p, str) and p.strip().lower() in accepted for p in ip)  # pyright: ignore[reportUnknownVariableType]


def isEquivalent(existing: Mapping[str, Any], generated: Mapping[str, Any]) -> bool:
	"""Whether an existing grant gives the same access as a generated one."""
	if _strSet(existing.get("src")) != _strSet(generated["src"]):
		return False
	if _strSet(existing.get("dst")) != _strSet(generated["dst"]):
		return False
	wanted = _capValues(generated)[0]
	role = _role(wanted)
	if role == ROLE_CONTROLLER:
		if not _ipAllowsGatekeeper(existing.get("ip")):
			return False
	elif "ip" not in existing:
		return False
	for value in _capValues(existing):
		if _role(value) != role:
			continue
		if role != ROLE_CONTROLLER or _confirm(value) == _confirm(wanted):
			return True
	return False


def _grants(policy: Any) -> list[Mapping[str, Any]]:
	if not isinstance(policy, dict):
		return []
	grants = policy.get("grants")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
	if not isinstance(grants, list):
		return []
	return [g for g in grants if isinstance(g, dict)]  # pyright: ignore[reportUnknownVariableType]


def missingRules(policy: Any, ruleSet: GeneratedRuleSet) -> GeneratedRuleSet:
	"""The rules of ``ruleSet`` that have no equivalent grant in the parsed ``policy``."""
	existing = _grants(policy)
	return GeneratedRuleSet(
		tuple(r for r in ruleSet.rules if not any(isEquivalent(e, r.grant) for e in existing)),
	)


def skipsAsking(ruleSet: GeneratedRuleSet) -> bool:
	"""Whether ``ruleSet`` lets people control without being asked to accept."""
	return any(
		_role(value) == ROLE_CONTROLLER and not _confirm(value)
		for rule in ruleSet.rules
		for value in _capValues(rule.grant)
	)


def mayStillAsk(policy: Any, ruleSet: GeneratedRuleSet) -> bool:
	"""Whether people may still be asked to accept although ``ruleSet`` says not to.

	When several grants apply to the same people, the controlled computer asks if any of them
	says to ask, so a rule without asking cannot override one that asks. Group and tag
	membership is not resolved here, so any NVDA Remote grant that asks counts.
	"""
	if not skipsAsking(ruleSet):
		return False
	return any(
		_role(value) == ROLE_CONTROLLER and _confirm(value)
		for grant in _grants(policy)
		for value in _capValues(grant)
	)
