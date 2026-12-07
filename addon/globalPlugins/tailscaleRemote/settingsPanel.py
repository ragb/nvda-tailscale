# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportUnknownParameterType=false, reportUntypedBaseClass=false, reportImportCycles=false
# wx and parts of NVDA have no type information; strict "unknown type" checks are disabled only
# in the modules that talk to them. NVDA-free modules stay fully strict.

"""The "Remote over Tailscale" category of NVDA's Settings dialog."""

from __future__ import annotations

from typing import override

import addonHandler
import wx  # pyright: ignore[reportMissingImports]
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel

from .hosting import (
	CONSENT_TIMEOUT_MAX,
	CONSENT_TIMEOUT_MIN,
	allowControlAtStartup,
	consentTimeout,
	setAllowControlAtStartup,
	setConsentTimeout,
)

addonHandler.initTranslation()


class TailscaleRemotePanel(SettingsPanel):
	"""The add-on's category in NVDA's Settings dialog."""

	# Translators: Title of the add-on's category in NVDA's Settings dialog.
	title = _("Remote over Tailscale")
	# NVDA announces panelDescription when the user moves into the category.
	panelDescription = _(
		# Translators: Description at the top of the add-on's category in NVDA's Settings dialog.
		"When Allow control over Tailscale when NVDA starts is checked, people allowed by your tailnet "
		"policy can control this computer whenever NVDA is running. This takes effect the next time NVDA "
		"starts. To allow control right now, use Allow control over Tailscale in the Tailscale submenu "
		"of NVDA's Remote Access menu.",
	)

	@override
	def makeSettings(self, sizer: wx.BoxSizer) -> None:
		sHelper = guiHelper.BoxSizerHelper(self, sizer=sizer)
		text = sHelper.addItem(wx.StaticText(self, label=self.panelDescription))
		text.Wrap(self.scaleSize(500))
		self.startupCheck = sHelper.addItem(
			# Translators: Checkbox in Settings: allow control over Tailscale each time NVDA starts.
			wx.CheckBox(self, label=_("Allow control over Tailscale when NVDA &starts")),
		)
		self.startupCheck.SetValue(allowControlAtStartup())
		self.consentTimeoutEdit = sHelper.addLabeledControl(
			# Translators: Label of a setting: how many seconds the prompt asking whether to accept
			# someone controlling this computer waits for an answer before denying.
			_("Seconds to &wait for an answer before denying a request to control this computer"),
			nvdaControls.SelectOnFocusSpinCtrl,
			min=CONSENT_TIMEOUT_MIN,
			max=CONSENT_TIMEOUT_MAX,
			initial=consentTimeout(),
		)

	@override
	def onSave(self) -> None:
		# Only the startup option changes; whether control is allowed right now is left alone.
		setAllowControlAtStartup(self.startupCheck.GetValue())
		# Read each time a prompt is shown, so this applies from the next request.
		setConsentTimeout(self.consentTimeoutEdit.GetValue())


def register() -> None:
	"""Add the category to NVDA's Settings dialog."""
	if TailscaleRemotePanel not in NVDASettingsDialog.categoryClasses:
		NVDASettingsDialog.categoryClasses.append(TailscaleRemotePanel)


def unregister() -> None:
	"""Remove the category from NVDA's Settings dialog."""
	if TailscaleRemotePanel in NVDASettingsDialog.categoryClasses:
		NVDASettingsDialog.categoryClasses.remove(TailscaleRemotePanel)
