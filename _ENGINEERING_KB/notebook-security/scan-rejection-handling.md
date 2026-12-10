---
id: notebook-security.scan-rejection-handling
title: Security-scan rejection handling
category: notebook-security
audience: [backend-orchestrator, repair-development, repair-qa, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§4A", "§10D", "§10E", "§15 T12", "C5"]
tags: [scan-rejection, scan_rejected, targeted-repair, terminal, human-review]
qa_retrievable: true
---

# Security-scan rejection handling

## Purpose and applicability

What happens when the static gate rejects a revision. Used by the backend run manager and the repair roles.

## Definitions and authority

*Policy (IDEA §10D, §10E, C5):*
- The rejected revision and the reason are preserved.
- **At most one** targeted repair, within the same repair bound (it counts as one of the notebook's repair rounds). The patch must remove the flagged construct.
- A **second rejection is terminal** (`scan_rejected`) and goes to human review.
- Object path: `scanning → scan_rejected → repairing → scanning` (once).

## Decision rules

1. Repair input: the rejected revision, the scanner findings (rule IDs, lines), and the context allowed for that notebook type ([repair isolation](../qa-independence/repair-isolation.md)).
2. The patch must be minimal and must not change business logic or (for QA) assertion semantics.
3. The repaired revision is a new immutable revision with a diff and hash, then rescanned.
4. If the scan repair would push the notebook over its repair bound, the object goes to `scan_rejected` without a repair.
5. Scan rejection does not consume a job submission (no job runs).

## Synthetic examples

*Example (illustrative).* Development r1 contains `import requests` (unused). Rejection rule `NET-01`. Repair removes the import → r2 passes the scan. Repair rounds used: 1 of 2.

*Non-happy path.* r2 now contains `%pip install` added "to fix a missing package". Second rejection → `scan_rejected`, terminal, human review. No third attempt.

## Edge cases, failure conditions and escalation

- False positive: still counts; the human reviewer may approve a scanner rule change (a privileged change → re-approval), not the agent.
- Rejection of a QA notebook: the Development notebook may still run; QA cannot run, so the object cannot reach `qa_passed`.

## Provenance

IDEA v4.1 §4A item 5 (retain reason and rejected revision), §10D (security-scan row and repair boundaries), §10E (state path), §15 T12, change C5.

## Related pages

- [Static pre-import gate](static-pre-import-gate.md)
- [Repair policy](../agent-policies/repair-policy.md)
- [Object states](../agent-policies/object-states.md)
