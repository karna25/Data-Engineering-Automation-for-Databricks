---
id: domd.ambiguity-escalation-and-illustrative-schema
title: Ambiguity and missing-key escalation, with an illustrative mapping schema
category: domd
audience: [planning, development, qa, human-reviewer]
authority: illustrative example
spec_sections: ["§6", "§9", "§10A", "§10D", "§12D", "§15 T4"]
tags: [ambiguity, clarification, missing-key, REQUIRES_HUMAN_CLARIFICATION, mapping-schema, contract]
qa_retrievable: true
---

# Ambiguity and missing-key escalation, with an illustrative mapping schema

## Purpose and applicability

Tells Planning, Development and QA when to stop and ask instead of guessing, and shows an **illustrative** structured shape for a resolved object contract. The schema is a design aid for intake and the backend services; it is not a final data model and contains no real or proprietary mapping.

## Definitions and authority

- **Material ambiguity** *(Policy, Spec §10A step 5, §10D)*: a missing or contradictory fact without which the object cannot be built or tested correctly: unknown join key, grain, merge key, null behavior, winning record among duplicates, rounding rule, or a missing referenced tab.
- **`REQUIRES_HUMAN_CLARIFICATION`** *(Guidance)*: the marker placed on a contract element that needs a human answer. An object with any open marker on a required element cannot leave `awaiting_clarification`.
- *Policy (§12D):* a business ambiguity requires human clarification regardless of available budget.

## Decision rules

1. Ask, do not guess, when the answer would change rows, keys, values or grain.
2. Missing **merge/business key**: always clarify; never use "all columns" or a surrogate as the key (Spec §6 "if merge keys are ambiguous, pause").
3. Missing **grain**: clarify; the object cannot reach `contract_ready`.
4. Ambiguity on an optional, non-key, display-only field may proceed **only** if the DOMD gives a default; otherwise clarify.
5. One clarification request may group several questions for the same object. Each question cites the DOMD cell(s).
6. Answers are stored as **explicit authorized clarifications**, which rank above the KB in the [source precedence](../README.md#which-source-wins).

## Illustrative object-contract schema *(illustrative example)*

```yaml
object_id: O99                      # fictional
name: Fictional depot daily load
target_table: depot_daily_load
grain: [depot_id, load_date]        # one row per depot per day
business_key: [depot_id, load_date]
merge_strategy: merge               # merge | scoped_overwrite (see idempotent writes)
sources:
  - {source: depots,  bronze_table: depots,  role: driver}
  - {source: parcels, bronze_table: parcels, role: detail, cardinality: one_to_many}
fields:
  - target: depot_id
    type: string
    length: 8
    required: true
    unique: false                   # unique only together with load_date
    lineage: {bronze_table: depots, bronze_column: depot_code}
    transformation: {style: as_is, text: "Populate as-is", rule_id: O99-R01}
  - target: parcel_weight_total_kg
    type: decimal(12,3)
    required: true
    lineage: {bronze_table: parcels, bronze_column: weight_kg}
    transformation: {style: aggregate, text: "Sum parcel weight per depot per day", rule_id: O99-R04}
rules:
  - {rule_id: O99-R05, grain: source, text: "Parcel weight must be > 0 before aggregation", cell: "Rules!B7"}
clarifications:
  - {id: CL-1, element: fields.parcel_weight_total_kg, question: "Exclude cancelled parcels?", status: open}
```

## Synthetic example of a non-happy path

The fictional `O99` mapping says "one row per depot" on the object inventory but the rules tab aggregates "per depot per day". Planning records both cells, marks `grain` as `REQUIRES_HUMAN_CLARIFICATION`, sets the object to `awaiting_clarification`, and continues other objects that are not blocked.

## Edge cases, failure conditions and escalation

- User answer contradicts another DOMD cell: record the answer, note the contradiction in the contract, and show it in the final report.
- User does not answer: object stays `awaiting_clarification`; once no other progress is possible the run follows the [roll-up](../agent-policies/run-states-and-roll-up.md) (a clarification block counts as `blocked`).
- Clarification that changes object scope is a [scope change](intake-vs-interpretation-and-scope-reconciliation.md), not just a clarification.

## Provenance

Spec §6 (pause on ambiguous merge keys), §9 (flags genuinely missing semantics), §10A step 5, §10D (ambiguous specification), §12D, §15 T4. Schema is an illustrative example for design review.

## Related pages

- [Mapping field semantics](mapping-field-semantics.md)
- [Anti-patterns and clarification triggers](../transformation-rules/anti-patterns-and-clarification-triggers.md)
- [Failure classes](../agent-policies/failure-classes.md)
