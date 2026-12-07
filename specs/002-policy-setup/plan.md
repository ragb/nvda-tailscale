# Implementation Plan: Set Up Tailnet Policy

**Branch**: `002-policy-setup` | **Date**: 2026-12-07 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-policy-setup/spec.md`

## Summary

A "Set up tailnet policy" command in the Remote over Tailscale add-on turns a few answers into
the exact NVDA Remote grants from feature 001's policy contract.

- **Story 1 (copy-paste)**: copies the rule, opens the admin console policy editor, and reads
  out a plain-language summary and paste instructions.
- **Story 2 (apply it for me)**: with a pasted API access token, the add-on:
  1. reads the tailnet settings, stopping if the policy is managed by GitOps;
  2. reads the commented policy and its version marker;
  3. inserts only the missing grants by a byte-preserving text edit;
  4. has Tailscale validate the result;
  5. asks the user to confirm;
  6. saves with `If-Match`, so concurrent edits are never overwritten.

  The token lives only in a local variable.
- **UI**: built only from NVDA helpers: `SettingsDialog`, `addLabeledControl`,
  `CustomCheckListBox`, `MessageDialog`, `ui.browseableMessage` and `api.copyToClip`.

## Technical Context

**Language/Version**: Python 3.13 (NVDA 2026.1+, Constitution 1.2.0).

**Primary Dependencies**: NVDA (`gui.settingsDialogs`, `gui.guiHelper`, `gui.nvdaControls`,
`gui.message`, `ui`, `api`) and the stdlib (`urllib.request`, `ssl`, `json`, `re`). There are no
third-party packages. Feature 001 modules are reused: `tailscaleApi` (people and tags list),
`grants.CAPABILITY` and `gatekeeper.GATEKEEPER_PORT`.

**Storage**: none. Nothing is persisted, and specifically never the token.

**Testing**: `unittest` for the NVDA-free modules:
- `policyRules` (generation and equivalence);
- `hujson` (tokenizer, `toJSON`, `insertGrants`, with a byte-preservation property over many
  real-world-style policies);
- `adminApi` (status mapping, ETag/If-Match, validate parsing, unknownResult, no token in
  errors), using a fake opener.

The UI is validated by hand with [quickstart.md](quickstart.md).

**Target Platform**: Windows, NVDA 2026.1–2026.3.1. Network access to `api.tailscale.com` is
needed for Story 2 only.

**Project Type**: an extension of the existing NVDA global plugin.

**Performance Goals**: apply completes in under 10 s on a normal connection (SC-002 is under
1 minute end to end).

**Constraints**: the token is never persisted or logged (FR-008); bytes outside the insertion are
untouched (FR-011); `If-Match` is mandatory (FR-012); the API is contacted only after an explicit
user action.

**Scale/Scope**: policy files up to a few hundred KB, and 1–2 inserted grants.

## Constitution Check

*GATE: checked before Phase 0 and re-checked after Phase 1.*

| Principle | Check | Result |
|-----------|-------|--------|
| I. Template conformance | New modules live in the existing package and use the same tooling | Pass |
| II. Verify, don't assume | NVDA helpers verified at 2026.1 and 2026.3.1 (research N1). Tailscale API verified against the official OpenAPI spec (T1–T6). The one unverified point (comment round trip) is a spike and release gate (S1) | Pass |
| III. Effortless UX or no ship | Story 1 needs no credentials and removes all hand-editing. Story 2 is optional and falls back to Story 1 everywhere. Story 2 is gated on S1 | Pass |
| IV. Extend, don't fork | No NVDA internals are touched; only public GUI helpers are used | Pass |
| V. Secure by default | Token kept in memory for a single run, sanitised errors, no logging of headers, TLS with default verification, contact only `api.tailscale.com` and console URLs, add-only edits, confirmation before save, `If-Match` | Pass |
| Tech: only new NVDA | No shims | Pass |
| Tech: NVDA GUI helpers | Every dialog is a `SettingsDialog`/`MessageDialog`/`browseableMessage`. No missing helper needed (research N1) | Pass |

Re-check after Phase 1: no violations. **Follow-up (not this feature):** the constitution's
1.2.0 TODO to review feature 001's `dialogs.py` (`ComputerListDialog` label via
`addLabeledControl`; "Allow control" as a settings panel). This is tracked as a polish task here
because the same file is touched.

**T026 outcome (2026-12-07)**: the `ComputerListDialog` list now uses `addLabeledControl` (the
helper also hides the label with the list). Moving "Allow control over Tailscale" from a
checkable menu item to an NVDA settings panel is **deferred**: it would change feature 001's UI
contract (menu item plus toggle gesture), so it needs its own spec change.

## Project Structure

### Documentation (this feature)

```text
specs/002-policy-setup/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── policy-rules.md
│   ├── tailscale-api.md
│   └── ui.md
├── checklists/requirements.md
└── tasks.md            # /speckit-tasks
```

### Source Code (additions to the existing add-on)

```text
addon/globalPlugins/tailscaleRemote/
├── policyRules.py      # NEW, NVDA-free: AccessPlan validation, grant generation, snippet text, equivalence
├── hujson.py           # NEW, NVDA-free: tokenizer, toJSON(), insertGrants()
├── adminApi.py         # NEW, NVDA-free: Tailscale admin API client + apply flow (opener injected)
├── policySetup.py      # NEW: questions dialog, result dialog, token dialog, outcome messages (NVDA helpers only)
├── dialogs.py          # CHANGED: "Set up policy" button in the no-computers / not_permitted guidance
└── __init__.py         # CHANGED: menu item
tests/unit/
├── test_policyRules.py
├── test_hujson.py
└── test_adminApi.py
readme.md               # CHANGED: "Set up tailnet policy" section (help page source)
```

**Structure Decision**: as in feature 001, NVDA-free logic is kept separate from the
NVDA-facing UI so that it can be unit-tested. `policySetup.py` is the only new module that
imports NVDA.

## Key design notes

- **Threading**: the apply flow runs on a worker thread, and every dialog is raised with
  `wxCallOnMain` (blocking, returns the answer) or `wx.CallAfter`. The confirmation question is
  asked from the worker via `wxCallOnMain(MessageDialog.ask, …)`, so the flow reads top to
  bottom.
- **Token hygiene**: the token passes from `TokenDialog.onOk` straight into `adminApi.apply(token,
  …)` as an argument. The dialog's text control is cleared before the dialog is destroyed. Clipboard
  operations never involve the token.
- **Equivalence before insert**: grants already present are skipped, so running the command
  twice changes nothing (Story 2 scenario 2).
- **Conflict retry**: on 412 the user may retry, which re-runs steps 2–6 with a fresh read. The
  token is reused only within the same run.

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|------|------------|--------------------------------------|
| Own HuJSON tokenizer/inserter | FR-011 byte preservation | Parse and re-serialise destroys comments; there is no stdlib HuJSON library and no third-party packages are allowed |
