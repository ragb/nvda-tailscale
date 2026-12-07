# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownLambdaType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false
# pyright: reportImportCycles=false
# wx and parts of NVDA have no type information; strict "unknown type" checks are disabled only
# in the modules that talk to them. NVDA-free modules stay fully strict.

"""Set up tailnet policy: questions, result, token prompt and outcome messages.

Uses NVDA's GUI helpers only: ``SettingsDialog``, ``BoxSizerHelper.addLabeledControl``,
``CustomCheckListBox``, ``MessageDialog``, ``ui.browseableMessage`` and ``api.copyToClip``.

Token hygiene: the token is read from the password field in ``TokenDialog.onOk``, the
field is cleared, and the value is passed as an argument to the worker thread, which hands it
to :func:`adminApi.apply`. It is never stored in an attribute, logged, or copied.
"""

from __future__ import annotations

import threading
import webbrowser
from collections.abc import Sequence
from typing import Any, override

import addonHandler
import api
import gui
import ui
import wx  # pyright: ignore[reportMissingImports]
from gui import guiHelper, nvdaControls
from gui.message import Button, DefaultButtonSet, DialogType, MessageDialog, ReturnCode
from gui.settingsDialogs import SettingsDialog
from logHandler import log

from . import adminApi, tailscaleApi
from .adminApi import ApplyOutcome, ApplyResult
from .grants import ROLE_CONTROLLABLE
from .policyRules import AccessPlan, GeneratedRuleSet, PlanField, Rule, Scope, generate, skipsAsking

addonHandler.initTranslation()

POLICY_EDITOR_URL = "https://console.tailscale.com/admin/acls/file"
"""The JSON editor tab of Access controls."""
KEYS_URL = "https://console.tailscale.com/admin/settings/keys"
SPEAK_AFTER_BROWSER_MS = 2_000


def _title() -> str:
	# Translators: Title of the Set up tailnet policy dialogs.
	return _("Set up tailnet policy")


def _mainFrame() -> Any:
	mainFrame = gui.mainFrame
	assert mainFrame is not None
	return mainFrame


def _userAgent() -> str:
	try:
		return f"{adminApi.USER_AGENT}/{addonHandler.getCodeAddon().version}"
	except Exception:  # noqa: BLE001 - the version is only informative
		return adminApi.USER_AGENT


# ---------------------------------------------------------------------------- entry point


def startPolicySetup() -> None:
	"""Open the questions dialog; people and tags are read from local Tailscale first."""

	def work() -> None:
		state = tailscaleApi.getState()
		wx.CallAfter(_openQuestions, state.people, state.selfLogin)

	threading.Thread(target=work, name="tailscaleRemotePolicySetup", daemon=True).start()


def _openQuestions(people: tuple[str, ...], selfLogin: str) -> None:
	_mainFrame().popupSettingsDialog(QuestionsDialog, people=people, selfLogin=selfLogin)


# ---------------------------------------------------------------------------- text


def _names(entries: Sequence[str]) -> str:
	return ", ".join(entries)


def summarize(plan: AccessPlan) -> str:
	"""Plain-language summary of what the rules allow."""
	if plan.scope is Scope.SELF:
		if plan.shouldConfirm:
			text = _(
				# Translators: Summary of a policy rule letting the user's own computers control each other, with confirmation.
				"Your own computers can control each other. The controlled "
				"computer will ask to accept each time.",
			)
		else:
			# Translators: Summary of a policy rule letting the user's own computers control each other.
			text = _("Your own computers can control each other without asking.")
	else:
		helpers = _names(plan.helpers)
		helped = _names(plan.helped)
		if plan.shouldConfirm:
			text = _(
				# Translators: Summary of a helpers rule with confirmation. {helpers} and {helped} are lists of people.
				"{helpers} can control the computers of {helped}. {helped} "
				"will be asked to accept each time.",
			)
		else:
			# Translators: Summary of a helpers rule without confirmation. {helpers} and {helped} are lists of people.
			text = _("{helpers} can control the computers of {helped} without asking.")
		text = text.format(helpers=helpers, helped=helped)
	if plan.shouldListOffline:
		# Translators: Added to the policy summary when offline computers are also listed.
		text += " " + _("Computers are listed even while they are offline.")
	return text


def _isReverse(rule: Rule) -> bool:
	values = next(iter(rule.grant["app"].values()))
	return any(v.get("role") == ROLE_CONTROLLABLE for v in values)


def summarizeRules(plan: AccessPlan, rules: GeneratedRuleSet) -> str:
	"""Summary of only the rules that will be added (confirmation before saving)."""
	if all(_isReverse(r) for r in rules.rules):
		# Translators: Summary when only the rule listing offline computers is missing.
		return _("Computers are listed even while they are offline.")
	if len(rules) < 2:
		return summarize(
			AccessPlan(plan.scope, plan.shouldConfirm, plan.helpers, plan.helped, shouldListOffline=False),
		)
	return summarize(plan)


def pasteInstructions(ruleSet: GeneratedRuleSet) -> str:
	"""The spoken steps for pasting the rule into the policy file editor."""
	steps = _(
		# Translators: Spoken after the policy rule is copied and the policy editor is opened.
		"The rule is on the clipboard. In the policy file editor, find the line that says "
		'"grants", go to the end of that list, before the closing bracket, paste, then press Save. '
		"If there is no grants section, see the add-on help.",
	)
	if skipsAsking(ruleSet):
		# The rule cannot override an existing rule that asks (see policyRules.mayStillAsk).
		note = _(
			# Translators: Added to the paste steps when the new rule does not ask to accept.
			"If an existing NVDA Remote rule asks to accept, people it covers are still asked; set "
			'"confirm" to false there.',
		)
		return f"{steps} {note}"
	return steps


# ---------------------------------------------------------------------------- actions


def copyAndOpenEditor(ruleSet: GeneratedRuleSet) -> None:
	"""Copy the rule, open the policy editor, then speak the paste instructions."""
	if not api.copyToClip(ruleSet.text):
		# Translators: Spoken when the rule could not be copied.
		ui.message(_("Could not copy the rule. Use Show rule text instead."))
		return
	_discard = webbrowser.open(POLICY_EDITOR_URL)
	# The browser takes focus; speak once it has settled so the instructions are not cut off.
	wx.CallLater(SPEAK_AFTER_BROWSER_MS, ui.message, pasteInstructions(ruleSet))


def copyOnly(ruleSet: GeneratedRuleSet) -> None:
	"""Copy the rule to the clipboard and say so."""
	if api.copyToClip(ruleSet.text):
		# Translators: Spoken after the rule is copied to the clipboard.
		ui.message(_("Rule copied to the clipboard."))


def showRuleText(ruleSet: GeneratedRuleSet) -> None:
	"""Show the exact rule text in browse mode, with Copy and Close buttons."""
	# Translators: Title of the window showing the generated policy rule.
	ui.browseableMessage(ruleSet.text, _("Tailnet policy rule"), closeButton=True, copyButton=True)


def _showNonModal(dlg: MessageDialog) -> None:
	mainFrame = _mainFrame()
	mainFrame.prePopup()
	_discard = dlg.Show()
	dlg.Raise()
	mainFrame.postPopup()


# ---------------------------------------------------------------------------- questions


class QuestionsDialog(SettingsDialog):
	"""Who should control which computers."""

	helpId = ""

	def __init__(self, parent: wx.Window, people: Sequence[str] = (), selfLogin: str = "") -> None:
		# The signed-in user goes first; it is pre-checked as a helper.
		self._selfLogin = selfLogin
		self._people = ([selfLogin] if selfLogin else []) + [
			p for p in people if p.lower() != selfLogin.lower()
		]
		self._confirmTouched = False
		self.title = _title()
		super().__init__(parent)

	@override
	def makeSettings(self, sizer: wx.BoxSizer) -> None:
		sHelper = guiHelper.BoxSizerHelper(self, sizer=sizer)
		self.scopeChoice = sHelper.addLabeledControl(
			# Translators: Label of the choice of what the policy should allow.
			_("&Who should be able to control computers?"),
			wx.Choice,
			choices=[
				# Translators: Choice: the user controls their own computers.
				_("I control my own computers"),
				# Translators: Choice: helpers control other people's computers.
				_("Helpers control other people's computers"),
			],
		)
		self.scopeChoice.SetSelection(0)
		self.scopeChoice.Bind(wx.EVT_CHOICE, lambda evt: self._onScopeChanged())

		self._helpersSection = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		self.helpersList, self.helperEntry, self.helperAdd = self._personPicker(
			self._helpersSection,
			# Translators: Label of the list of helpers (people who control other computers).
			_("&Helpers"),
			# Translators: Label of the field for typing a helper's email address or tag.
			_("Add helper by &email or tag"),
			# Translators: Button adding the typed helper to the list.
			_("&Add"),
		)
		self.helpedList, self.helpedEntry, self.helpedAdd = self._personPicker(
			self._helpersSection,
			# Translators: Label of the list of people whose computers are controlled.
			_("People hel&ped"),
			# Translators: Label of the field for typing a helped person's email address or tag.
			_("Add person by e&mail or tag"),
			# Translators: Button adding the typed person to the list.
			_("A&dd"),
		)
		sHelper.addItem(self._helpersSection.sizer, flag=wx.EXPAND)
		if self._selfLogin:
			self.helpersList.Check(0, True)

		self.confirmCheck = sHelper.addItem(
			# Translators: Checkbox: the person at the controlled computer must accept each session.
			wx.CheckBox(self, label=_("Ask the person at the controlled computer to a&ccept each session")),
		)
		self.confirmCheck.SetValue(AccessPlan.defaultConfirm(Scope.SELF))
		self.confirmCheck.Bind(wx.EVT_CHECKBOX, lambda evt: setattr(self, "_confirmTouched", True))
		self.offlineCheck = sHelper.addItem(
			# Translators: Checkbox: also list computers while they are offline.
			wx.CheckBox(self, label=_("Also list computers while they are &offline")),
		)

	def _personPicker(
		self,
		section: guiHelper.BoxSizerHelper,
		listLabel: str,
		entryLabel: str,
		addLabel: str,
	) -> tuple[nvdaControls.CustomCheckListBox, wx.TextCtrl, wx.Button]:
		checkList = section.addLabeledControl(
			listLabel,
			nvdaControls.CustomCheckListBox,
			choices=self._people,
		)
		if self._people:
			checkList.SetSelection(0)
		row = guiHelper.BoxSizerHelper(self, orientation=wx.HORIZONTAL)
		entry = row.addLabeledControl(entryLabel, wx.TextCtrl)
		button = row.addItem(wx.Button(self, label=addLabel))
		section.addItem(row.sizer)
		button.Bind(wx.EVT_BUTTON, lambda evt: self._addTyped(checkList, entry))
		return checkList, entry, button

	def _addTyped(self, checkList: nvdaControls.CustomCheckListBox, entry: wx.TextCtrl) -> None:
		value = entry.GetValue().strip()
		if not value:
			entry.SetFocus()
			return
		lower = [s.lower() for s in checkList.GetStrings()]
		if value.lower() in lower:
			index = lower.index(value.lower())
		else:
			index = checkList.Append(value)
		checkList.Check(index, True)
		checkList.SetSelection(index)
		entry.SetValue("")
		# Translators: Spoken after a typed person is added and checked in a list.
		ui.message(_("{name} added and checked").format(name=value))
		entry.SetFocus()

	def _scope(self) -> Scope:
		return Scope.HELPERS if self.scopeChoice.GetSelection() == 1 else Scope.SELF

	def _onScopeChanged(self) -> None:
		scope = self._scope()
		_discard = self._helpersSection.sizer.ShowItems(scope is Scope.HELPERS)
		if not self._confirmTouched:
			self.confirmCheck.SetValue(AccessPlan.defaultConfirm(scope))
		self.Layout()
		self.Fit()

	@override
	def postInit(self) -> None:
		self._onScopeChanged()
		self.scopeChoice.SetFocus()

	@staticmethod
	def _checked(checkList: nvdaControls.CustomCheckListBox) -> tuple[str, ...]:
		return tuple(checkList.GetString(i) for i in checkList.GetCheckedItems())

	def plan(self) -> AccessPlan:
		"""The access plan described by the current answers."""
		return AccessPlan(
			scope=self._scope(),
			shouldConfirm=self.confirmCheck.GetValue(),
			helpers=self._checked(self.helpersList),
			helped=self._checked(self.helpedList),
			shouldListOffline=self.offlineCheck.GetValue(),
		).normalized()

	@override
	def onOk(self, evt: wx.CommandEvent) -> None:
		plan = self.plan()
		problem = plan.validate()
		if problem is not None:
			fieldName, entry = problem
			match fieldName:
				case PlanField.HELPERS | PlanField.HELPED if entry:
					# Translators: Validation error for a typed helper or person. {entry} is what was typed.
					message = _("{entry} is not an email address or tag.").format(entry=entry)
				case PlanField.HELPERS:
					# Translators: Validation error when no helper is checked.
					message = _("Check or add at least one helper.")
				case PlanField.HELPED:
					# Translators: Validation error when no helped person is checked.
					message = _("Check or add at least one person helped.")
				case _:
					# Translators: Validation error when someone is both a helper and a person helped.
					message = _("{entry} cannot be both a helper and a person helped.").format(entry=entry)
			focus = self.helpersList if fieldName is PlanField.HELPERS else self.helpedList
			ui.message(message)
			focus.SetFocus()
			return
		super().onOk(evt)
		wx.CallAfter(showResult, plan)


# ---------------------------------------------------------------------------- result


def showResult(plan: AccessPlan) -> None:
	"""Show the summary of the generated rules, with the ways to add them to the policy."""
	ruleSet = generate(plan)
	buttons = (
		Button(
			id=ReturnCode.CUSTOM_1,
			# Translators: Button that copies the rule and opens the Tailscale policy editor.
			label=_("&Copy and open policy editor"),
			callback=lambda payload: copyAndOpenEditor(ruleSet),
			defaultFocus=True,
		),
		Button(
			id=ReturnCode.CUSTOM_2,
			# Translators: Button that shows the generated rule text.
			label=_("&Show rule text"),
			callback=lambda payload: showRuleText(ruleSet),
			closesDialog=False,
		),
		Button(
			id=ReturnCode.CUSTOM_3,
			# Translators: Button that applies the rule to the tailnet policy using an API token.
			label=_("&Apply it for me..."),
			callback=lambda payload: wx.CallAfter(openTokenDialog, plan, ruleSet),
		),
		# Translators: Close button.
		Button(id=ReturnCode.CLOSE, label=_("Close"), fallbackAction=True),
	)
	_showNonModal(MessageDialog(None, summarize(plan), _title(), buttons=buttons))


# ---------------------------------------------------------------------------- token


def openTokenDialog(plan: AccessPlan, ruleSet: GeneratedRuleSet) -> None:
	"""Ask for a Tailscale API access token to apply the rules automatically."""
	_mainFrame().popupSettingsDialog(TokenDialog, plan=plan, ruleSet=ruleSet)


def tokenSteps() -> str:
	"""The steps for creating a Tailscale API access token."""
	return _(
		# Translators: Spoken after opening the Tailscale keys page.
		"On the Keys page, choose Generate access token, give it a description, choose 1 day, generate, "
		"copy the token, then come back and paste it here.",
	)


class TokenDialog(SettingsDialog):
	"""Ask for an API access token for this one run."""

	helpId = ""

	def __init__(self, parent: wx.Window, plan: AccessPlan, ruleSet: GeneratedRuleSet) -> None:
		self._plan = plan
		self._ruleSet = ruleSet
		# Translators: Title of the dialog asking for a Tailscale API access token.
		self.title = _("Apply policy with an API token")
		super().__init__(parent)

	@override
	def makeSettings(self, sizer: wx.BoxSizer) -> None:
		sHelper = guiHelper.BoxSizerHelper(self, sizer=sizer)
		explanation = _(
			# Translators: Explanation in the API token dialog.
			"The add-on needs a Tailscale API access token to change your tailnet policy. It is used once "
			"and never saved. The token must belong to a tailnet Owner, Admin or Network admin.",
		)
		intro = sHelper.addItem(wx.StaticText(self, label=explanation))
		intro.Wrap(self.scaleSize(480))
		self.tokenText = sHelper.addLabeledControl(
			# Translators: Label of the API access token field.
			_("API access &token:"),
			wx.TextCtrl,
			style=wx.TE_PASSWORD,
		)
		# Translators: Button explaining how to create an API access token.
		self.howButton = sHelper.addItem(wx.Button(self, label=_("&How do I get a token?")))
		self.howButton.Bind(wx.EVT_BUTTON, lambda evt: self._onHow())

	def _onHow(self) -> None:
		"""Open the Keys page and speak the steps."""
		_discard = webbrowser.open(KEYS_URL)
		wx.CallLater(SPEAK_AFTER_BROWSER_MS, ui.message, tokenSteps())

	@override
	def postInit(self) -> None:
		self.tokenText.SetFocus()

	@override
	def onOk(self, evt: wx.CommandEvent) -> None:
		if not adminApi.looksLikeToken(self.tokenText.GetValue()):
			# Translators: Spoken when the pasted text is not an API access token.
			ui.message(_("That does not look like an API access token. It starts with tskey-api-."))
			self.tokenText.SetFocus()
			return
		thread = threading.Thread(
			target=_applyWorker,
			args=(self.tokenText.GetValue().strip(), self._plan, self._ruleSet),
			name="tailscaleRemoteApplyPolicy",
			daemon=True,
		)
		self.tokenText.SetValue("")
		super().onOk(evt)
		thread.start()

	@override
	def onCancel(self, evt: wx.CommandEvent) -> None:
		self.tokenText.SetValue("")
		super().onCancel(evt)


# ---------------------------------------------------------------------------- apply flow (worker thread)


def _confirmApply(plan: AccessPlan, missing: GeneratedRuleSet) -> bool:
	"""Ask Yes or No before saving. Runs on the worker thread."""
	message = ngettext(
		# Translators: Confirmation before changing the tailnet policy. {summary} describes the rule.
		"This will add {n} rule to your tailnet policy: {summary} Everything else "
		"in the policy stays as it is. Apply now?",
		"This will add {n} rules to your tailnet policy: {summary} Everything else "
		"in the policy stays as it is. Apply now?",
		len(missing),
	).format(n=len(missing), summary=summarizeRules(plan, missing))

	def ask() -> ReturnCode:
		dlg = MessageDialog(None, message, _title(), DialogType.WARNING, buttons=DefaultButtonSet.YES_NO)
		return dlg.ShowModal()

	return guiHelper.wxCallOnMain(ask) == ReturnCode.YES


def _applyWorker(token: str, plan: AccessPlan, ruleSet: GeneratedRuleSet) -> None:
	userAgent = _userAgent()
	try:
		while True:
			# Translators: Spoken while the add-on reads the tailnet policy.
			wx.CallAfter(ui.message, _("Reading your tailnet policy…"))
			result = adminApi.apply(
				token,
				ruleSet,
				lambda missing: _confirmApply(plan, missing),
				userAgent=userAgent,
			)
			log.info(f"Remote over Tailscale: apply policy finished: {result.outcome.value} {result.detail}")
			if not guiHelper.wxCallOnMain(_showOutcome, result, ruleSet):
				break
	except Exception:
		log.error("Remote over Tailscale: apply policy failed unexpectedly", exc_info=False)
		_discard = guiHelper.wxCallOnMain(_showOutcome, ApplyResult(ApplyOutcome.SERVER_ERROR), ruleSet)
	finally:
		del token


# ---------------------------------------------------------------------------- outcomes


def outcomeMessage(result: ApplyResult) -> str:
	"""The message shown to the user for the result of applying the rules."""
	message = _baseOutcomeMessage(result)
	if result.mayStillAsk:
		message = f"{message} {stillAsksNote()}"
	return message


def stillAsksNote() -> str:
	"""Warning that an existing rule which asks to accept still applies."""
	return _(
		# Translators: Added when the user chose not to ask, but the policy has a rule that asks.
		"Your policy also has an NVDA Remote rule that asks to accept. Where both apply, people are "
		'still asked. To stop that, set "confirm" to false in that rule.',
	)


def _baseOutcomeMessage(result: ApplyResult) -> str:
	detail = result.detail
	match result.outcome:
		case ApplyOutcome.APPLIED if result.wasReformatted:
			return _(
				# Translators: Outcome: saved, but Tailscale returned different text.
				"Policy updated, but Tailscale changed its formatting. Please "
				"review it in the admin console.",
			)
		case ApplyOutcome.APPLIED:
			# Translators: Outcome: the policy was saved.
			return _("Policy updated. Computers allowed by it can now use Remote over Tailscale.")
		case ApplyOutcome.ALREADY_PRESENT:
			# Translators: Outcome: the policy already contains the rule.
			return _("Your policy already allows this. Nothing was changed.")
		case ApplyOutcome.CANCELLED:
			# Translators: Outcome: the user said No.
			return _("Nothing was changed.")
		case ApplyOutcome.EXTERNALLY_MANAGED if detail:
			return _(
				# Translators: Outcome: the policy is managed elsewhere, for example in git. {link} is where.
				"Your tailnet policy is managed outside the admin console, at "
				"{link}. Add the rule there instead.",
			).format(link=detail)
		case ApplyOutcome.EXTERNALLY_MANAGED:
			# Translators: Outcome: the policy is managed elsewhere, for example in git.
			return _("Your tailnet policy is managed outside the admin console. Add the rule there instead.")
		case ApplyOutcome.INVALID_TOKEN:
			# Translators: Outcome: Tailscale rejected the token.
			return _("The token was not accepted. It may be mistyped or expired.")
		case ApplyOutcome.FORBIDDEN:
			# Translators: Outcome: the token's user may not edit the policy.
			return _("This token cannot change the policy. It needs the Owner, Admin or Network admin role.")
		case ApplyOutcome.CONFLICT:
			return _(
				# Translators: Outcome: someone else saved the policy meanwhile.
				"Someone changed the policy just now. Nothing was overwritten. Try again?",
			)
		case ApplyOutcome.VALIDATION_FAILED:
			# Translators: Outcome: Tailscale rejected the new policy. {message} is Tailscale's reason.
			return _("Tailscale rejected the change: {message}. Nothing was saved.").format(message=detail)
		case ApplyOutcome.NETWORK_ERROR:
			# Translators: Outcome: no connection to Tailscale.
			return _("Could not reach Tailscale. Nothing was saved.")
		case ApplyOutcome.UNKNOWN_RESULT:
			return _(
				# Translators: Outcome: the connection dropped while saving.
				"The connection was lost while saving, so the result is unknown. "
				"Check the policy in the admin console.",
			)
		case _:
			# Translators: Outcome: other Tailscale errors. {detail} is the reason.
			return _("Tailscale could not complete the request ({detail}). Nothing was saved.").format(
				detail=detail or result.outcome.value,
			)


_SUCCESS = (ApplyOutcome.APPLIED, ApplyOutcome.ALREADY_PRESENT, ApplyOutcome.CANCELLED)


def _showOutcome(result: ApplyResult, ruleSet: GeneratedRuleSet) -> bool:
	"""Show the outcome modally on the GUI thread; return whether to retry (conflict only)."""
	buttons: list[Button] = []
	if result.outcome is ApplyOutcome.CONFLICT:
		# Translators: Button re-running the apply from a fresh read of the policy.
		buttons.append(Button(id=ReturnCode.YES, label=_("&Try again"), defaultFocus=True))
	if result.outcome not in _SUCCESS:
		copy = copyOnly if result.outcome is ApplyOutcome.EXTERNALLY_MANAGED else copyAndOpenEditor
		buttons.append(
			Button(
				id=ReturnCode.CUSTOM_1,
				# Translators: Button that falls back to copying the rule.
				label=_("&Copy rule instead"),
				callback=lambda payload: wx.CallAfter(copy, ruleSet),
			),
		)
	buttons.append(Button(id=ReturnCode.CLOSE, label=_("Close"), fallbackAction=True))
	dialogType = DialogType.STANDARD if result.outcome in _SUCCESS else DialogType.ERROR
	dlg = MessageDialog(None, outcomeMessage(result), _title(), dialogType, buttons=buttons)
	mainFrame = _mainFrame()
	mainFrame.prePopup()
	try:
		answer = dlg.ShowModal()
	finally:
		mainFrame.postPopup()
	return answer == ReturnCode.YES
