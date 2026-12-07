# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Tailscale admin API client and the "Apply it for me" flow.

No NVDA imports. Reads, validates and saves the tailnet policy through the Tailscale API.

Token hygiene: the token is only ever a parameter or local variable. It is placed in the
``Authorization`` header of each request and nowhere else. Errors carry the HTTP status and the
response's ``message`` only, and any accidental copy of the token is masked before it leaves
this module.
"""

from __future__ import annotations

import http.client
import json
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, override

from . import hujson
from .policyRules import GeneratedRuleSet, mayStillAsk, missingRules

API_BASE = "https://api.tailscale.com/api/v2"
TIMEOUT_SECONDS = 15.0
USER_AGENT = "NVDA-RemoteOverTailscale"
TOKEN_PREFIX = "tskey-api-"

Transport = Callable[[str, str, Mapping[str, str], bytes | None], tuple[int, Mapping[str, str], bytes]]
"""``(method, url, headers, body) -> (status, lower-cased response headers, body)``.

Raises :class:`OSError` (including timeouts) on network failures.
"""


class ApplyOutcome(StrEnum):
	"""How applying the rules ended."""

	APPLIED = "applied"
	ALREADY_PRESENT = "alreadyPresent"
	CANCELLED = "cancelled"
	EXTERNALLY_MANAGED = "externallyManaged"
	INVALID_TOKEN = "invalidToken"
	FORBIDDEN = "forbidden"
	CONFLICT = "conflict"
	VALIDATION_FAILED = "validationFailed"
	TAILNET_NOT_FOUND = "tailnetNotFound"
	RATE_LIMITED = "rateLimited"
	NETWORK_ERROR = "networkError"
	UNKNOWN_RESULT = "unknownResult"
	SERVER_ERROR = "serverError"


@dataclass(frozen=True)
class ApplyResult:
	"""The outcome of :func:`apply`, shown to the user."""

	outcome: ApplyOutcome
	detail: str = ""
	"""Sanitised extra information: Tailscale's message, an external link or an HTTP status."""
	added: GeneratedRuleSet | None = None
	"""The rules added (applied) or that would have been added."""
	wasReformatted: bool = False
	"""Applied, but Tailscale's saved text differs from the text sent."""
	mayStillAsk: bool = False
	"""The rules say not to ask, but another NVDA Remote grant in the policy asks, and wins."""


@dataclass(frozen=True)
class PolicySnapshot:
	"""The policy file as read, with the ETag needed to save it back."""

	text: str
	etag: str
	isExternallyManaged: bool = False
	externalLink: str | None = None


class ApiError(Exception):
	"""A failed request, already mapped to an outcome. Never contains the token."""

	def __init__(self, outcome: ApplyOutcome, detail: str = "") -> None:
		super().__init__(f"{outcome.value}: {detail}" if detail else outcome.value)
		self.outcome = outcome
		self.detail = detail


def looksLikeToken(text: str) -> bool:
	"""A quick check that the text looks like an API access token, before contacting Tailscale."""
	text = text.strip()
	return (
		text.startswith(TOKEN_PREFIX) and len(text) > len(TOKEN_PREFIX) and not any(c.isspace() for c in text)
	)


# ---------------------------------------------------------------------------- transport


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
	"""Refuse redirects: urllib would otherwise send the token to the new location."""

	@override
	def redirect_request(self, *args: object, **kwargs: object) -> None:
		return None


def urllibTransport(
	method: str,
	url: str,
	headers: Mapping[str, str],
	body: bytes | None,
) -> tuple[int, Mapping[str, str], bytes]:
	"""Default transport: stdlib urllib with default certificate verification.

	Redirects are not followed, so the ``Authorization`` header is never sent anywhere else.
	"""
	request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
	opener = urllib.request.build_opener(
		urllib.request.HTTPSHandler(context=ssl.create_default_context()),
		_NoRedirectHandler(),
	)
	try:
		with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
			return (
				response.status,
				{k.lower(): v for k, v in response.headers.items()},
				response.read(),
			)
	except urllib.error.HTTPError as e:
		with e:
			return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
	except urllib.error.URLError as e:
		reason = e.reason
		raise OSError(str(reason)) from None
	except http.client.HTTPException as e:
		raise OSError(type(e).__name__) from None


# ---------------------------------------------------------------------------- client


def _mask(text: str, token: str) -> str:
	return text.replace(token, "***") if token else text


def _message(body: bytes) -> str:
	try:
		data = json.loads(body)
	except ValueError:
		return ""
	if isinstance(data, dict):
		message = data.get("message")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
		if isinstance(message, str):
			return message
	return ""


def statusOutcome(status: int) -> ApplyOutcome:
	"""Map an HTTP status of the Tailscale API to an outcome."""
	match status:
		case 400:
			return ApplyOutcome.VALIDATION_FAILED
		case 401:
			return ApplyOutcome.INVALID_TOKEN
		case 403:
			return ApplyOutcome.FORBIDDEN
		case 404:
			return ApplyOutcome.TAILNET_NOT_FOUND
		case 412:
			return ApplyOutcome.CONFLICT
		case 429:
			return ApplyOutcome.RATE_LIMITED
		case _:
			return ApplyOutcome.SERVER_ERROR


class AdminClient:
	"""One "Apply it for me" run. Holds the token only for the duration of :func:`apply`."""

	def __init__(
		self,
		token: str,
		transport: Transport = urllibTransport,
		userAgent: str = USER_AGENT,
	) -> None:
		super().__init__()
		self._token = token.strip()
		self._transport = transport
		self._userAgent = userAgent

	def discard(self) -> None:
		"""Forget the token, so it is not kept in memory any longer than needed"""
		self._token = ""

	def _request(
		self,
		method: str,
		path: str,
		*,
		accept: str = "application/json",
		contentType: str | None = None,
		body: bytes | None = None,
		ifMatch: str | None = None,
		isUnknownOnNetworkError: bool = False,
	) -> tuple[Mapping[str, str], bytes]:
		headers = {
			"Authorization": f"Bearer {self._token}",
			"User-Agent": self._userAgent,
			"Accept": accept,
		}
		if contentType:
			headers["Content-Type"] = contentType
		if ifMatch:
			headers["If-Match"] = ifMatch
		try:
			status, respHeaders, respBody = self._transport(method, API_BASE + path, headers, body)
		except OSError as e:
			outcome = ApplyOutcome.UNKNOWN_RESULT if isUnknownOnNetworkError else ApplyOutcome.NETWORK_ERROR
			raise ApiError(outcome, _mask(type(e).__name__, self._token)) from None
		if status != 200:
			detail = _message(respBody) or f"HTTP {status}"
			raise ApiError(statusOutcome(status), _mask(detail, self._token))
		return respHeaders, respBody

	def readSettings(self) -> tuple[bool, str | None]:
		"""``(aclsExternallyManagedOn, aclsExternalLink)``."""
		_headers, body = self._request("GET", "/tailnet/-/settings")
		try:
			data = json.loads(body)
		except ValueError:
			raise ApiError(ApplyOutcome.SERVER_ERROR, "invalid settings response") from None
		if not isinstance(data, dict):
			raise ApiError(ApplyOutcome.SERVER_ERROR, "invalid settings response")
		settings: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
		link = settings.get("aclsExternalLink")
		return bool(settings.get("aclsExternallyManagedOn")), link if isinstance(link, str) and link else None

	def readPolicy(self) -> PolicySnapshot:
		"""Read the tailnet policy file as HuJSON, with the ETag needed to save it back."""
		headers, body = self._request("GET", "/tailnet/-/acl", accept="application/hujson")
		etag = headers.get("etag", "")
		if not etag:
			raise ApiError(ApplyOutcome.SERVER_ERROR, "no ETag")
		return PolicySnapshot(text=body.decode("utf-8"), etag=etag)

	def validate(self, text: str) -> None:
		"""Raise :class:`ApiError` (validationFailed) unless Tailscale accepts ``text``."""
		_headers, body = self._request(
			"POST",
			"/tailnet/-/acl/validate",
			contentType="application/hujson",
			body=text.encode("utf-8"),
		)
		problem = validationProblem(body)
		if problem is not None:
			raise ApiError(ApplyOutcome.VALIDATION_FAILED, _mask(problem, self._token))

	def save(self, text: str, etag: str) -> str:
		"""Save with ``If-Match``; returns the saved text as Tailscale reports it."""
		_headers, body = self._request(
			"POST",
			"/tailnet/-/acl",
			accept="application/hujson",
			contentType="application/hujson",
			body=text.encode("utf-8"),
			ifMatch=etag,
			isUnknownOnNetworkError=True,
		)
		return body.decode("utf-8", "replace")


def validationProblem(body: bytes) -> str | None:
	"""``None`` if a validate response means success (``{}`` or warnings only); else the reason."""
	try:
		data: Any = json.loads(body) if body.strip() else {}
	except ValueError:
		return "invalid validate response"
	if not isinstance(data, dict):
		return "invalid validate response"
	result: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
	message = result.get("message")
	if not isinstance(message, str) or not message.strip():
		return None
	if message.strip().lower().startswith("warning"):
		return None
	details: list[str] = [message.strip()]
	items = result.get("data")
	if isinstance(items, list) and items:
		first = items[0]  # pyright: ignore[reportUnknownVariableType]
		if isinstance(first, dict):
			errors = first.get("errors")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
			if isinstance(errors, list) and errors:
				details.append(str(errors[0]))  # pyright: ignore[reportUnknownArgumentType]
	return ": ".join(details)


def _normalizeNewlines(text: str) -> str:
	return text.replace("\r\n", "\n").strip()


def apply(
	token: str,
	ruleSet: GeneratedRuleSet,
	confirm: Callable[[GeneratedRuleSet], bool],
	transport: Transport = urllibTransport,
	userAgent: str = USER_AGENT,
) -> ApplyResult:
	"""Run the "Apply it for me" flow. Never raises :class:`ApiError`.

	``confirm`` is called with the rules about to be added, after Tailscale validated the new
	policy; it returns whether to save.
	"""
	client = AdminClient(token, transport, userAgent)
	del token
	try:
		isExternallyManaged, link = client.readSettings()
		if isExternallyManaged:
			return ApplyResult(ApplyOutcome.EXTERNALLY_MANAGED, link or "")
		snapshot = client.readPolicy()
		try:
			policy = hujson.toJSON(snapshot.text)
		except hujson.HuJSONError as e:
			return ApplyResult(ApplyOutcome.SERVER_ERROR, f"could not read the policy: {e}")
		missing = missingRules(policy, ruleSet)
		stillAsks = mayStillAsk(policy, ruleSet)
		if not missing.rules:
			return ApplyResult(ApplyOutcome.ALREADY_PRESENT, mayStillAsk=stillAsks)
		try:
			newText = hujson.insertGrants(snapshot.text, missing.text)
		except hujson.HuJSONError as e:
			return ApplyResult(ApplyOutcome.SERVER_ERROR, f"could not edit the policy: {e}", missing)
		client.validate(newText)
		if not confirm(missing):
			return ApplyResult(ApplyOutcome.CANCELLED, added=missing)
		saved = client.save(newText, snapshot.etag)
		changed = _normalizeNewlines(saved) != _normalizeNewlines(newText)
		return ApplyResult(ApplyOutcome.APPLIED, added=missing, wasReformatted=changed, mayStillAsk=stillAsks)
	except ApiError as e:
		return ApplyResult(e.outcome, e.detail)
	finally:
		client.discard()
