---
id: qa-independence.sealing-and-assertion-immutability
title: Sealed QA revisions, immutable assertions and human-approved Development changes
category: qa-independence
audience: [qa, repair-qa, repair-development, backend-orchestrator, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§4A", "§9", "§10D", "§10E", "§11", "§15 T7", "§15 T12"]
tags: [sealed, immutable, assertion, no-weakening, human-approval, PASS-gaming]
qa_retrievable: true
---

# Sealed QA revisions, immutable assertions and human-approved Development changes

## Purpose and applicability

Prevents "gaming PASS". Used by all repair roles, the backend and reviewers.

## Definitions and authority

*Policy (IDEA §9, §10D, §11, T7):*
- QA artifacts and assertions are independently derived and saved as **immutable revisions** with content hashes.
- After sealing, execution/comparison may examine actual target results and errors.
- **QA assertion failures are not auto-repair candidates.** Never modify expected values to create PASS.
- Edits to Development **solely in response to a legitimate QA assertion failure** require **recorded human approval**.
- Actual technical code exceptions may get targeted repair, without changing QA semantics.

## Decision rules

1. Any change to a QA notebook creates a new revision; the old one stays.
2. A QA repair diff may change code mechanics (column reference, syntax, temp-view name) but not: expected values, thresholds, tolerances, rule IDs, assertion count (removing an assertion counts as weakening) or `pass/fail` logic. Reviewers check the diff against this list.
3. After `qa_failed`, the only paths are: human decides (accept finding, reject object, approve a Development change, or clarify the contract). Each decision is recorded with approver and time.
4. A human-approved Development change produces a new Development revision, a full rescan, a rerun of Development, then a rerun of the **unchanged sealed QA revision**.
5. If the human decides the QA expectation itself was wrong (contract misread), that is a **contract clarification**: a new QA generation from a new manifest, not an edit of the old expected values.

## Synthetic examples

*Example (illustrative).* QA r1 asserts totals with zero tolerance; it fails by 0.01 on 3 keys. The human finds the DOMD says "round per line"; Development summed then rounded. Human approves a Development change; Development r2 runs; QA r1 reruns unchanged and passes.

*Non-happy path.* A repair proposal changes QA r1's tolerance to 0.01. Rejected: weakening an assertion. The object remains `qa_failed` pending human decision.

## Edge cases, failure conditions and escalation

- QA `error` caused by a wrong expectation formula (code bug that is also semantics): treat as semantics; human review, not silent repair.
- Disagreement between human reviewers: the run report shows both; signoff stays `pending`.

## Provenance

IDEA v4.1 §4A item 7 (immutable revisions), §9 (Repair role), §10D (repair boundaries), §10E, §11, §15 T7 and T12.

## Related pages

- [QA outcome classification](../quality-and-testing/qa-outcome-classification.md)
- [Repair policy](../agent-policies/repair-policy.md)
- [Human signoff](../agent-policies/human-signoff.md)
