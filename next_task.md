# Next task

Hand-off file between the operator and the AI agent. Only the **current** task lives here. After the task is executed, the agent clears the task sections and leaves this template ready for the next one.

---

## How to use this file

1. **Write** — The operator fills in **Task** (and optional sections below it). Incomplete drafts are fine.
2. **Review** — The operator asks the agent to review this file. The agent:
   - Rewrites the task so another agent can execute it without extra context.
   - Puts questions and missing decisions in **Clarifications**.
   - Lists edits in **Review notes**.
   - Changes **only this file** during review. No other project files.
3. **Revise** — The operator answers clarifications, edits the task, and may request another review pass.
4. **Execute** — When the operator is satisfied, they explicitly ask the agent to execute the task. The agent then:
   - Follows `readme.md` (vision and constraints) and approved requirements/design.
   - Updates project documentation when the work changes scope, contracts, or behavior.
   - Clears **Task** through **Review notes** and sets status back to `empty`.

Do not treat a filled task as authorization to implement until the operator asks to execute.

---

## Status

`empty`

Allowed values:

| Status | Meaning |
| --- | --- |
| `empty` | No task. Operator may fill **Task**. |
| `draft` | Operator has written a task; not yet reviewed (or review in progress). |
| `needs_clarification` | Agent reviewed; operator still needs to answer **Clarifications**. |
| `ready` | Operator accepts the reviewed task; waiting for an explicit execute request. |
| `in_progress` | Agent is executing (set at the start of execution). |

---

## Task

_Operator: describe the task here._

### Constraints

- Respect Phase 1 unless this task explicitly changes approved requirements.
- Prefer simple solutions. Do not expand scope.

### Work to perform

_None._

### Deliverables

| Artifact | Action (create / update / none) | Notes |
| --- | --- | --- |

Typical artifacts: `README.md`, `requirements.md`, design docs, code, tests, config examples.

---

## Clarifications

_Agent only, during review. Questions the operator must answer before the task is `ready`. Remove or strike items the operator has answered; fold answers into **Task**._

_None._

---

## Review notes

_Agent only, during review. Short list of what changed in this file so the operator can scan quickly. Clear on execute with the rest of the task._

_None._
