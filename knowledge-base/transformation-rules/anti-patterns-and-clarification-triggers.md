---
id: transformation-rules.anti-patterns-and-clarification-triggers
title: Anti-patterns and human-clarification triggers
category: transformation-rules
audience: [planning, development, qa, repair-development, repair-qa, human-reviewer]
authority: spec policy
spec_sections: ["§4A", "§6", "§10A", "§10D", "§11", "C1"]
tags: [anti-pattern, dropDuplicates, null-fill, scala, %run, clarification, hard-coded]
qa_retrievable: true
---

# Anti-patterns and human-clarification triggers

## Purpose and applicability

A checklist of patterns observed in real-world notebooks that this project **does not adopt**, and of situations that always need a human answer. Used by all generation and repair roles and by reviewers.

## Definitions and authority

*Policy (the adaptation table in [reference patterns](../../docs/design/reference-patterns.md); spec where cited):*

| Observed pattern | Decision |
| --- | --- |
| Scala notebooks | **PySpark only** |
| Shared `%run` utility library | Generated notebooks are **self-contained**; `%run` / `dbutils.notebook.run` outside the allowlist is rejected by the static gate (Spec §4A item 5) |
| Widgets/parameters | Allowed; values supplied as job parameters by the backend, never typed secrets |
| Silent `dropDuplicates` on the key | **Anti-pattern.** Needs an explicit DOMD winner rule or `REQUIRES_HUMAN_CLARIFICATION` |
| Blanket null fill | **Anti-pattern** unless the DOMD states the default per column |
| QA injects test data and runs the target notebook | **Not adopted** (spec change C1). QA is read-only against real output |
| HTML test report | JSON evidence file (optional HTML) plus exit-value summary (spec change C4) |
| `MERGE` on configured key | Adopted; key from the approved object contract |

*Further anti-patterns (Guidance, from Spec §6, §11):* hard-coding fixture-specific values or answers into code; treating a source table as an object; deferring source-grain rules to target grain; using floating point for money; truncating values to fit declared lengths; a "generator template" that produces the same code regardless of the contract.

## Clarification triggers (always ask)

1. Grain or business/merge key missing or contradictory.
2. Duplicate keys with no winner rule.
3. Join type or join key unknown where it changes rows.
4. One-to-many attribute table with no filter/reduction rule.
5. Null/blank/default behavior unknown for a required or key field.
6. Rounding mode/point unknown where results differ.
7. Referenced tab, lookup or source missing.
8. Rule grain (source versus target) unclear.

## Decision rules

1. Before sealing a Development or QA revision, check it against this list.
2. If a trigger applies, the object goes to `awaiting_clarification`; do not continue with a guess.
3. If an anti-pattern appears in a revision, the static gate or reviewer rejects it, or it surfaces as a QA failure; it is never accepted silently.

## Synthetic examples

*Example (illustrative).* A fictional Development draft contains `df.dropDuplicates(["shipment_id"])` with a comment "remove dupes". The contract has no winner rule, so the draft violates policy; Planning should have raised trigger 2.

*Non-happy path.* A repair proposal for a QA uniqueness failure adds `dropDuplicates` to Development to "fix" it. Forbidden twice: QA assertion failures are not repair candidates, and silent de-duplication is an anti-pattern ([sealing and assertion immutability](../qa-independence/sealing-and-assertion-immutability.md)).

## Edge cases, failure conditions and escalation

- An anti-pattern explicitly required by the DOMD (for example "keep first row by file order"): allowed as a documented rule with its rule ID; the reviewer sees it.
- Clarification answered but it reintroduces an anti-pattern: record the decision and show it in the report.

## Provenance

[reference patterns](../../docs/design/reference-patterns.md) (adaptation table); Spec §4A item 5, §6 (pause on ambiguous merge keys; no fixture-specific code), §10A step 5, §10D, §11, change C1.

## Related pages

- [Ambiguity escalation](../domd/ambiguity-escalation-and-illustrative-schema.md)
- [Static pre-import gate](../notebook-security/static-pre-import-gate.md)
- [Repair policy](../agent-policies/repair-policy.md)
