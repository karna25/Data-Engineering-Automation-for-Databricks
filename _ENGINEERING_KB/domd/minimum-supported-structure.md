---
id: domd.minimum-supported-structure
title: Minimum supported DOMD structure and the N = unresolved path
category: domd
audience: [intake-service, planning, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§3", "§4", "§10A", "§15 T3", "§15 T4", "§17", "C6"]
tags: [domd, object-inventory, source-inventory, mapping-sheet, N-unresolved, intake]
qa_retrievable: true
---

# Minimum supported DOMD structure and the `N = unresolved` path

## Purpose and applicability

Defines what a workbook must contain so the **unpaid deterministic intake** can count curated objects (`N`) without any model call. Used by the intake service, the Planning role and the user approving scope. Final sheet names, column names and accepted aliases are **set in Phase 0.2**; this page defines the concepts and discovery rules only.

## Definitions and authority

*Policy (IDEA v4.1 §10A, C6).* The minimum supported structure has three parts:

1. **Object inventory**: a sheet (or agreed equivalent marker) listing each curated object's **ID** (for example `O01`), **name**, **target table** and **declared grain**.
2. **Source inventory**: a sheet listing the source files/tables the workbook relies on.
3. **Mapping sheets**: one or more sheets whose rows can be tied to an object ID.

*Conflict noted.* IDEA §10A says each mapping **row** carries the object ID. The Phase 0.1 prompt also allows an object-inventory entry that **names the mapping sheet**. IDEA v4.1 wins: a row-level object-ID column is the policy. Sheet-level binding is recorded as a **proposed alternative** for design review (open question OQ-06 in [coverage](../../docs/knowledge-base-coverage.md#open-questions)).

## Decision rules

1. Locate the object inventory by alias discovery ([layout variants](layout-variants-and-alias-discovery.md)). If exactly one candidate sheet is found and it has readable ID, name, target-table and grain columns, count its distinct non-blank object IDs: that is `N`.
2. If no candidate, several conflicting candidates, or required columns cannot be read, report **`N = unresolved`**. Never fall back to counting source files, Bronze tables or mapping sheets (§10A: "Intake never guesses `N` from source-table counts").
3. When `N = unresolved`, the UI asks the user to confirm the object IDs and `N`. The confirmed list becomes the approved scope for the run.
4. Locate the source inventory. Compare it with uploaded files: report files declared but not uploaded, and uploaded but not declared. Missing declared files are intake findings, not model questions.
5. Tie each mapping row to an object ID. Rows with no resolvable ID are reported as unbound; they do not create new objects.
6. Record what intake found and what it could not resolve. Intake makes **no semantic decisions** (see [intake versus interpretation](intake-vs-interpretation-and-scope-reconciliation.md)).

## Synthetic examples

*Example (illustrative).* A fictional workbook has sheets `Objects`, `Sources`, `Map_Shipment`, `Map_DepotLoad`, `Lookups`. `Objects` lists `O01` and `O02` with grain text. Mapping rows carry `object_id`. Intake reports `N = 2`, three declared sources, all uploaded.

*Non-happy path.* The `Objects` sheet exists but its ID column is blank for one row whose name is "Depot daily load". Intake must report `N = unresolved` (it cannot tell if the unnamed row is a third object or a typo) and list the specific row. It must not report `N = 2`.

## Edge cases, failure conditions and escalation

| Situation | Intake result | Escalation |
| --- | --- | --- |
| No object inventory | `N = unresolved` | User confirms IDs before approval (T4) |
| Object inventory present, IDs duplicated | `N = unresolved`, duplicate listed | User confirms |
| Mapping rows reference an ID missing from the inventory | Reported as unbound rows | Planning clarification after approval |
| Source inventory missing | Intake finding; sources listed as "undeclared uploads" | User decides whether to continue; Planning may not invent sources |
| Workbook unreadable or password-protected | Intake failure; run stays before approval | User re-uploads |

## Provenance

IDEA v4.1 §10A step 2, §3 step 4, §4 (flexible interpretation within the minimum structure), §15 T3/T4, §17 (final sheet/column variations), change C6. Phase 0.1 prompt §2 and §3A.

## Related pages

- [Layout variants and alias discovery](layout-variants-and-alias-discovery.md)
- [DOMD terminology and object model](domd-terminology-and-object-model.md)
- [Approval envelope](../agent-policies/approval-envelope.md)
