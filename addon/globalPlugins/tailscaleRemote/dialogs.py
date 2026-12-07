# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownLambdaType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false
# pyright: reportImportCycles=false
# wx, comtypes and parts of NVDA have no type information; strict "unknown type" checks are
# disabled only in the modules that talk to them. NVDA-free modules stay fully strict.
# reportImportCycles: pyright treats ``from . import x`` as importing the package __init__;
# that is not a runtime cycle.

"""User interface: computer list dialog, consent prompt and spoken messages.

All functions here run on the GUI
(main) thread unless stated otherwise.
"""

from __future__ import annotations

import os
import subprocess
import threading
import webbrowser
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass

import addonHandler
import gui
import ui
import wx  # pyright: ignore[reportMissingImports]
from gui.message import Button, DialogType, MessageDialog, ReturnCode
from logHandler import log

from . import discovery, tailscaleApi
from .discovery import ControllableComputer
from .gatekeeper import Caller, CallerLeft, ConsentTimedOut
from .policySetup import startPolicySetup
from .tailscaleApi import Availability, TailscaleState

addonHandler.initTranslation()

REFRESH_INTERVAL_MS = 5_000
TAILSCALE_DOWNLOAD_URL = "https://tailscale.com/download/windows"


# ---------------------------------------------------------------------------- actions


def openHelp() -> None:
	"""Open this add-on's help page."""
	addon = addonHandler.getCodeAddon()
	path = addon.getDocFilePath()
	if path:
		os.startfile(path)  # noqa: S606


def openTailscaleApp() -> None:
	"""Start the Tailscale app, if it is installed."""
	path = tailscaleApi.tailscaleAppPath()
	if path:
		_discard = subprocess.Popen([path])  # noqa: S603
	else:
		_discard = webbrowser.open(TAILSCALE_DOWNLOAD_URL)


def _openURL(url: str) -> None:
	_discard = webbrowser.open(url)


def _openDownloadPage() -> None:
	_openURL(TAILSCALE_DOWNLOAD_URL)


@dataclass(frozen=True)
class Guidance:
	"""A spoken explanation with an optional next step."""

	message: str
	actionLabel: str | None = None
	action: Callable[[], None] | None = None


def guidanceForState(state: TailscaleState) -> Guidance | None:
	"""Explain why Tailscale cannot be used right now; ``None`` if it is ready."""
	a = state.availability
	if a is Availability.RUNNING:
		if state.isKeyExpired:
			return Guidance(
				# Translators: Spoken when this computer's Tailscale key has expired.
				_("This computer's Tailscale key has expired. Sign in to Tailscale again."),
				# Translators: Button that opens the Tailscale app.
				_("Open &Tailscale"),
				openTailscaleApp,
			)
		return None
	if a is Availability.NOT_INSTALLED:
		return Guidance(
			# Translators: Spoken when Tailscale is not installed.
			_("Tailscale is required for Remote over Tailscale, but it is not installed."),
			# Translators: Button that opens the Tailscale download page.
			_("&Download Tailscale"),
			_openDownloadPage,
		)
	if a in (Availability.NOT_RUNNING, Availability.STOPPED, Availability.STARTING):
		return Guidance(
			# Translators: Spoken when Tailscale is installed but not connected.
			_("Tailscale is not running or not connected."),
			_("Open &Tailscale"),
			openTailscaleApp,
		)
	if a is Availability.NEEDS_LOGIN:
		authURL = state.authURL
		return Guidance(
			# Translators: Spoken when Tailscale needs the user to sign in.
			_("Tailscale needs you to sign in."),
			# Translators: Button that opens the Tailscale sign-in page.
			_("&Sign in"),
			(lambda: _openURL(authURL)) if authURL else openTailscaleApp,
		)
	if a is Availability.NEEDS_MACHINE_AUTH:
		return Guidance(
			# Translators: Spoken when the tailnet admin has not yet approved this computer.
			_("This computer is waiting for approval by your Tailscale network administrator."),
		)
	if a is Availability.IN_USE_BY_OTHER_USER:
		return Guidance(
			# Translators: Spoken when another Windows account owns the Tailscale connection.
			_("Tailscale is being used by another Windows account on this computer."),
		)
	return Guidance(
		# Translators: Spoken when the Tailscale client gave an unexpected answer.
		_("Could not talk to Tailscale. Try again, or restart the Tailscale app."),
		_("Open &Tailscale"),
		openTailscaleApp,
	)


def refusalMessage(reason: str, name: str) -> str:
	"""Spoken text for a gatekeeper refusal code."""
	match reason:
		case "not_permitted":
			# Translators: Spoken when the Tailscale policy does not allow controlling a computer.
			return _("You are not allowed to control {name}.").format(name=name)
		case "declined":
			# Translators: Spoken when the person at the other computer declined the session.
			return _("{name} declined.").format(name=name)
		case "timeout":
			# Translators: Spoken when nobody answered the prompt on the other computer.
			return _("{name} did not answer.").format(name=name)
		case "busy":
			# Translators: Spoken when the other computer is already in a Remote session.
			return _("{name} is already in a Remote session.").format(name=name)
		case "pending":
			# Translators: Spoken when the person at the other computer is still being asked to accept
			# an earlier request.
			return _("{name} is still being asked to accept your earlier request.").format(name=name)
		case _:
			return _(
				# Translators: Spoken when the other computer could not be reached.
				"Could not reach {name}. It may not be allowing control over Tailscale.",
			).format(name=name)


def showGuidance(guidance: Guidance, title: str) -> None:
	"""Speak and show ``guidance`` with its action button, plus Help."""
	buttons: list[Button] = []
	if guidance.action is not None and guidance.actionLabel:
		action = guidance.action
		buttons.append(
			Button(
				id=ReturnCode.YES,
				label=guidance.actionLabel,
				callback=lambda payload: action(),
				defaultFocus=True,
			),
		)
	buttons.append(
		# Translators: Button that opens the add-on help.
		Button(id=ReturnCode.HELP, label=_("&Help"), callback=lambda payload: openHelp()),
	)
	# Translators: Close button.
	buttons.append(Button(id=ReturnCode.CLOSE, label=_("Close"), fallbackAction=True))
	dlg = MessageDialog(None, guidance.message, title, DialogType.WARNING, buttons=buttons)
	gui.runScriptModalDialog(dlg)


# ---------------------------------------------------------------------------- consent prompt


def askConsent(caller: Caller) -> Future[bool]:
	"""Show the consent prompt; safe to call from any thread.

	Deny is the default and fallback. The gatekeeper ends the request when nobody answers in time
	or the caller hangs up; the prompt then closes and says why.
	"""
	future: Future[bool] = Future()
	wx.CallAfter(_showConsent, caller, future)
	return future


def _resolve(future: Future[bool], isAllowed: bool) -> None:
	if not future.done():
		try:
			future.set_result(isAllowed)
		except Exception:  # noqa: BLE001 - already resolved or cancelled
			pass


def _showConsent(caller: Caller, future: Future[bool]) -> None:
	if future.done():
		return
	message = _(
		# Translators: Consent prompt when someone wants to control this computer over Tailscale.
		"{user} on {machine} wants to control this computer. Allow?",
	).format(user=caller.userName, machine=caller.machineName)
	buttons = (
		Button(
			id=ReturnCode.YES,
			# Translators: Button allowing a Remote over Tailscale session.
			label=_("&Allow"),
			callback=lambda payload: _resolve(future, True),
		),
		Button(
			id=ReturnCode.NO,
			# Translators: Button denying a Remote over Tailscale session.
			label=_("&Deny"),
			callback=lambda payload: _resolve(future, False),
			defaultFocus=True,
			fallbackAction=True,
		),
	)
	try:
		# Translators: Title of the consent prompt.
		dlg = MessageDialog(None, message, _("Remote over Tailscale"), DialogType.WARNING, buttons=buttons)
	except Exception:
		log.exception("Remote over Tailscale: could not create the consent prompt")
		_resolve(future, False)
		return

	future.add_done_callback(lambda f: wx.CallAfter(_afterConsent, dlg, caller, f))
	mainFrame = gui.mainFrame
	assert mainFrame is not None
	mainFrame.prePopup()
	_discard = dlg.Show()
	dlg.Raise()
	mainFrame.postPopup()


def _closeDialog(dlg: MessageDialog) -> None:
	try:
		if dlg and dlg.IsShown():
			dlg.Close()
	except RuntimeError:
		pass  # already destroyed


def _afterConsent(dlg: MessageDialog, caller: Caller, future: Future[bool]) -> None:
	"""Close the prompt once the request has ended, and say why if nobody answered it."""
	_closeDialog(dlg)
	reason = None if future.cancelled() else future.exception()
	if isinstance(reason, ConsentTimedOut):
		# Translators: Spoken when the consent prompt closes because nobody answered in time.
		ui.message(_("No answer. Denied."))
	elif isinstance(reason, CallerLeft):
		# Translators: Spoken when the person asking to control this computer stopped asking.
		ui.message(_("{user} stopped asking.").format(user=caller.userName))


# ---------------------------------------------------------------------------- computer list


class ComputerListDialog(wx.Dialog):
	"""Lists the computers the user may control."""

	def __init__(
		self,
		parent: wx.Window,
		onChoose: Callable[[ControllableComputer], None],
		loadState: Callable[[], TailscaleState] = tailscaleApi.getState,
	) -> None:
		# Translators: Title of the computer list dialog.
		super().__init__(parent, title=_("Connect to a Tailscale computer"))
		self._onChoose = onChoose
		self._loadState = loadState
		self._entries: list[ControllableComputer] = []
		self._isLoading = False
		self._isClosed = False
		self._isFirstLoad = True

		mainSizer = wx.BoxSizer(wx.VERTICAL)
		sHelper = gui.guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# The NVDA helper hides the label whenever the list is hidden.
		self.computerList = sHelper.addLabeledControl(
			# Translators: Label of the list of computers.
			_("&Computers:"),
			wx.ListBox,
			size=(420, 220),
		)
		self.stateText = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(420, 80))
		sHelper.addItem(self.stateText, flag=wx.EXPAND)
		self.stateText.Hide()

		buttons = gui.guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: Button that connects to the selected computer.
		self.connectButton = buttons.addButton(self, id=wx.ID_OK, label=_("C&onnect"))
		# Translators: Button that refreshes the computer list.
		self.refreshButton = buttons.addButton(self, label=_("&Refresh"))
		# Translators: Button that opens the tailnet policy setup.
		self.policyButton = buttons.addButton(self, label=_("Set up &policy..."))
		self.policyButton.Hide()
		# Translators: Button that opens the add-on help.
		self.helpButton = buttons.addButton(self, id=wx.ID_HELP, label=_("&Help"))
		buttons.addButton(self, id=wx.ID_CLOSE, label=_("Close"))
		sHelper.addDialogDismissButtons(buttons)
		mainSizer.Add(sHelper.sizer, border=gui.guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL | wx.EXPAND)
		self.SetSizerAndFit(mainSizer)
		self.SetEscapeId(wx.ID_CLOSE)
		self.connectButton.SetDefault()

		self.connectButton.Bind(wx.EVT_BUTTON, self._onConnect)
		self.computerList.Bind(wx.EVT_LISTBOX_DCLICK, self._onConnect)
		self.refreshButton.Bind(wx.EVT_BUTTON, lambda evt: self.refresh())
		self.policyButton.Bind(wx.EVT_BUTTON, lambda evt: self._onSetUpPolicy())
		self.helpButton.Bind(wx.EVT_BUTTON, lambda evt: openHelp())
		self.Bind(wx.EVT_CLOSE, self._onClose)
		self.Bind(wx.EVT_BUTTON, lambda evt: self.Close(), id=wx.ID_CLOSE)

		self._timer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, lambda evt: self.refresh(), self._timer)
		# Translators: Shown while the computer list is loading.
		self._setStateText(_("Looking for computers…"))
		self.refresh()
		self._timer.Start(REFRESH_INTERVAL_MS)
		self.CentreOnScreen()

	# -- loading (worker thread) --

	def refresh(self) -> None:
		"""Reload the list of computers on a worker thread, unless a reload is already running."""
		if self._isLoading or self._isClosed:
			return
		self._isLoading = True
		threading.Thread(target=self._load, name="tailscaleRemoteDiscovery", daemon=True).start()

	def _load(self) -> None:
		state = self._loadState()
		entries: list[ControllableComputer] = []
		if guidanceForState(state) is None:
			entries = discovery.discover(state, whoisFn=tailscaleApi.whois)
		wx.CallAfter(self._update, state, entries)

	# -- updates (GUI thread) --

	def _update(self, state: TailscaleState, entries: list[ControllableComputer]) -> None:
		self._isLoading = False
		if self._isClosed:
			return
		guidance = guidanceForState(state)
		if guidance is not None:
			self._entries = []
			self._setStateText(guidance.message)
			return
		if not entries:
			self._entries = []
			self._setStateText(
				# Translators: Shown when no computers are shared for NVDA Remote with this user.
				_("No computers are shared with you for NVDA Remote. Press Set up policy to share some."),
				shouldOfferPolicy=True,
			)
			return
		shouldAnnounce = not self._isFirstLoad
		self._applyEntries(entries, shouldAnnounce)
		self._isFirstLoad = False

	def _onSetUpPolicy(self) -> None:
		self.Close()
		startPolicySetup()

	def _setStateText(self, text: str, shouldOfferPolicy: bool = False) -> None:
		self.policyButton.Show(shouldOfferPolicy)
		self.computerList.Hide()
		self.connectButton.Disable()
		self.stateText.SetValue(text)
		self.stateText.Show()
		self.Layout()
		if self.FindFocus() in (None, self.computerList, self.connectButton):
			(self.policyButton if shouldOfferPolicy else self.helpButton).SetFocus()
		if not self._isFirstLoad:
			ui.message(text)
		self._isFirstLoad = False

	@staticmethod
	def _label(entry: ControllableComputer) -> str:
		if entry.isAvailable and entry.isBusy:
			# Translators: Status of a computer that is in another Remote session.
			status = _("busy")
		elif entry.isAvailable:
			# Translators: Status of a computer that can be controlled now.
			status = _("online")
		elif entry.computer.isOnline:
			# Translators: Status of an online computer that is not allowing control right now.
			status = _("not allowing control")
		else:
			# Translators: Status of an offline computer.
			status = _("offline")
		parts = [entry.name, status]
		if entry.computer.owner:
			parts.append(entry.computer.owner)
		return ", ".join(parts)

	def _applyEntries(self, entries: list[ControllableComputer], shouldAnnounce: bool) -> None:
		wasEmpty = not self._entries
		previous = {e.computer.stableID: e for e in self._entries}
		selected = self.computerList.GetSelection()
		selectedID = self._entries[selected].computer.stableID if 0 <= selected < len(self._entries) else None
		self._entries = entries
		labels = [self._label(e) for e in entries]
		if self.computerList.GetStrings() != labels:
			self.computerList.Set(labels)
		newIndex = 0
		for index, entry in enumerate(entries):
			if entry.computer.stableID == selectedID:
				newIndex = index
		self.computerList.SetSelection(newIndex)
		if not self.computerList.IsShown():
			self.policyButton.Hide()
			self.stateText.Hide()
			self.computerList.Show()
			self.connectButton.Enable()
			self.Layout()
			if wasEmpty:
				self.computerList.SetFocus()
		if shouldAnnounce:
			for entry in entries:
				before = previous.get(entry.computer.stableID)
				if before is None or before.isAvailable != entry.isAvailable or before.isBusy != entry.isBusy:
					ui.message(self._label(entry))
			for stableID, before in previous.items():
				if all(e.computer.stableID != stableID for e in entries):
					# Translators: Spoken when a computer disappears from the list.
					ui.message(_("{name} is no longer available").format(name=before.name))

	def _onConnect(self, evt: wx.CommandEvent) -> None:
		index = self.computerList.GetSelection()
		if not self.computerList.IsShown() or not (0 <= index < len(self._entries)):
			return
		entry = self._entries[index]
		if not entry.isAvailable:
			if entry.computer.isOnline:
				ui.message(refusalMessage("unreachable", entry.name))
			else:
				# Translators: Spoken when choosing an offline computer.
				ui.message(_("{name} is offline.").format(name=entry.name))
			return
		self.Close()
		self._onChoose(entry)

	def _onClose(self, evt: wx.CloseEvent) -> None:
		self._isClosed = True
		self._timer.Stop()
		self.Destroy()
