<!--
Sync Impact Report
- Version change: 1.1.0 → 1.2.0 (MINOR: materially expanded guidance)
- Modified principles: none
- Modified sections: Technical Constraints — added "use NVDA's GUI helpers, don't invent" rule
  (guiHelper, MessageDialog, SettingsPanel, nvdaControls, runScriptModalDialog/prePopup;
  raw wx only when no helper exists, justified in the plan)
- Added sections: none
- Removed sections: none
- Follow-up TODOs: review feature 001 UI (dialogs.py computer list, Tools menu setting) against
  this rule
-->

# NVDA Tailscale Constitution

## Core Principles

### I. NVDA Add-on Template Conformance

The project is an NVDA add-on and MUST follow the official NV Access add-on template
(`nvaccess/addonTemplate`, local reference copy at `../nvda-dev/nvda-addon-template`).

- Repository layout, `buildVars.py`, `manifest.ini.tpl`, `manifest-translated.ini.tpl`,
  `sconstruct`, `site_scons/`, `pyproject.toml` and `readme.md` MUST keep the template's
  structure and conventions; add-on code lives under `addon/`.
- Tooling MUST be the template's: `uv` for environments, SCons to build the `.nvda-addon`,
  `ruff` for lint/format, `pyright` for type checking, `prek` for pre-commit hooks, and the
  template's l10n pipeline for translations.
- The Python version MUST match the template's `requires-python` (currently 3.13), which tracks
  the Python bundled with supported NVDA releases.
- Deviations from the template MUST be justified in the feature plan; when the template changes
  upstream, the project SHOULD adopt the change rather than diverge.

Rationale: staying on the template keeps the add-on buildable, reviewable and publishable to the
NVDA Add-on Store with the least friction.

### II. Verify Against NVDA Source, Never Assume

Every claim about NVDA behaviour or internal APIs MUST be checked against NVDA source code before
it is used in a spec, plan or implementation.

- Sources of truth, in order: the local clone at `../nvda-dev/nvda`, then
  `github.com/nvaccess/nvda` at the tag matching the targeted NVDA version.
- NVDA Remote is part of NVDA core (`source/_remoteClient`); its transport, protocol, session and
  configuration code MUST be read, not guessed, before designing any integration.
- Plans and research notes MUST cite the file (and line or symbol) that supports each API or
  behaviour assumption. An uncited assumption is a blocking review finding.
- Private (`_`-prefixed) NVDA modules used by the add-on MUST be listed in the plan along with
  the NVDA versions they were verified against.

Rationale: NVDA internals change between releases and the remote client is private API; guessing
leads to add-ons that break silently for blind users.

### III. Effortless UX or It Does Not Ship (NON-NEGOTIABLE)

The purpose of the project is NVDA Remote over a Tailscale tailnet instead of a relay server,
with a user experience that is genuinely easy. Ease of use is a go/no-go gate, not a polish item.

- Connecting to a peer over Tailscale MUST take no more steps than connecting through a relay
  server, and SHOULD take fewer (e.g. choose a tailnet machine from a list instead of typing a
  host, port and key).
- Users MUST NOT be required to run Tailscale CLI commands, edit config files, type IP addresses
  or open firewall ports by hand.
- Every UI element MUST be fully operable and clearly announced with NVDA and the keyboard alone;
  state changes (connected, disconnected, peer offline, Tailscale not running) MUST be announced.
- Failure states MUST give a plain-language reason and the next action to take.
- If a feature (or the project as a whole) cannot meet these criteria because of Tailscale or
  NVDA limitations, it MUST be dropped or deferred rather than shipped in a degraded form. Specs
  MUST state the UX acceptance criteria, and plans MUST record the go/no-go decision.

Rationale: blind users already have a working relay-based NVDA Remote; a harder alternative adds
no value.

### IV. Extend NVDA Remote, Do Not Fork It

The add-on MUST integrate with NVDA's built-in remote client rather than reimplementing or
vendoring it.

- The NVDA Remote wire protocol and session semantics MUST remain compatible, so a standard NVDA
  instance on the other end works unless a spec explicitly justifies otherwise.
- Tailscale replaces the relay server as the path between peers; it MUST NOT change what is
  sent over that path.
- Integration points (patches, subclasses, hooks into `_remoteClient`) MUST be minimal,
  isolated in one module, and guarded so the add-on fails safe (disables itself and announces
  why) when NVDA internals do not match what was verified.
- Relay-based NVDA Remote MUST keep working with the add-on installed.

Rationale: forking the remote client would mean tracking every NVDA release by hand and risking
incompatibility with other NVDA users.

### V. Secure and Private by Default

- Peer reachability and identity MUST rely on the tailnet; listeners MUST bind only to
  Tailscale interfaces or addresses, never to all interfaces or public addresses.
- Secrets (keys, auth tokens) MUST NOT be logged or stored in plain text in NVDA config when a
  safer option exists.
- The add-on MUST NOT collect telemetry or contact third-party services beyond the local
  Tailscale client and the peers the user connects to.
- The add-on MUST NOT require administrator rights at runtime.

Rationale: a remote session gives full control of a user's computer; exposure must be minimal.

## Technical Constraints

- Platform: Windows, running inside NVDA. Minimum and last-tested NVDA versions MUST be set in
  `buildVars.py` and kept in line with the NVDA versions whose `_remoteClient` code was verified
  (Principle II).
- Only recent NVDA versions are supported. The minimum is NVDA 2026.1 (the first release on
  Python 3.13, matching the add-on template). The add-on MUST NOT carry compatibility code,
  shims or version branches for older NVDA releases. Raising the minimum version to adopt a
  newer NVDA API is allowed and preferred over working around an older one; each raise is noted
  in the changelog.
- Tailscale is an external prerequisite. The add-on talks to the locally installed Tailscale
  client through its supported interfaces (e.g. LocalAPI or CLI) and MUST detect and announce
  when Tailscale is missing, stopped or logged out.
- Third-party Python dependencies MUST be avoided; any that are needed MUST be pure Python,
  compatible with the add-on's Python version, and bundled in the add-on.
- All user-facing strings MUST be translatable through the template's gettext setup.
- User interface MUST be built with NVDA's own GUI helpers, not invented ones. Use:
  - `gui.guiHelper` (`BoxSizerHelper`, `addLabeledControl`, `ButtonHelper`,
    `addDialogDismissButtons`);
  - `gui.message.MessageDialog` and its helpers for prompts and messages;
  - `gui.settingsDialogs.SettingsPanel` for settings;
  - `gui.nvdaControls` where a matching control exists;
  - `gui.runScriptModalDialog` and `mainFrame.prePopup`/`postPopup` for showing dialogs.

  Raw wx widgets, custom layouts or custom dialog classes are allowed only when no NVDA helper
  covers the need. The plan MUST say which helper was missing. As with Principle II, check the
  helper's NVDA source before using it.

## Development Workflow & Quality Gates

- Work follows the Spec Kit flow: specify → clarify → plan → tasks → implement.
- Every plan MUST include a Constitution Check covering: template conformance (I), cited NVDA
  source references (II), the UX go/no-go decision with acceptance criteria (III), the
  remote-client integration surface (IV) and the security review (V).
- Before merge: `ruff` and `pyright` pass, the SCons build produces a valid `.nvda-addon`, and
  automated tests (where the template supports them) pass.
- Every user-facing flow MUST be tested by hand with NVDA running, using speech only, before
  release.

## Governance

This constitution overrides other project practices. Amendments are made through
`/speckit-constitution`, with a Sync Impact Report and a version bump:

- MAJOR: a principle is removed or redefined in a backward-incompatible way.
- MINOR: a principle or section is added, or guidance is materially expanded.
- PATCH: clarifications and wording fixes.

All specs, plans and reviews MUST check compliance; any violation MUST be justified in the plan's
Complexity Tracking section or fixed. Principle III cannot be waived by justification.

**Version**: 1.2.0 | **Ratified**: 2026-12-07 | **Last Amended**: 2026-12-07
