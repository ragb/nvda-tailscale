# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Tests against NVDA's real code, without running NVDA.

They check that the NVDA internals the add-on relies on are still what it expects, for each NVDA
version in ``.github/nvda-versions.json``. They need a built NVDA source tree on ``PYTHONPATH``
(``source`` and ``miscDeps/python``) and NVDA's Python; the "NVDA integration" workflow provides
both. Anywhere else they are skipped.

The set-up follows NVDA's own ``tests/unit/__init__.py``, minus what these tests do not use.
"""

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

try:
	import globalVars
except ImportError:
	raise unittest.SkipTest("NVDA's source is not on PYTHONPATH") from None

# This package's path may be relative; make it absolute before changing directory.
__path__[0] = os.path.dirname(os.path.abspath(__file__))
_PKG_DIR = Path(__path__[0]).parents[1] / "addon" / "globalPlugins" / "tailscaleRemote"

import monkeyPatches.comtypesMonkeyPatches  # noqa: E402

monkeyPatches.comtypesMonkeyPatches.replace_check_version()
monkeyPatches.comtypesMonkeyPatches.appendComInterfacesToGenSearchPath()

SOURCE_DIR = os.path.dirname(os.path.abspath(globalVars.__file__))
globalVars.appDir = SOURCE_DIR
# A fresh, throw-away configuration (NVDA's relay server also writes its certificate there).
globalVars.appArgs.configPath = tempfile.mkdtemp(prefix="nvdaConfig")
globalVars.appArgs.disableAddons = True
# NVDA loads some files relative to its source directory.
os.chdir(SOURCE_DIR)

import logging  # noqa: E402

from logHandler import log  # noqa: E402

log.addHandler(logging.NullHandler())
log.setLevel(100)

import config  # noqa: E402

config.initialize()

import languageHandler  # noqa: E402

# Installs the ``_`` translation function the add-on's modules use.
languageHandler.setLanguage("en")

# Same order as NVDA's tests: importing some modules (e.g. _remoteClient) before these hits a
# circular import between speech and nvwave.
import appModuleHandler  # noqa: E402

appModuleHandler.initialize()

import vision  # noqa: E402

vision.initialize()

import characterProcessing  # noqa: E402

characterProcessing.initialize()

import speech  # noqa: E402

speech.initialize()

# Load the add-on's modules without its package ``__init__``, which needs a running NVDA.
if "tailscaleRemote" not in sys.modules:
	_pkg = types.ModuleType("tailscaleRemote")
	_pkg.__path__ = [str(_PKG_DIR)]
	sys.modules["tailscaleRemote"] = _pkg
