# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import unittest

from tailscaleRemote.gatekeeper import GATEKEEPER_PORT
from tailscaleRemote.grants import CAPABILITY, controllerGrant, hasControllable
from tailscaleRemote.hujson import toJSON
from tailscaleRemote.policyRules import (
	AccessPlan,
	PlanField,
	Scope,
	generate,
	isEquivalent,
	isValidEntry,
	mayStillAsk,
	missingRules,
	skipsAsking,
)

HELPERS = AccessPlan(Scope.HELPERS, True, ("dad@example.com", "Me@Example.com"), ("mum@example.com",))


class TestAccessPlan(unittest.TestCase):
	def test_default_confirm(self):
		self.assertFalse(AccessPlan.defaultConfirm(Scope.SELF))
		self.assertTrue(AccessPlan.defaultConfirm(Scope.HELPERS))

	def test_self_is_always_valid(self):
		self.assertIsNone(AccessPlan(Scope.SELF, False, ("junk",)).validate())

	def test_helpers_required(self):
		self.assertEqual(AccessPlan(Scope.HELPERS, True, (), ("a@b.c",)).validate(), (PlanField.HELPERS, ""))
		self.assertEqual(AccessPlan(Scope.HELPERS, True, ("a@b.c",), ()).validate(), (PlanField.HELPED, ""))

	def test_invalid_entry(self):
		plan = AccessPlan(Scope.HELPERS, True, ("a@b.c", "nobody"), ("x@y.z",))
		self.assertEqual(plan.validate(), (PlanField.HELPERS, "nobody"))

	def test_overlap(self):
		plan = AccessPlan(Scope.HELPERS, True, ("A@b.c",), ("a@B.c",))
		self.assertEqual(plan.validate(), (PlanField.OVERLAP, "a@B.c"))

	def test_entries(self):
		self.assertTrue(isValidEntry("a@b.c"))
		self.assertTrue(isValidEntry("tag:nvda-pc"))
		self.assertFalse(isValidEntry("tag:Bad_Tag"))
		self.assertFalse(isValidEntry("autogroup:member"))
		self.assertFalse(isValidEntry("a@b@c"))
		self.assertFalse(isValidEntry("@b.c"))
		self.assertFalse(isValidEntry("a b@c.d"))

	def test_normalized_dedupes(self):
		plan = AccessPlan(Scope.HELPERS, True, (" a@b.c ", "A@B.C", "TAG:X", ""), ("m@n.o",)).normalized()
		self.assertEqual(plan.helpers, ("a@b.c", "tag:x"))


class TestGenerate(unittest.TestCase):
	def test_self(self):
		rules = generate(AccessPlan(Scope.SELF, False))
		self.assertEqual(
			rules.grants,
			[
				{
					"src": ["autogroup:member"],
					"dst": ["autogroup:self"],
					"ip": [f"tcp:{GATEKEEPER_PORT}"],
					"app": {CAPABILITY: [{"confirm": False}]},
				},
			],
		)

	def test_helpers_with_reverse(self):
		plan = AccessPlan(Scope.HELPERS, True, HELPERS.helpers, HELPERS.helped, shouldListOffline=True)
		rules = generate(plan)
		self.assertEqual(len(rules), 2)
		controller, reverse = rules.grants
		self.assertEqual(controller["src"], ["dad@example.com", "Me@Example.com"])
		self.assertEqual(controller["dst"], ["mum@example.com"])
		self.assertEqual(controller["app"], {CAPABILITY: [{"confirm": True}]})
		self.assertEqual(reverse["src"], ["mum@example.com"])
		self.assertEqual(reverse["dst"], ["dad@example.com", "Me@Example.com"])
		self.assertEqual(reverse["ip"], ["icmp"])
		self.assertEqual(reverse["app"], {CAPABILITY: [{"role": "controllable"}]})

	def test_feature_001_reads_generated_values(self):
		controller, reverse = generate(
			AccessPlan(Scope.HELPERS, False, ("a@b.c",), ("d@e.f",), shouldListOffline=True),
		).grants
		self.assertEqual(controllerGrant(controller["app"]).shouldConfirm, False)  # type: ignore[union-attr]
		self.assertTrue(hasControllable(reverse["app"]))
		self.assertIsNone(controllerGrant(reverse["app"]))

	def test_invalid_plan_rejected(self):
		with self.assertRaises(ValueError):
			generate(AccessPlan(Scope.HELPERS, True))

	def test_text_format(self):
		text = generate(AccessPlan(Scope.SELF, False)).text
		self.assertTrue(
			text.startswith(
				"// Added by Remote over Tailscale (NVDA add-on): control your own computers\n{\n\t",
			),
		)
		self.assertIn('\t"ip":  ["tcp:6838"],\n', text)
		self.assertTrue(text.endswith("},\n"))
		self.assertNotIn("    ", text)

	def test_text_parses_inside_grants(self):
		rules = generate(AccessPlan(Scope.HELPERS, True, ("a@b.c",), ("tag:pc",), shouldListOffline=True))
		policy = toJSON('{"grants": [\n' + rules.text + "]}")
		self.assertEqual(policy["grants"], rules.grants)


class TestEquivalence(unittest.TestCase):
	def setUp(self):
		self.rules = generate(
			AccessPlan(Scope.HELPERS, True, ("a@b.c", "d@e.f"), ("m@n.o",), shouldListOffline=True),
		)
		self.controller, self.reverse = self.rules.grants

	def test_identical(self):
		self.assertTrue(isEquivalent(self.controller, self.controller))
		self.assertTrue(isEquivalent(self.reverse, self.reverse))

	def test_order_and_case_ignored(self):
		existing = dict(self.controller, src=["D@E.F", "a@b.c"])
		self.assertTrue(isEquivalent(existing, self.controller))

	def test_different_people(self):
		self.assertFalse(isEquivalent(dict(self.controller, src=["a@b.c"]), self.controller))
		self.assertFalse(isEquivalent(dict(self.controller, dst=["x@y.z"]), self.controller))

	def test_broader_ip(self):
		for ip in (["tcp:*"], ["*"], ["6838"], ["tcp:22", "tcp:6838"]):
			with self.subTest(ip=ip):
				self.assertTrue(isEquivalent(dict(self.controller, ip=ip), self.controller))
		self.assertFalse(isEquivalent(dict(self.controller, ip=["tcp:22"]), self.controller))
		self.assertFalse(
			isEquivalent({k: v for k, v in self.controller.items() if k != "ip"}, self.controller),
		)

	def test_confirm_must_match(self):
		existing = dict(self.controller, app={CAPABILITY: [{"confirm": False}]})
		self.assertFalse(isEquivalent(existing, self.controller))
		existing = dict(self.controller, app={CAPABILITY: [{}]})  # absent confirm means True
		self.assertTrue(isEquivalent(existing, self.controller))

	def test_role_must_match(self):
		self.assertFalse(
			isEquivalent(
				dict(self.reverse, src=self.controller["src"], dst=self.controller["dst"]), self.controller,
			),
		)
		self.assertFalse(isEquivalent(dict(self.reverse, app={CAPABILITY: [{}]}), self.reverse))

	def test_other_capability(self):
		existing = dict(self.controller, app={"example.com/cap/other": [{}]})
		self.assertFalse(isEquivalent(existing, self.controller))

	def test_missing_rules(self):
		policy = {"grants": [{"src": ["*"], "dst": ["*"], "ip": ["*"]}, self.controller]}
		missing = missingRules(policy, self.rules)
		self.assertEqual(missing.grants, [self.reverse])
		self.assertEqual(len(missingRules({"grants": self.rules.grants}, self.rules)), 0)
		self.assertEqual(len(missingRules({}, self.rules)), 2)
		self.assertEqual(len(missingRules({"grants": "junk"}, self.rules)), 2)


class TestStillAsks(unittest.TestCase):
	def _policy(self, *rules: AccessPlan) -> object:
		return toJSON('{"grants": [\n' + "".join(generate(r).text for r in rules) + "]}")

	def test_rule_that_asks_wins(self):
		noAsk = generate(AccessPlan(Scope.SELF, False))
		self.assertTrue(skipsAsking(noAsk))
		self.assertTrue(mayStillAsk(self._policy(AccessPlan(Scope.SELF, True)), noAsk))
		self.assertTrue(mayStillAsk(self._policy(HELPERS), noAsk))
		self.assertFalse(mayStillAsk(self._policy(AccessPlan(Scope.SELF, False)), noAsk))
		self.assertFalse(mayStillAsk({}, noAsk))

	def test_asking_rules_need_no_warning(self):
		asks = generate(HELPERS)
		self.assertFalse(skipsAsking(asks))
		self.assertFalse(mayStillAsk(self._policy(HELPERS), asks))


if __name__ == "__main__":
	unittest.main()
