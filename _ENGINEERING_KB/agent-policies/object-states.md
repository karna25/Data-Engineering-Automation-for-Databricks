---
id: agent-policies.object-states
title: Per-object states and transitions
category: agent-policies
audience: [planning, backend-orchestrator, reporting, human-reviewer, qa, repair-development, repair-qa]
authority: IDEA v4.1 policy
idea_sections: ["§10C", "§10E", "§15 T8", "C5"]
tags: [object-state, state-machine, transitions, terminal, qa_passed, qa_failed, dev_failed]
qa_retrievable: true
---

# Per-object states and transitions

## Purpose and applicability

The truthful state vocabulary for one curated object. For the backend (state machine), Reporting, reviewers and every role that reads object status.

## Definitions and authority

*Policy (IDEA §10E, C5).* States: `pending`, `contract_ready`, `awaiting_clarification`, `dev_generated`, `qa_generated`, `scanning`, `scan_rejected`, `dev_running`, `dev_failed`, `repairing`, `dev_succeeded`, `qa_running`, `qa_error`, `qa_repairing`, `qa_passed`, `qa_failed`, `awaiting_human_decision`, plus `blocked`, `skipped`, `cancelled`, `budget_exhausted`.

Transitions as written in IDEA v4.1:

```
pending
 → contract_ready                         (approved object contract resolved)
 → awaiting_clarification ⇄ contract_ready (material ambiguity)
 → dev_generated, qa_generated            (both artifacts sealed; QA manifest stored)
 → scanning
     → scan_rejected → repairing → scanning          (once; second rejection is terminal)
 → dev_running
     → dev_failed → repairing → scanning → dev_running   (code exception, ≤ repair bound)
 → dev_succeeded
 → qa_running
     → qa_error → qa_repairing → scanning → qa_running   (QA code exception, ≤ repair bound)
 → qa_passed | qa_failed
 qa_failed → awaiting_human_decision      (optional diagnosis; never auto-repaired)
```

**Terminal object states (IDEA):** `qa_passed`, `qa_failed`, `dev_failed` / `qa_error` / `scan_rejected` once the repair bound is used up, `blocked`, `skipped`, `cancelled`, `budget_exhausted`.

## Decision rules

1. Record every transition with timestamp, reason and references (artifact hashes, job IDs, evidence).
2. QA never **runs** before `dev_succeeded`; artifacts may be generated in parallel.
3. A blocked prerequisite produces `blocked`/`skipped` with a reason, never a pass.
4. States are derived from observed facts in SQLite, never from model text.

## Known contradictions (recorded, not resolved — OQ-01)

- `qa_failed` is listed as **terminal**, yet it transitions to `awaiting_human_decision`. Is `awaiting_human_decision` terminal? What states can follow a human decision (for example a human-approved Development change re-entering `repairing`)?
- `dev_failed`, `qa_error` and `scan_rejected` are both **transient** (repair loops) and **terminal** (bound exhausted) under the same name. A reader cannot tell from the name alone whether more work will happen.
- `scanning` covers Development and QA artifacts; when only one is rejected, the other's state is not specified.
- How `awaiting_human_decision` at object level interacts with the run roll-up ("once no object can make further progress") is not specified (OQ-12).

Until design review decides, this KB **reports** the state with a separate `repair_rounds_remaining` and `is_terminal` flag (proposal for the ledger), instead of inventing new state names.

## Synthetic examples

*Example (illustrative).* `O99`: pending → contract_ready → dev_generated, qa_generated → scanning → dev_running → dev_succeeded → qa_running → qa_passed.

*Non-happy path.* `O98`: … → dev_running → dev_failed (round 1) → repairing → scanning → dev_running → dev_failed (round 2) → repairing → scanning → dev_running → dev_failed, rounds remaining 0 → terminal `dev_failed`; QA `skipped` (prerequisite missing).

## Edge cases, failure conditions and escalation

- Cancellation mid-job: object → `cancelled` once its job is confirmed terminal.
- Cap reached mid-object: `budget_exhausted`.

## Provenance

IDEA v4.1 §10C (prerequisites), §10E (state diagram and terminal list), §15 T8, change C5. Contradictions from the earlier v4.1 review (OQ-01, OQ-12).

## Related pages

- [Run states and roll-up](run-states-and-roll-up.md)
- [Repair policy](repair-policy.md)
- [QA outcome classification](../quality-and-testing/qa-outcome-classification.md)
