---
id: agent-policies.failure-classes
title: Failure classes and allowed responses
category: agent-policies
audience: [planning, repair-development, repair-qa, backend-orchestrator, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§10D", "§12D", "§15 T6", "§15 T7", "§15 T12", "C5", "C6"]
tags: [failure-class, infrastructure, permission, scan-rejection, code-exception, assertion-failure, ambiguity, scope-change, budget]
qa_retrievable: true
---

# Failure classes and allowed responses

## Purpose and applicability

Classify **before** deciding on any repair. For every role that reacts to a failure, and for Reporting.

## Definitions and authority

*Policy (IDEA §10D):*

| Class | Example | Allowed response |
| --- | --- | --- |
| **Infrastructure / permission** | Compute unavailable, auth failure, network outage, insufficient UC grant | Bounded retry only if safe and authorized (counts toward job cap); otherwise `blocked`/`failed`. **No AI code repair** |
| **Security-scan rejection** | Forbidden pattern, unparseable code | Keep revision and reason; **at most one** targeted repair (counts as a repair round); second rejection terminal → human review |
| **Development or QA code exception** | Syntax/runtime failure, unresolved column, bad join expression | **Eligible** for targeted repair of that notebook: new immutable revision, rescan, rerun within limits |
| **QA assertion / data / business-rule failure** | Expected-vs-actual mismatch, missing record, duplicate key, wrong reconciliation | **Preserve FAIL**; no automatic repair or assertion weakening; optional diagnosis; human decision |
| **Ambiguous specification** | Unknown join, grain, null behavior | Clarify; never invent |
| **Scope change** | Claude's object list differs from approved | `awaiting_approval`; no Databricks work until re-approved |
| **Budget / scope / approval exhausted** | Model budget, job or time cap reached; unapproved action | Stop chargeable activity, preserve evidence, wait for authorization or end truthfully |

## Decision rules

1. Classify from **observed** evidence (Databricks state, error type, scanner output, evidence file), not from model narrative.
2. Permission errors look like code errors sometimes (for example a table-not-found because of a missing grant). When an error could be either, check grants/infrastructure first; do not spend a repair round on a permission problem.
3. One failure, one class. If evidence supports two, choose the more conservative (no-repair) class and record why.
4. Record class, evidence references and chosen response in the decision log.

## Synthetic examples

*Example (illustrative).* `PERMISSION_DENIED: User does not have SELECT on table run_r7k2_bronze.parcels` → infrastructure/permission → `blocked`, no repair.

*Non-happy path.* Same error, but the Repair role proposes changing the table name in code. Refused: wrong class. A repair would burn a round and could point code at a different, unauthorized table.

## Edge cases, failure conditions and escalation

- Timeout: classify as infrastructure if the platform was slow/unavailable, code if the notebook looped; distinguishing them is OQ-11.
- Evidence missing after success: `qa_error` (code class for QA), per [QA outcome classification](../quality-and-testing/qa-outcome-classification.md).

## Provenance

IDEA v4.1 §10D (table and repair boundaries), §12D, §15 T6, T7, T12, changes C5 and C6.

## Related pages

- [Repair policy](repair-policy.md)
- [QA outcome classification](../quality-and-testing/qa-outcome-classification.md)
- [Scan rejection handling](../notebook-security/scan-rejection-handling.md)
