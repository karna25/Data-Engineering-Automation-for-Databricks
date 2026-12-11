---
id: domd.intake-vs-interpretation
title: Unpaid technical intake versus Claude interpretation, and scope reconciliation
category: domd
audience: [intake-service, planning, backend-orchestrator, human-reviewer]
authority: spec policy
spec_sections: ["§3", "§10A", "§12D", "§15 T3", "§15 T9", "C6"]
tags: [intake, unpaid, semantic-interpretation, scope-reconciliation, awaiting_approval, re-approval]
qa_retrievable: false
---

# Unpaid technical intake versus Claude interpretation, and scope reconciliation

## Purpose and applicability

Separates two very different activities that both "read the DOMD", and defines what happens when they disagree. Used by the intake service, the Planning role, the backend run manager and the approving user. QA does not need this page; it receives an already approved contract.

## Definitions and authority

| | **Unpaid technical intake** *(Policy §10A step 1)* | **Post-approval semantic interpretation** *(Policy §10A step 5)* |
| --- | --- | --- |
| Who | Deterministic Python/OpenPyXL/CSV code | Claude, Planning role |
| When | Before any approval or paid call | Only after the single run approval |
| Does | File integrity, sheet inventory, candidate objects and `N`, declared versus uploaded files, declared columns, obvious missing assets | Joins, grains, transformations, business rules, QA obligations |
| Does not | Decide meaning; resolve ambiguity; guess `N` | Invent missing rules; start Databricks work on a changed scope |
| Output | Intake report with explicit `unresolved` labels | Per-object contracts, clarifications, object list |

**Scope reconciliation** *(Policy §10A step 6, C6)*: if Claude's interpretation finds a different set of objects from the approved list (a different `N`, different object IDs, or a materially different source dependency for an object), the run moves to `awaiting_approval` with the difference shown. No Databricks work starts until the user approves the new scope or ends the run. Model spend already used stays recorded against the run.

## Decision rules

1. Intake may label, count and compare. It may not interpret prose. A value it cannot classify is reported `unresolved`.
2. The approval screen shows intake facts as facts and unresolved items as unresolved ([approval envelope](../agent-policies/approval-envelope.md)).
3. After approval, Planning compares its object list to the approved list on three axes: count, IDs, and per-object source dependencies.
4. Any difference on those axes → run state `awaiting_approval`, difference shown, Databricks work held. Wording differences in names are not scope changes; record them.
5. "Materially different source dependency" means an object needs a source table not in its approved dependency list, or no longer needs one that was approved. Changed join conditions alone are a contract detail, not a scope change, unless they add a source.

## Synthetic examples

*Example (illustrative).* Intake counts `O01`, `O02`. Planning confirms both and finds `O02` uses `parcels` and `depots`, as approved. No reconciliation needed.

*Non-happy path.* Planning finds that `O02`'s rule tab also reads `vehicles.csv`, which intake did not associate with `O02`. That is a material dependency change: run → `awaiting_approval`, difference displayed, planning spend recorded, no provisioning until the user re-approves.

## Edge cases, failure conditions and escalation

- User confirmed `N` manually (`unresolved` path) and Claude finds an extra object: same reconciliation rule.
- Claude finds fewer objects (one object's mapping is empty): scope change; the user may approve the reduced scope, which may make the run `outside_poc_scope` (`N = 1` needs explicit slice approval).
- Re-approval budget: earlier planning spend counts against the same per-run model budget ([model budget](../agent-policies/model-budget-and-pre-call-check.md)).

## Provenance

Spec §3 step 4–5, §10A steps 1, 5, 6, §12D, §15 T3 and T9, change C6.

## Related pages

- [Minimum supported structure](minimum-supported-structure.md)
- [Approval envelope](../agent-policies/approval-envelope.md)
- [Run states and roll-up](../agent-policies/run-states-and-roll-up.md)
