---
id: agent-policies.repair-policy
title: Repair policy — bounds, revisions and isolation
category: agent-policies
audience: [repair-development, repair-qa, backend-orchestrator, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§9", "§10D", "§10E", "§15 T6", "§17", "C11"]
tags: [repair, bound, two-rounds, diff, immutable-revision, targeted-patch, no-regeneration]
qa_retrievable: true
---

# Repair policy — bounds, revisions and isolation

## Purpose and applicability

Rules for the Repair role (Development repair and QA repair). Also used by the backend that enforces bounds.

## Definitions and authority

*Policy (IDEA §10D, §9, C11):*
- Default **at most two** targeted repair rounds per failing notebook (configurable downward, never unbounded). A security-scan repair counts as one. Final bound is a §17 design-review item (proposal: two).
- Each patch: new immutable revision, before/after **diff**, reason, content hash, new job run ID.
- **No wholesale regeneration** as a normal repair method.
- Never weaken assertions or modify expected QA values; never modify Development merely to obtain PASS without recorded human approval.
- Repair context isolated by notebook type ([repair isolation](../qa-independence/repair-isolation.md)).

## Decision rules

1. Only eligible classes: code exception (Dev or QA) or first scan rejection ([failure classes](failure-classes.md)).
2. Patch the smallest region that explains the error; keep everything else byte-identical.
3. The patch passes the static gate before rerun.
4. Count rounds per notebook, not per object: an object may use up to two Dev rounds and two QA rounds.
5. If the bound is reached, the notebook's object stays at its failure state (terminal) and goes to human review.
6. Check caps before patching ([compute cap policy](compute-cap-policy.md)).

## Synthetic examples

*Example (illustrative).* Dev r1 fails `UNRESOLVED_COLUMN weight_kgs`. Repair r2 changes one identifier; diff is one line; rescanned; rerun succeeds. Rounds used: 1/2.

*Non-happy path.* After two failed rounds the Repair role proposes rewriting the notebook from scratch. Refused: bound reached and wholesale regeneration is not a normal repair. Object terminal at `dev_failed`; human review.

## Edge cases, failure conditions and escalation

- Patch introduces a new failure of a different type: that is still a round; classify the new failure afresh.
- Human-approved Development change after `qa_failed`: not counted as an automatic repair round (proposal; confirm at design review), but recorded with approver.

## Provenance

IDEA v4.1 §9 (Repair role), §10D (repair boundaries), §10E (repair loops), §15 T6, §17 (final repair bound), change C11.

## Related pages

- [Repair isolation](../qa-independence/repair-isolation.md)
- [Sealing and assertion immutability](../qa-independence/sealing-and-assertion-immutability.md)
- [Object states](object-states.md)
