# A part of Remote over Tailscale, an add-on for NonVisual Desktop Access (NVDA)
# Copyright (C) 2026 Rui Batista
# This file is covered by the GNU General Public License, version 2 or later.
# See the file COPYING.txt for more details.

"""Unit tests for the NVDA-free modules of the add-on.

The add-on package ``tailscaleRemote`` has an ``__init__.py`` that imports NVDA modules.
To test the NVDA-free modules outside NVDA, register an empty package object with the right
``__path__`` so that ``import tailscaleRemote.grants`` loads only that submodule.
"""

import sys
import types
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parents[2] / "addon" / "globalPlugins" / "tailscaleRemote"

if "tailscaleRemote" not in sys.modules:
	_pkg = types.ModuleType("tailscaleRemote")
	_pkg.__path__ = [str(_PKG_DIR)]
	sys.modules["tailscaleRemote"] = _pkg
