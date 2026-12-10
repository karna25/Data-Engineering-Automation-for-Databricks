---
id: domd.terminology-and-object-model
title: DOMD terminology and the object model
category: domd
audience: [intake-service, planning, development, qa, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§1", "§3", "§6", "§10A", "C6", "C14"]
tags: [domd, curated-object, source-table, object-count, N, scope]
qa_retrievable: true
---

# DOMD terminology and the object model

## Purpose and applicability

Gives every role one vocabulary for reading a Data Object Mapping Document (DOMD). Used by the deterministic intake service, the Planning role, the Development and QA generation roles, and the human reviewer who approves scope. It answers one recurring question: *what is an object, and how does it differ from a source table?*

## Definitions and authority

- **DOMD** *(Policy, IDEA v4.1 §1)*: one Excel workbook that describes how source data becomes curated data objects: inventories, field-level mappings, joins, filters, transformations, grain and business rules.
- **Curated object** *(Policy, §1, §6)*: a logical target data set with one declared grain (for example "one row per shipment"). It becomes one curated Delta table in the run's curated schema, one Development notebook and one QA notebook.
- **Source file / source table** *(Policy, §6)*: an uploaded CSV, ingested raw into one Bronze table. **A source table is not a curated object.** One object may read many source tables; one source table may feed many objects.
- **`N`** *(Policy, §1, §10A)*: the number of curated objects in scope for a run. Discovered deterministically from the object inventory, or `unresolved` and then confirmed by the user.
- **Acceptance scope** *(Policy, §1)*: formal POC acceptance is `N = 2` (O01 at one row per `encounter_id`, O02 at one row per `claim_id`). `N ≠ 2` is `outside_poc_scope` for a normal run. `N = 1` is allowed only as an explicitly approved development slice. Larger runs need separate authorization and do not count as acceptance.
- **Flagship source model** *(Policy, §6, C14)*: four fictional source tables (`patients`, `encounters`, `claims`, `claim_lines`) feeding the two objects. Mappings, keys, sample values and counts are **finalized in Phase 0.2**, not here.

## Decision rules

1. Count objects only from the object inventory (see [minimum supported structure](minimum-supported-structure.md)). Never infer `N` from the number of source files, mapping sheets or Bronze tables.
2. If the count is `N = 2`, intake shows the flagship boundary. If `N ≠ 2`, intake labels the run `outside_poc_scope` and a normal run is blocked until the user gives a separate authorization (or an approved `N = 1` slice).
3. If Claude's later interpretation yields a different object list, the run returns to `awaiting_approval` ([scope reconciliation](intake-vs-interpretation-and-scope-reconciliation.md)).
4. Treat each object independently for contracts, notebooks, QA and signoff; a failure in one object must not hide another ([independent object progress](../agent-policies/independent-object-progress.md)).

## Synthetic examples

*Example (illustrative, not a Phase 0.2 contract).* A fictional parcel-delivery workbook lists three source files (`depots.csv`, `shipments.csv`, `parcels.csv`) and two objects: `O01 Shipment summary` (one row per `shipment_id`) and `O02 Depot daily load` (one row per `depot_id` + `load_date`). `N = 2` even though there are three source files.

*Non-happy path.* The same workbook without an object inventory but with four mapping sheets. Intake must report `N = unresolved`, not `N = 4`, and ask the user to confirm the object IDs.

## Edge cases, failure conditions and escalation

| Situation | Correct handling |
| --- | --- |
| Two mapping sheets describe the same object ID | One object; flag possible duplication for Planning to reconcile |
| An inventory row names an object with no mapping rows | Intake reports the gap; Planning raises a clarification; object cannot reach `contract_ready` |
| A source file is listed but used by no object | Report as unused input; not an error by itself |
| `N = 3` | `outside_poc_scope`; normal run blocked until separate authorization |

## Provenance

IDEA v4.1 §1 (acceptance scope), §3 step 4, §6 (flagship fixture, "a source table is not a curated object"), §10A (minimum structure), change IDs C6 and C14.

## Related pages

- [Minimum supported DOMD structure](minimum-supported-structure.md)
- [Intake versus interpretation and scope reconciliation](intake-vs-interpretation-and-scope-reconciliation.md)
- [Glossary: data and DOMD terms](../glossary/data-and-domd-terms.md)
