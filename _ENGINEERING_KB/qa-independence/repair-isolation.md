---
id: qa-independence.repair-isolation
title: Repair-context isolation by notebook type
category: qa-independence
audience: [repair-development, repair-qa, backend-orchestrator, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§9", "§10D", "§15 T13", "C11"]
tags: [repair, isolation, qa-repair, development-repair, context]
qa_retrievable: true
---

# Repair-context isolation by notebook type

## Purpose and applicability

Keeps Development and QA independent during repairs, not only at first generation. Enforced by the backend when it builds repair context; used by both repair roles.

## Definitions and authority

*Policy (IDEA §9 Repair role, C11):*
- **QA-notebook repair** sees only: the QA notebook revision, its error, and the stored QA input envelope. **Never Development code.**
- **Development-notebook repair** sees only: the Development notebook revision, its error, and the object contract. **Never QA code or QA expectations.**

## Decision rules

1. Build repair context from typed artifacts, with a manifest (QA repair) or a context record (Development repair) stored before the call.
2. Errors passed to repair are the job's error trace and bounded logs of **that** notebook only.
3. Development repair must not see QA evidence values (they contain QA expectations). It may see that QA failed only in the human-approved path below.
4. When a human approves a Development change in response to a legitimate QA failure, the human's written instruction is the input, not the QA notebook; the approval is recorded ([sealing and immutability](sealing-and-assertion-immutability.md)).

## Synthetic examples

*Example (illustrative).* Development job fails with `UNRESOLVED_COLUMN weight_kgs`. Development repair receives the Development notebook revision r1, the trace and the contract; produces r2 with one changed line and a diff.

*Non-happy path.* The repair context builder attaches the QA evidence file "to help". It contains QA expected values; the context check rejects it and the repair call is not made.

## Edge cases, failure conditions and escalation

- An error trace that prints rows from the curated table: allowed (it is Development's own output), bounded in size.
- Both notebooks failing at once: two separate, isolated repair contexts.

## Provenance

IDEA v4.1 §9 (Repair role, C11), §10D (repair boundaries), §15 T13, change C11.

## Related pages

- [Repair policy](../agent-policies/repair-policy.md)
- [QA input manifest](qa-input-manifest.md)
- [QA design input boundary](qa-design-input-boundary.md)
