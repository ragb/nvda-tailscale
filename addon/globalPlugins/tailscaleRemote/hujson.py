# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Minimal HuJSON (JSON with comments and trailing commas) support for tailnet policy files.

No NVDA imports.

- :func:`toJSON` parses HuJSON into Python objects (comments and trailing commas removed).
- :func:`insertGrants` adds grant objects to the policy's ``"grants"`` array by inserting one
  contiguous span of text. Every byte of the original text is kept: removing the
  inserted span gives back the original exactly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any


class HuJSONError(ValueError):
	"""The text is not valid HuJSON (or not the shape a policy file must have)."""


class Kind(Enum):
	"""The kind of a HuJSON token."""

	STRING = "string"
	COMMENT = "comment"
	PUNCT = "punct"
	LITERAL = "literal"


@dataclass(frozen=True)
class Token:
	"""A HuJSON token, as offsets into the source text."""

	kind: Kind
	start: int
	end: int
	"""Exclusive end offset."""


_PUNCT = "{}[],:"
_WHITESPACE = " \t\r\n﻿"


def tokenize(text: str) -> list[Token]:
	"""Split ``text`` into strings, comments, punctuation and literals (whitespace is skipped)."""
	tokens: list[Token] = []
	i = 0
	n = len(text)
	while i < n:
		c = text[i]
		if c in _WHITESPACE:
			i += 1
		elif c == '"':
			j = i + 1
			while True:
				if j >= n:
					raise HuJSONError(f"unterminated string at offset {i}")
				if text[j] == "\\":
					j += 2
					continue
				if text[j] == '"':
					break
				j += 1
			tokens.append(Token(Kind.STRING, i, j + 1))
			i = j + 1
		elif text.startswith("//", i):
			j = text.find("\n", i)
			j = n if j < 0 else j
			tokens.append(Token(Kind.COMMENT, i, j))
			i = j
		elif text.startswith("/*", i):
			j = text.find("*/", i + 2)
			if j < 0:
				raise HuJSONError(f"unterminated comment at offset {i}")
			tokens.append(Token(Kind.COMMENT, i, j + 2))
			i = j + 2
		elif c in _PUNCT:
			tokens.append(Token(Kind.PUNCT, i, i + 1))
			i += 1
		else:
			j = i
			while j < n and text[j] not in _WHITESPACE and text[j] not in _PUNCT and text[j] != '"':
				if text.startswith("//", j) or text.startswith("/*", j):
					break
				j += 1
			tokens.append(Token(Kind.LITERAL, i, j))
			i = j
	return tokens


def _significant(tokens: list[Token]) -> list[Token]:
	return [t for t in tokens if t.kind is not Kind.COMMENT]


def toJSON(text: str) -> Any:
	"""Parse HuJSON text into Python objects."""
	tokens = _significant(tokenize(text))
	parts: list[str] = []
	for index, token in enumerate(tokens):
		value = text[token.start : token.end]
		if value == ",":
			nxt = tokens[index + 1] if index + 1 < len(tokens) else None
			if nxt is not None and text[nxt.start] in "]}":
				continue  # trailing comma
		parts.append(value)
	try:
		return json.loads(" ".join(parts))
	except ValueError as e:
		raise HuJSONError(str(e)) from e


def _matching(text: str, tokens: list[Token], openIndex: int) -> int:
	"""Index in ``tokens`` (significant only) of the bracket closing ``tokens[openIndex]``."""
	depth = 0
	for index in range(openIndex, len(tokens)):
		ch = text[tokens[index].start]
		if tokens[index].kind is not Kind.PUNCT:
			continue
		if ch in "[{":
			depth += 1
		elif ch in "]}":
			depth -= 1
			if depth == 0:
				return index
	raise HuJSONError("unbalanced brackets")


def _lineStart(text: str, offset: int) -> int:
	return text.rfind("\n", 0, offset) + 1


def _indentBefore(text: str, offset: int) -> str | None:
	"""The whitespace before ``offset`` on its line, or ``None`` if other text precedes it."""
	start = _lineStart(text, offset)
	prefix = text[start:offset]
	return prefix if prefix.strip(" \t") == "" else None


def _lineIndent(text: str, offset: int) -> str:
	start = _lineStart(text, offset)
	end = start
	while end < len(text) and text[end] in " \t":
		end += 1
	return text[start:end]


def _indentBlock(block: str, indent: str) -> list[str]:
	return [indent + line if line else line for line in block.rstrip("\n").split("\n")]


def _firstNewlineOutsideComments(text: str, tokens: list[Token], start: int, end: int) -> int | None:
	"""Offset just after the first newline in ``text[start:end]`` that is not inside a block comment."""
	pos = start
	while pos < end:
		nl = text.find("\n", pos, end)
		if nl < 0:
			return None
		inside = any(t.kind is Kind.COMMENT and t.start < nl < t.end - 1 for t in tokens)
		if not inside:
			return nl + 1
		pos = nl + 1
	return None


def insertGrants(text: str, grantsText: str) -> str:
	"""Insert ``grantsText`` (grant objects, each followed by a comma) into the policy's grants.

	``grantsText`` is indented with tabs from column 0; it is re-indented to fit. If the policy
	has no top-level ``"grants"`` key, one is added right after the opening ``{``.
	"""
	allTokens = tokenize(text)
	tokens = _significant(allTokens)
	if not tokens or text[tokens[0].start] != "{" or tokens[0].kind is not Kind.PUNCT:
		raise HuJSONError("the policy is not a JSON object")
	topClose = _matching(text, tokens, 0)
	# Find the top-level "grants" key: a string at depth 1 followed by ':'.
	depth = 0
	arrayOpen: int | None = None
	for index in range(0, topClose):
		token = tokens[index]
		ch = text[token.start]
		if token.kind is Kind.PUNCT and ch in "[{":
			depth += 1
		elif token.kind is Kind.PUNCT and ch in "]}":
			depth -= 1
		elif (
			depth == 1
			and token.kind is Kind.STRING
			and json.loads(text[token.start : token.end]) == "grants"
			and index + 2 < len(tokens)
			and text[tokens[index + 1].start] == ":"
		):
			valueToken = tokens[index + 2]
			if text[valueToken.start] != "[":
				raise HuJSONError('"grants" is not a list')
			arrayOpen = index + 2
			break

	if arrayOpen is None:
		return _insertGrantsKey(text, allTokens, tokens[0], grantsText)

	arrayClose = _matching(text, tokens, arrayOpen)
	closeToken = tokens[arrayClose]
	last = tokens[arrayClose - 1]
	lastChar = text[last.start]
	needComma = not (last.kind is Kind.PUNCT and lastChar in ",[")
	closeIndent = _indentBefore(text, closeToken.start)
	if closeIndent is None:
		closeIndent = _lineIndent(text, tokens[arrayOpen].start)
	elementIndent = closeIndent + "\t"
	lines = _indentBlock(grantsText, elementIndent)

	if needComma:
		# Put the comma right after the last element so the insertion stays one span.
		return text[: last.end] + ",\n" + "\n".join(lines) + text[last.end :]
	afterLine = _firstNewlineOutsideComments(text, allTokens, last.end, closeToken.start)
	if afterLine is not None:
		insertion = "".join(line + "\n" for line in lines)
		return text[:afterLine] + insertion + text[afterLine:]
	# Everything on one line, e.g. "grants": [] - open a new line and close it again.
	insertion = "\n" + "\n".join(lines) + "\n" + closeIndent
	return text[: last.end] + insertion + text[last.end :]


def _insertGrantsKey(text: str, allTokens: list[Token], openBrace: Token, grantsText: str) -> str:
	lines = _indentBlock(grantsText, "\t\t")
	block = '\t"grants": [\n' + "".join(line + "\n" for line in lines) + "\t],\n"
	significant = _significant(allTokens)
	nextStart = significant[1].start if len(significant) > 1 else len(text)
	# Only use the end of the "{" line if nothing but whitespace and comments precede it.
	afterLine = _firstNewlineOutsideComments(text, allTokens, openBrace.end, nextStart)
	if afterLine is not None:
		return text[:afterLine] + block + text[afterLine:]
	return text[: openBrace.end] + "\n" + block + text[openBrace.end :]
