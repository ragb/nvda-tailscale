# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import json
import unittest
from collections.abc import Mapping

from tailscaleRemote.adminApi import (
	API_BASE,
	ApplyOutcome,
	ApplyResult,
	apply,
	looksLikeToken,
	validationProblem,
)
from tailscaleRemote.hujson import toJSON
from tailscaleRemote.policyRules import AccessPlan, GeneratedRuleSet, Scope, generate

TOKEN = "tskey-api-kFAKE0CNTRL-0123456789abcdef"
POLICY = '// my policy\n{\n\t"grants": [\n\t\t// everyone\n\t\t{"src": ["*"], "dst": ["*"], "ip": ["*"]},\n\t],\n}\n'
RULES = generate(AccessPlan(Scope.SELF, False))

Response = tuple[int, Mapping[str, str], bytes]


def _json(status: int, data: object, headers: Mapping[str, str] | None = None) -> Response:
	return status, dict(headers or {}), json.dumps(data).encode()


class FakeTailscale:
	"""Scripted responses per ``(method, path)``; records every request."""

	def __init__(self) -> None:
		self.requests: list[tuple[str, str, dict[str, str], bytes | None]] = []
		self.saved: str | None = None
		self.responses: dict[str, Response | Exception] = {
			"GET /tailnet/-/settings": _json(200, {"aclsExternallyManagedOn": False}),
			"GET /tailnet/-/acl": (200, {"etag": '"etag-1"'}, POLICY.encode()),
			"POST /tailnet/-/acl/validate": _json(200, {}),
			"POST /tailnet/-/acl": "echo",  # type: ignore[dict-item]
		}

	def set(self, key: str, value: Response | Exception) -> None:
		self.responses[key] = value

	def __call__(self, method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Response:
		self.requests.append((method, url, dict(headers), body))
		response = self.responses[f"{method} {url.removeprefix(API_BASE)}"]
		if isinstance(response, Exception):
			raise response
		if response == "echo":
			self.saved = (body or b"").decode()
			return 200, {}, body or b""
		return response


def _run(fake: FakeTailscale, answer: bool = True, rules: GeneratedRuleSet = RULES) -> ApplyResult:
	return apply(TOKEN, rules, lambda missing: answer, transport=fake)


class TestApply(unittest.TestCase):
	def test_applied(self):
		fake = FakeTailscale()
		result = _run(fake)
		self.assertEqual(result.outcome, ApplyOutcome.APPLIED)
		self.assertFalse(result.wasReformatted)
		assert fake.saved is not None
		self.assertTrue(fake.saved.startswith(POLICY[: POLICY.index("\t],")]))
		self.assertEqual(toJSON(fake.saved)["grants"][1], RULES.grants[0])
		methods = [(m, u.removeprefix(API_BASE)) for m, u, _h, _b in fake.requests]
		self.assertEqual(
			methods,
			[
				("GET", "/tailnet/-/settings"),
				("GET", "/tailnet/-/acl"),
				("POST", "/tailnet/-/acl/validate"),
				("POST", "/tailnet/-/acl"),
			],
		)

	def test_headers(self):
		fake = FakeTailscale()
		_run(fake)
		for _m, _u, headers, _b in fake.requests:
			self.assertEqual(headers["Authorization"], f"Bearer {TOKEN}")
			self.assertNotIn("example", headers["User-Agent"])
		readHeaders = fake.requests[1][2]
		self.assertEqual(readHeaders["Accept"], "application/hujson")
		saveHeaders = fake.requests[3][2]
		self.assertEqual(saveHeaders["If-Match"], '"etag-1"')
		self.assertEqual(saveHeaders["Content-Type"], "application/hujson")

	def test_already_present(self):
		fake = FakeTailscale()
		fake.set("GET /tailnet/-/acl", (200, {"etag": "e"}, ('{"grants": [\n' + RULES.text + "]}").encode()))
		self.assertEqual(_run(fake).outcome, ApplyOutcome.ALREADY_PRESENT)
		self.assertEqual(len(fake.requests), 2)

	def test_existing_rule_that_asks_is_reported(self):
		asking = generate(AccessPlan(Scope.SELF, True))
		fake = FakeTailscale()
		fake.set("GET /tailnet/-/acl", (200, {"etag": "e"}, ('{"grants": [\n' + asking.text + "]}").encode()))
		result = _run(fake)
		self.assertEqual(result.outcome, ApplyOutcome.APPLIED)
		self.assertTrue(result.mayStillAsk)
		self.assertFalse(_run(FakeTailscale()).mayStillAsk)

	def test_only_missing_rules_added(self):
		rules = generate(AccessPlan(Scope.SELF, False, shouldListOffline=True))
		first = GeneratedRuleSet(rules.rules[:1])
		fake = FakeTailscale()
		fake.set("GET /tailnet/-/acl", (200, {"etag": "e"}, ('{"grants": [\n' + first.text + "]}").encode()))
		result = _run(fake, rules=rules)
		self.assertEqual(result.outcome, ApplyOutcome.APPLIED)
		assert result.added is not None
		self.assertEqual(result.added.grants, rules.grants[1:])

	def test_cancelled(self):
		fake = FakeTailscale()
		self.assertEqual(_run(fake, answer=False).outcome, ApplyOutcome.CANCELLED)
		self.assertIsNone(fake.saved)

	def test_externally_managed(self):
		fake = FakeTailscale()
		fake.set(
			"GET /tailnet/-/settings",
			_json(200, {"aclsExternallyManagedOn": True, "aclsExternalLink": "https://git.example/p"}),
		)
		result = _run(fake)
		self.assertEqual(result, ApplyResult(ApplyOutcome.EXTERNALLY_MANAGED, "https://git.example/p"))
		self.assertEqual(len(fake.requests), 1)

	def test_missing_etag(self):
		fake = FakeTailscale()
		fake.set("GET /tailnet/-/acl", (200, {}, POLICY.encode()))
		self.assertEqual(_run(fake).outcome, ApplyOutcome.SERVER_ERROR)
		self.assertIsNone(fake.saved)

	def test_validation(self):
		self.assertIsNone(validationProblem(b"{}"))
		self.assertIsNone(validationProblem(b""))
		self.assertIsNone(validationProblem(b'{"message": "warning(s) found", "data": []}'))
		problem = validationProblem(b'{"message": "test(s) failed", "data": [{"errors": ["line 3: bad"]}]}')
		self.assertEqual(problem, "test(s) failed: line 3: bad")
		fake = FakeTailscale()
		fake.set("POST /tailnet/-/acl/validate", _json(200, {"message": "bad grant"}))
		result = _run(fake)
		self.assertEqual(result, ApplyResult(ApplyOutcome.VALIDATION_FAILED, "bad grant"))
		self.assertIsNone(fake.saved)

	def test_status_mapping(self):
		cases = {
			400: ApplyOutcome.VALIDATION_FAILED,
			401: ApplyOutcome.INVALID_TOKEN,
			403: ApplyOutcome.FORBIDDEN,
			404: ApplyOutcome.TAILNET_NOT_FOUND,
			429: ApplyOutcome.RATE_LIMITED,
			500: ApplyOutcome.SERVER_ERROR,
			502: ApplyOutcome.SERVER_ERROR,
		}
		for status, outcome in cases.items():
			with self.subTest(status=status):
				fake = FakeTailscale()
				fake.set("GET /tailnet/-/settings", _json(status, {"message": "nope"}))
				self.assertEqual(_run(fake), ApplyResult(outcome, "nope"))

	def test_conflict(self):
		fake = FakeTailscale()
		fake.set("POST /tailnet/-/acl", _json(412, {"message": "precondition failed, invalid old hash"}))
		self.assertEqual(_run(fake).outcome, ApplyOutcome.CONFLICT)

	def test_network_errors(self):
		fake = FakeTailscale()
		fake.set("GET /tailnet/-/acl", OSError("unreachable"))
		self.assertEqual(_run(fake).outcome, ApplyOutcome.NETWORK_ERROR)
		fake = FakeTailscale()
		fake.set("POST /tailnet/-/acl", TimeoutError("timed out"))
		self.assertEqual(_run(fake).outcome, ApplyOutcome.UNKNOWN_RESULT)

	def test_format_changed(self):
		fake = FakeTailscale()
		fake.set("POST /tailnet/-/acl", (200, {}, b'{"grants": []}'))
		result = _run(fake)
		self.assertEqual(result.outcome, ApplyOutcome.APPLIED)
		self.assertTrue(result.wasReformatted)

	def test_crlf_is_not_a_format_change(self):
		fake = FakeTailscale()
		saved: list[bytes] = []

		def save(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Response:
			saved.append(body or b"")
			return 200, {}, (body or b"").replace(b"\n", b"\r\n")

		original = fake.__call__

		def transport(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Response:
			if method == "POST" and url.endswith("/tailnet/-/acl"):
				return save(method, url, headers, body)
			return original(method, url, headers, body)

		result = apply(TOKEN, RULES, lambda m: True, transport=transport)
		self.assertFalse(result.wasReformatted)

	def test_token_never_in_results(self):
		echoes = {"message": f"bad token {TOKEN}"}
		for key in (
			"GET /tailnet/-/settings",
			"GET /tailnet/-/acl",
			"POST /tailnet/-/acl/validate",
			"POST /tailnet/-/acl",
		):
			for response in (_json(401, echoes), _json(200, echoes), OSError(TOKEN)):
				with self.subTest(key=key, response=response):
					fake = FakeTailscale()
					fake.set(key, response)
					result = _run(fake)
					self.assertNotIn(TOKEN, repr(result))
					self.assertNotIn("tskey", repr(result))


class TestTokenCheck(unittest.TestCase):
	def test_looks_like_token(self):
		self.assertTrue(looksLikeToken(TOKEN))
		self.assertTrue(looksLikeToken(f"  {TOKEN}\n"))
		self.assertFalse(looksLikeToken("hello"))
		self.assertFalse(looksLikeToken("tskey-api-"))
		self.assertFalse(looksLikeToken("tskey-auth-abc"))
		self.assertFalse(looksLikeToken("tskey-api-abc def"))


if __name__ == "__main__":
	unittest.main()
