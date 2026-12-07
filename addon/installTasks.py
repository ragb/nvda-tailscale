# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

"""Install tasks: ask before installing on a computer without Tailscale.

NVDA runs :func:`onInstall` on a background thread (``systemUtils.ExecAndPump`` in
``addonHandler.installAddonBundle``); an exception cancels the installation and removes the
add-on's files (``addonHandler/__init__.py``, verified in ``release-2026.1``,
``release-2026.3.1`` and ``release-2026.3.2``). ``MessageDialog.ask`` is thread safe (``gui/message.py``).
"""

import os

import addonHandler
from gui.message import MessageDialog, ReturnCode

addonHandler.initTranslation()


class InstallCancelled(Exception):
	"""The user chose not to install the add-on without Tailscale."""


def _isTailscaleInstalled() -> bool:
	# Same check as the add-on's tailscaleApi.isTailscaleInstalled, which cannot be imported here
	# without loading the global plugin.
	for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
		base = os.environ.get(env)
		if base and os.path.isfile(os.path.join(base, "Tailscale", "tailscale-ipn.exe")):
			return True
	return False


def onInstall() -> None:
	if _isTailscaleInstalled():
		return
	answer = MessageDialog.ask(
		_(
			# Translators: Asked when installing the add-on on a computer without Tailscale.
			"Tailscale is not installed on this computer. Remote over Tailscale needs it to work. "
			"You can install Tailscale from tailscale.com later.\n\n"
			"Install the add-on anyway?",
		),
		# Translators: Title of the question asked when installing the add-on without Tailscale.
		_("Remote over Tailscale"),
	)
	if answer != ReturnCode.YES:
		raise InstallCancelled("Installation cancelled: Tailscale is not installed")
