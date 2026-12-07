# Feature Specification: Set Up Tailnet Policy

**Feature Branch**: `002-policy-setup`

**Created**: 2026-12-07

**Status**: Draft

**Input**: User description: "Add a 'Set up tailnet policy' command to the Remote over Tailscale
NVDA add-on: (1) guided copy-paste: ask who should control what, build the matching NVDA Remote
grant(s), copy them to the clipboard and open the Tailscale admin console's policy page; (2) an
optional 'apply it for me' path for tailnet admins: the user pastes a short-lived Tailscale API
access token once, the add-on reads the current policy, announces what it will add, validates
it with Tailscale, and saves it, keeping existing comments and formatting and without overwriting
concurrent changes; the token is never stored. If the automatic path is not possible (no admin
rights, policy managed by GitOps, API error) it falls back to the copy-paste path. Verify the
Tailscale API behaviour against official docs before relying on it."

## Context

Feature 001 (Remote over Tailscale) only works after a tailnet admin adds an NVDA Remote grant
to the tailnet policy. Today the user must read JSON examples in the help, edit them by hand
and paste them into the admin console. For a screen reader user that is the hardest step of the
whole setup. This feature removes that step: the add-on writes the grant for them, and applies it
too when they are a tailnet admin. Constitution Principle III (effortless UX) is the motivation.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Generate the right policy rule and paste it (Priority: P1)

A user opens "Set up tailnet policy" from the add-on's menu and answers a few spoken questions:

- what they want: control their own computers, or let helpers control other people's computers;
- for helpers: who the helpers are and whose computers they may control, picked from the people
  on their tailnet or typed as email addresses;
- whether the person at the controlled computer must accept each session.

The add-on then puts the matching policy rule on the clipboard and opens the Tailscale admin
console's policy editor in the browser. It tells the user exactly where to paste the rule and
how to save.

**Why this priority**: It works for every tailnet, whoever the admin is, without credentials.
It removes all hand-editing of policy text, and it is independently useful.

**Independent Test**: With no API token, run the command and choose "my own computers, no
prompt". Paste the clipboard into the policy editor's grants list and save. Then confirm that
feature 001 lists and connects to another of the user's computers.

**Acceptance Scenarios**:

1. **Given** the user chooses "control my own computers" and "don't ask", **When** they finish
   the questions, **Then** the clipboard holds one valid rule that lets the user's own
   computers control each other without a prompt, and the policy editor opens.
2. **Given** the user chooses "helpers control other people's computers", picks two helpers and
   one person, and chooses "ask each time", **When** they finish, **Then** the clipboard holds
   a rule that lets those helpers control that person's computers with a prompt.
3. **Given** the user also asks for offline computers to be shown, **When** they finish,
   **Then** the clipboard also holds the optional reverse rule.
4. **Given** the clipboard has been filled, **Then** the add-on speaks a short summary of the
   rule in plain words, for example "Mum's computers can be controlled by you and Dad, asking
   first", followed by the paste instructions.
5. **Given** the user wants to review the text, **Then** they can open the generated rule in a
   read-only text field and read it line by line before copying.

---

### User Story 2 - Apply the rule automatically as a tailnet admin (Priority: P2)

A tailnet admin chooses "Apply it for me" at the end of Story 1 and pastes an API access
token. The add-on:

1. reads the current tailnet policy;
2. says whether an equivalent rule already exists;
3. describes the change it will make and asks for confirmation;
4. has Tailscale check the new policy;
5. saves it.

The admin hears "Policy updated" and can start using Remote over Tailscale right away.

**Why this priority**: It saves the browser round-trip, which is the slowest part for a screen
reader user. It only helps admins and needs a credential, so it builds on Story 1.

**Independent Test**: On a test tailnet, generate an API access token and run the command
with "Apply it for me". Confirm the policy now contains the rule, that all existing comments and
other rules are unchanged, and that the token appears nowhere on disk or in the NVDA log.

**Acceptance Scenarios**:

1. **Given** a valid admin token and a policy without an NVDA Remote rule, **When** the admin
   confirms, **Then** the rule is added and every other part of the policy, including comments,
   ordering and formatting, is unchanged.
2. **Given** the policy already contains an equivalent rule, **Then** the add-on says so and
   makes no change.
3. **Given** someone else saved the policy between the add-on reading and saving it, **Then**
   the save is rejected, nothing is overwritten, and the add-on offers to start again from the
   new policy.
4. **Given** Tailscale's check rejects the new policy, **Then** nothing is saved, and the
   add-on reads out Tailscale's reason and offers the copy-paste path.
5. **Given** the token is invalid, expired or lacks permission to edit the policy, **Then** the
   add-on says so in plain words and offers the copy-paste path.
6. **Given** the tailnet policy is managed outside the admin console (for example GitOps) or
   editing is locked, **Then** the add-on explains that the policy is managed elsewhere and
   offers the copy-paste path, with the text to add to that source.
7. **Given** any outcome, **Then** the token is discarded when the command ends. It is never
   written to disk, the NVDA log, the clipboard or the NVDA configuration.

---

### User Story 3 - Help the user get an API token (Priority: P3)

When the admin chooses "Apply it for me" and has no token, the add-on explains in plain words
what a token is and why it is needed. It opens the admin console page where tokens are created
and suggests the shortest expiry. Then it waits for the user to paste the token.

**Why this priority**: It smooths Story 2, but an admin can find the token page using the help.

**Independent Test**: Choose "Apply it for me" and follow the spoken guidance to create a token
using only the keyboard and a screen reader. Paste it, and the flow continues.

**Acceptance Scenarios**:

1. **Given** the token prompt is shown, **When** the user chooses "How do I get a token?",
   **Then** the token page opens in the browser and the steps are read out.
2. **Given** the user pastes text that does not look like a token, **Then** the add-on says so
   before contacting Tailscale.

---

### Edge Cases

- The user is not on a tailnet, or Tailscale is not running: the command explains this, using
  the same guidance as feature 001. It still lets them generate a rule for an admin.
- The tailnet has only one user: the "helpers" option still works with typed email addresses.
- Tagged computers (no person owner): the user can choose tags as the computers to control.
- The Personal plan allows at most 3 groups: the generated rules list people directly and never
  create groups.
- The policy file has no `grants` section yet: the automatic path adds one without disturbing
  the rest.
- The policy uses legacy `acls` only: the grant is added alongside, since both work together.
- The policy contains rules that already give some of the access: the add-on adds only what is
  missing and says so.
- The network drops during save: the add-on reports that the result is unknown and offers to
  re-read the policy to check.
- The user cancels at any step: nothing is changed, and the token is discarded.

## Requirements *(mandatory)*

### Functional Requirements

**Guided rule (Story 1)**

- **FR-001**: The add-on MUST offer a "Set up tailnet policy" command in its menu. It has no
  input gesture: it is a rare setup task (user decision, 2026-12-07).
- **FR-002**: The command MUST ask the following, showing a question only when earlier answers
  make it relevant (for example, the helper questions appear only after choosing "helpers"):
  - who may control which computers ("my own computers" or "helpers and the people they help");
  - whether the controlled person must accept each session;
  - for helpers: the helpers and the people helped, chosen from tailnet members the add-on can
    see or typed as email addresses or tags;
  - optionally, whether offline computers should also be listed.
- **FR-003**: The add-on MUST generate rules that match feature 001's policy contract exactly:
  - the capability name;
  - `confirm` and `role` values;
  - network access to the gatekeeper port;
  - the optional reverse rule.
- **FR-004**: The add-on MUST copy the generated rules to the clipboard, open the admin console
  policy editor, and speak plain-language paste instructions.
- **FR-005**: The add-on MUST speak a plain-language summary of what the rules allow, and MUST
  let the user read the exact rule text in a read-only field.
- **FR-006**: Generated rules MUST NOT create or require groups, so they work on the free
  Personal plan's group limit.

**Automatic apply (Stories 2-3)**

- **FR-007**: The add-on MUST offer "Apply it for me" as an optional step after FR-004/FR-005,
  never as the only path.
- **FR-008**: The add-on MUST accept an API access token pasted by the user for the duration of
  the command only. The token MUST NOT be written to disk, logs, configuration or the clipboard,
  and MUST be discarded when the command ends, whatever the outcome.
- **FR-009**: Before saving, the add-on MUST read the current policy and detect equivalent
  existing rules (so it adds nothing twice). It MUST describe the change and get explicit
  confirmation.
- **FR-010**: The add-on MUST have Tailscale validate the new policy before saving. If
  validation fails, it MUST NOT save, and it MUST report Tailscale's reason.
- **FR-011**: Saving MUST preserve every byte of the existing policy outside the inserted rules,
  including comments, ordering and formatting.
- **FR-012**: Saving MUST fail safely if the policy changed since it was read, and MUST never
  overwrite someone else's change.
- **FR-013**: On invalid, expired or under-privileged tokens, on locked or externally managed
  policies, on network errors and on API errors, the add-on MUST explain the cause in plain
  words and offer the copy-paste path.
- **FR-014**: The add-on MUST contact only Tailscale's official API and admin console addresses
  for this feature.

**General**

- **FR-015**: All dialogs MUST be fully operable with the keyboard and announced by NVDA. All
  text MUST be translatable.
- **FR-016**: The command MUST be usable when Tailscale on this computer is not running (to
  prepare a rule for an admin). Member lists are then simply unavailable.

### Key Entities

- **Access plan**: the user's answers, meaning who controls which computers, whether to confirm,
  and whether to show offline computers.
- **Generated rule set**: the one or two policy rules derived from an access plan, plus their
  plain-language summary.
- **Policy snapshot**: the current policy text and its version marker, as read for automatic
  apply.
- **API token**: an admin credential held in memory only for one command run.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A first-time user can produce a correct rule and paste it into the policy editor,
  with speech only, in under 3 minutes.
- **SC-002**: A tailnet admin with a token can apply the rule in under 1 minute from opening the
  command.
- **SC-003**: In testing, 100% of automatic saves leave every existing comment and rule
  byte-identical.
- **SC-004**: In testing, 100% of concurrent-edit situations are detected and nothing is
  overwritten.
- **SC-005**: After the command ends, the token is not found in the NVDA log, the NVDA
  configuration, the clipboard or any file the add-on writes.
- **SC-006**: Every rule the add-on generates is accepted by Tailscale's own validation and
  makes the computers appear in feature 001's list.

## Assumptions

- Tailscale's admin API offers reading, validating and saving the policy file in its
  commented format, with a version marker that rejects concurrent saves. This must be verified
  against Tailscale's official documentation during planning. If any of it is missing, the
  affected part of Story 2 is reduced or dropped, and Story 1 always remains (Constitution III).
- The admin console offers a policy editor page and an API token page that can be opened by URL.
- Only users with policy-editing rights can use Story 2: the tailnet Owner, Admin or Network
  admin roles. An IT admin can create a token that cannot save the policy, and the add-on must
  explain that case. Others use Story 1 and send the rule to their admin.
- The add-on cannot tell whether the user is an admin before they supply a token.
- OAuth clients and other credential types are out of scope for v1. Only a pasted API access
  token is supported.
- Editing or removing existing NVDA Remote rules is out of scope. The command only adds rules.
