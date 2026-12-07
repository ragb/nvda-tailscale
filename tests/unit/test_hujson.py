# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

import unittest

from tailscaleRemote.hujson import HuJSONError, Kind, insertGrants, toJSON, tokenize

GRANT = '// Added\n{\n\t"src": ["a@example.com"],\n\t"dst": ["b@example.com"],\n},\n'
GRANT_OBJ = {"src": ["a@example.com"], "dst": ["b@example.com"]}

POLICIES = [
	# Typical admin-console default with comments.
	"""// Example/default ACLs for unrestricted connections.
{
	// Declare static groups of users.
	"groups": {
		"group:example": ["alice@example.com", "bob@example.com"],
	},
	"grants": [
		// Allow all connections.
		{"src": ["*"], "dst": ["*"], "ip": ["*"]},
	],
	"ssh": [
		{
			"action": "check",
			"src":    ["autogroup:member"],
			"dst":    ["autogroup:self"],
			"users":  ["autogroup:nonroot", "root"],
		},
	],
}
""",
	# No trailing comma after the last grant, and a trailing comment.
	"""{
  "grants": [
    {"src": ["*"], "dst": ["*"], "ip": ["*"]} // everything
  ]
}
""",
	# Empty grants array on one line.
	'{"acls": [{"action": "accept", "src": ["*"], "dst": ["*:*"]}], "grants": []}',
	# Empty grants array over several lines, CRLF line endings.
	'{\r\n\t"grants": [\r\n\t],\r\n\t"tagOwners": {"tag:x": ["autogroup:admin"]},\r\n}\r\n',
	# Legacy ACLs only, no grants key.
	"""// policy
{
	"acls": [
		{"action": "accept", "src": ["*"], "dst": ["*:*"]},
	],
}
""",
	# Tricky strings and comments mentioning grants.
	"""{
	/* "grants": [ not here ] */
	"note": "the \\"grants\\" // key is below",
	"nested": {"grants": ["not top level"]},
	"grants": [
		{"src": ["*"], "dst": ["*"], "ip": ["*"]}, // last, trailing comma
		/* a block
		   comment */
	],
}
""",
	# Everything on one line, no grants key.
	'{"acls": [{"action": "accept", "src": ["*"], "dst": ["*:*"]}]}',
]


def _removedSpan(original: str, edited: str) -> bool:
	"""Whether ``edited`` is ``original`` with exactly one contiguous span inserted."""
	if len(edited) <= len(original):
		return False
	prefix = 0
	while prefix < len(original) and original[prefix] == edited[prefix]:
		prefix += 1
	inserted = len(edited) - len(original)
	return edited[:prefix] + edited[prefix + inserted :] == original


class TestTokenize(unittest.TestCase):
	def test_strings_hide_comment_markers(self):
		text = '{"a": "// not a comment /* nor this */"}'
		kinds = [t.kind for t in tokenize(text)]
		self.assertNotIn(Kind.COMMENT, kinds)

	def test_escaped_quote(self):
		text = r'{"a": "say \"hi\""}'
		strings = [text[t.start : t.end] for t in tokenize(text) if t.kind is Kind.STRING]
		self.assertEqual(strings, ['"a"', r'"say \"hi\""'])

	def test_comments(self):
		text = "// line\n{/* block */}"
		comments = [text[t.start : t.end] for t in tokenize(text) if t.kind is Kind.COMMENT]
		self.assertEqual(comments, ["// line", "/* block */"])

	def test_unterminated(self):
		with self.assertRaises(HuJSONError):
			tokenize('{"a')
		with self.assertRaises(HuJSONError):
			tokenize("{/* x")


class TestToJSON(unittest.TestCase):
	def test_comments_and_trailing_commas(self):
		text = '// c\n{\n\t"a": [1, 2,], // x\n\t/* y */ "b": {"c": true,},\n}'
		self.assertEqual(toJSON(text), {"a": [1, 2], "b": {"c": True}})

	def test_matches_plain_json(self):
		policy = toJSON(POLICIES[0])
		self.assertEqual(policy["grants"], [{"src": ["*"], "dst": ["*"], "ip": ["*"]}])
		self.assertEqual(policy["groups"], {"group:example": ["alice@example.com", "bob@example.com"]})

	def test_invalid(self):
		with self.assertRaises(HuJSONError):
			toJSON('{"a": }')

	def test_all_samples_parse(self):
		for text in POLICIES:
			with self.subTest(text=text[:30]):
				self.assertIsInstance(toJSON(text), dict)


class TestInsertGrants(unittest.TestCase):
	def test_appends_to_existing_grants(self):
		for text in POLICIES:
			with self.subTest(text=text[:30]):
				before = toJSON(text)
				edited = insertGrants(text, GRANT)
				after = toJSON(edited)
				self.assertEqual(after["grants"], before.get("grants", []) + [GRANT_OBJ])
				for key, value in before.items():
					if key != "grants":
						self.assertEqual(after[key], value)

	def test_byte_preservation(self):
		for text in POLICIES:
			with self.subTest(text=text[:30]):
				self.assertTrue(_removedSpan(text, insertGrants(text, GRANT)))

	def test_nested_and_quoted_grants_untouched(self):
		after = toJSON(insertGrants(POLICIES[5], GRANT))
		self.assertEqual(after["nested"], {"grants": ["not top level"]})
		self.assertEqual(len(after["grants"]), 2)

	def test_indentation_follows_policy(self):
		edited = insertGrants(POLICIES[0], GRANT)
		self.assertIn('\t\t// Added\n\t\t{\n\t\t\t"src": ["a@example.com"],', edited)
		# The new grant goes after the existing one, before the closing bracket.
		self.assertLess(edited.index("Allow all connections"), edited.index("// Added"))
		self.assertLess(edited.index("// Added"), edited.index('"ssh"'))

	def test_adds_missing_comma(self):
		edited = insertGrants(POLICIES[1], GRANT)
		self.assertIn('"ip": ["*"]},\n', edited)

	def test_no_grants_key(self):
		edited = insertGrants(POLICIES[4], GRANT)
		self.assertTrue(edited.startswith('// policy\n{\n\t"grants": [\n\t\t// Added\n'))
		self.assertEqual(toJSON(edited)["grants"], [GRANT_OBJ])

	def test_twice(self):
		edited = insertGrants(insertGrants(POLICIES[0], GRANT), GRANT)
		self.assertEqual(len(toJSON(edited)["grants"]), 3)

	def test_rejects_non_object(self):
		with self.assertRaises(HuJSONError):
			insertGrants("[]", GRANT)
		with self.assertRaises(HuJSONError):
			insertGrants('{"grants": {}}', GRANT)


if __name__ == "__main__":
	unittest.main()
