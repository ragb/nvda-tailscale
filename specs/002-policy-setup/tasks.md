---

description: "Task list for Set Up Tailnet Policy"
---

# Tasks: Set Up Tailnet Policy

**Input**: Design documents from `specs/002-policy-setup/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Requested by plan.md (Testing): `unittest` for the NVDA-free modules `policyRules`,
`hujson` and `adminApi`. The UI is validated by hand with quickstart.md.

**Organization**: Tasks are grouped by user story so each story can be built and tested on its
own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on unfinished tasks)
- **[Story]**: the user story the task belongs to (US1, US2, US3)

All source paths are relative to the repository root. The add-on package is
`addon/globalPlugins/tailscaleRemote/`.

---

## Phase 1: Setup

- [X] T001 Confirm the baseline is green before changes: `uv run ruff check .`, `uv run pyright`, `uv run python -m unittest discover -s tests` from the repository root

---

## Phase 2: Foundational (blocks all stories)

- [X] T002 [P] Write tests for the HuJSON tokenizer and `toJSON()` in tests/unit/test_hujson.py: strings containing `//` and `/*`, escaped quotes, line and block comments, trailing commas in objects and arrays, and a policy with comments parsing to the same dict as its plain-JSON equivalent
- [X] T003 [P] Write tests for `AccessPlan` validation and grant generation in tests/unit/test_policyRules.py, covering data-model.md `AccessPlan.scope`, `AccessPlan.confirm`, `AccessPlan.helpers`, `AccessPlan.helped`, `AccessPlan.listOffline`, and every grant in contracts/policy-rules.md (self, helpers, reverse rule, `CAPABILITY` and `GATEKEEPER_PORT` imported from feature 001)
- [X] T004 [P] Implement the tokenizer and `toJSON(text) -> Any` in addon/globalPlugins/tailscaleRemote/hujson.py (NVDA-free, research N3)
- [X] T005 [P] Implement `AccessPlan` (frozen dataclass with `validate()` returning the offending field or None) and `generate(plan) -> GeneratedRuleSet` in addon/globalPlugins/tailscaleRemote/policyRules.py, per data-model.md `AccessPlan` and `GeneratedRuleSet.grants` / `GeneratedRuleSet.text`, with formatting per contracts/policy-rules.md (tabs, trailing commas, leading comment)
- [X] T006 Run the unit tests and fix failures until test_hujson and test_policyRules pass

**Checkpoint**: rules can be generated and policy text can be parsed.

---

## Phase 3: User Story 1 - Generate the rule and paste it (P1) 🎯 MVP

**Goal**: answer questions, get the rule on the clipboard, the editor open, and spoken instructions.

**Independent Test**: quickstart.md Scenarios 1, 2 and 5.

- [X] T007 [US1] Add a `tailnetPeople(state) -> list[str]` helper returning sorted user logins and peer tags from the local status in addon/globalPlugins/tailscaleRemote/tailscaleApi.py, returning an empty list when Tailscale is not running (FR-016), with a test in tests/unit/test_tailscaleApi.py
- [X] T008 [US1] Implement `QuestionsDialog(SettingsDialog)` in addon/globalPlugins/tailscaleRemote/policySetup.py per contracts/ui.md section 1: `addLabeledControl` for every control, `CustomCheckListBox` lists with typed-entry Add buttons, helper controls shown only for scope = helpers, confirm default per data-model.md `AccessPlan.confirm`, validation on OK that announces the problem and focuses the control
- [X] T009 [US1] Implement the translatable spoken summary `summarize(plan) -> str` in addon/globalPlugins/tailscaleRemote/policySetup.py (contracts/ui.md section 2 examples)
- [X] T010 [US1] Implement the result `MessageDialog` in addon/globalPlugins/tailscaleRemote/policySetup.py with the buttons Copy and open policy editor (`api.copyToClip`, `os.startfile` of the console URL, spoken paste instructions), Show rule text (`ui.browseableMessage` with close and copy buttons), Apply it for me (stub until US2) and Close
- [X] T011 [US1] Add the "Set up tailnet policy..." menu item and an unassigned script "Set up the tailnet policy for Remote over Tailscale" in addon/globalPlugins/tailscaleRemote/__init__.py, opening `QuestionsDialog` with `gui.runScriptModalDialog`/`prePopup` (FR-001)
- [X] T012 [US1] Add a "Set up policy" button to the guidance for "No computers are shared with you" and refusal `not_permitted` in addon/globalPlugins/tailscaleRemote/dialogs.py (contracts/ui.md Entry points)

**Checkpoint**: Story 1 works with no token (MVP).

---

## Phase 4: User Story 2 - Apply it for me (P2)

**Goal**: an admin with a token applies the rule safely, keeping all other bytes.

**Independent Test**: quickstart.md Scenarios 3 and 4 on a test tailnet, after Scenario 0 (spike S1) passes.

- [X] T013 [P] [US2] Add tests for `insertGrants(text, grantsText)` in tests/unit/test_hujson.py: insert into an existing grants array with and without a trailing comma, into an empty array, with comments after the last element, with `"grants"` appearing inside a string or comment, with no grants key (inserted after the top-level `{`), and a byte-preservation property (removing the inserted span gives the original) over a set of real-world-style policies
- [X] T014 [P] [US2] Add equivalence tests to tests/unit/test_policyRules.py per contracts/policy-rules.md Equivalence: set comparison of src/dst, case-insensitive emails, `tcp:6838`/`tcp:*`/`*`, role and effective confirm, and `missingGrants()` returning only what is absent
- [X] T015 [P] [US2] Add tests in tests/unit/test_adminApi.py with a fake opener for every row of contracts/tailscale-api.md: settings with external management, ETag captured and sent as `If-Match`, a missing ETag mapped to serverError, validate `{}` and warnings-only as pass and any other message as validationFailed, 401/403/404/412/429/5xx mapping, a timeout during save mapped to unknownResult, the response-differs warning, and that no exception message or log text contains the token
- [X] T016 [US2] Implement `insertGrants()` in addon/globalPlugins/tailscaleRemote/hujson.py (research N3)
- [X] T017 [US2] Implement `isEquivalent()` and `missingGrants(policy, generated)` in addon/globalPlugins/tailscaleRemote/policyRules.py
- [X] T018 [US2] Implement addon/globalPlugins/tailscaleRemote/adminApi.py (NVDA-free): `ApplyOutcome` enum per data-model.md `ApplyOutcome`, a `PolicySnapshot` dataclass per data-model.md `PolicySnapshot.text`/`etag`/`externallyManaged`/`externalLink`, the request helper (urllib, default SSL context, 15 s timeout, User-Agent without user details, sanitized errors), and `apply(token, ruleSet, confirm, opener=None) -> (ApplyOutcome, detail)` following the data-model.md state flow, where `confirm` is a callback receiving the summary of rules to add
- [X] T019 [US2] Run the unit tests and fix failures until all pass
- [X] T020 [US2] Implement the token `SettingsDialog` (`TE_PASSWORD`, explanatory text, `tskey-api-` check) and the worker-thread flow in addon/globalPlugins/tailscaleRemote/policySetup.py: speak "Reading your tailnet policy…", call `adminApi.apply` on a thread, ask the confirmation with `wxCallOnMain(MessageDialog.ask, …)`, clear the text control before destroying the dialog, and never store the token in an attribute (FR-008)
- [X] T021 [US2] Implement the outcome messages in addon/globalPlugins/tailscaleRemote/policySetup.py per contracts/ui.md section 5, with a "Copy rule instead" button where listed and "Try again" on conflict re-running from the read
- [X] T022 [US2] Replace the Apply it for me stub from T010 with the token dialog in addon/globalPlugins/tailscaleRemote/policySetup.py

**Checkpoint**: Story 2 works end to end; release it only after spike S1 passes.

---

## Phase 5: User Story 3 - Help getting a token (P3)

**Goal**: the user can create a token with only speech and the keyboard.

**Independent Test**: quickstart.md Scenario 4, the `hello` case, plus following the spoken token steps.

- [X] T023 [US3] Add the "How do I get a token?" button to the token dialog in addon/globalPlugins/tailscaleRemote/policySetup.py: open `https://console.tailscale.com/admin/settings/keys` and speak the steps (contracts/ui.md section 3)

---

## Phase 6: Polish & Cross-Cutting

- [X] T024 [P] Add a "Set up tailnet policy" section to readme.md (help page source): both paths, needed roles, token hygiene, what to do when the policy is managed elsewhere, and a full example for a policy with no `grants` section
- [X] T025 [P] Add a 0.2.0 entry to changelog.md and bump `addon_version` to 0.2.0 in buildVars.py
- [X] T026 Constitution 1.2.0 follow-up: in addon/globalPlugins/tailscaleRemote/dialogs.py label the `ComputerListDialog` list with `addLabeledControl`, and record in plan.md whether "Allow control" moves to a settings panel (deferred if it changes 001's UX contract)
- [X] T027 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, the unit tests and `uv run scons`; check that translator comments sit directly above each `_(` and that no `tskey-api` value appears in any source, log call or test fixture outside obvious fake tokens
- [X] T028 Manual validation by the user: quickstart.md Scenarios 0–5, recording the S1 result in research.md

---

## Dependencies & Execution Order

- Phase 1 → Phase 2 → stories.
- US1 (Phase 3) needs Phase 2 only.
- US2 (Phase 4) needs Phase 2 and T010 (the result dialog it hooks into).
- US3 (Phase 5) needs T020 (the token dialog).
- Polish comes last; T028 is the manual gate, and spike S1 gates the release of US2.

Within phases: tests before implementation (T002/T003 before T004/T005; T013–T015 before
T016–T018). All of policySetup.py is one file, so T008–T010 and T020–T023 are sequential.

## Parallel Examples

- Phase 2: T002, T003, T004 and T005 touch four different files.
- US2: T013, T014 and T015 (three test files) together; then T016, T017 and T018 touch three
  different modules and can also run together.
- Polish: T024 and T025.

## Implementation Strategy

1. **MVP**: Phases 1–3. Story 1 needs no credentials and works for everyone; ship it as soon as
   quickstart Scenarios 1, 2 and 5 pass.
2. **Increment**: Phase 4 and Phase 5, released only after spike S1 (quickstart Scenario 0)
   confirms that comments survive the round trip.
3. **Polish**: Phase 6.
