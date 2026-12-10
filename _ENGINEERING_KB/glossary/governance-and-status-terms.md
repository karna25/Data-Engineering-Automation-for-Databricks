---
id: glossary.governance-and-status-terms
title: "Glossary: governance, budget and status terms"
category: glossary
audience: [all-roles]
authority: IDEA v4.1 policy
idea_sections: ["§7", "§10A", "§10E", "§10F", "§11", "§12", "C5", "C6", "C12"]
tags: [glossary, approval-envelope, scope-reconciliation, sqlite-ledger, checkpoint, roll-up, cancellation_pending, technical-pass, signoff, qa_failed, qa_error, partial_success]
qa_retrievable: true
---

# Glossary: governance, budget and status terms

## Purpose and applicability

Definitions for approvals, ledgers and statuses. For every role.

## Definitions and authority

| Term | Definition | Full rule |
| --- | --- | --- |
| **Approval envelope** | The single bounded run approval: object scope, `N`, schemas, identities, compute, job/time caps and the $5 model cap | [Approval envelope](../agent-policies/approval-envelope.md) |
| **Scope reconciliation** | Comparing Claude's object list with the approved list; any difference sends the run to `awaiting_approval` | [Scope reconciliation](../domd/intake-vs-interpretation-and-scope-reconciliation.md) |
| **SQLite factual ledger** | Authoritative local record of authorizations, jobs, hashes, spend, states, manifests and signoff | [State ownership](../agent-policies/state-ownership-and-reconciliation.md) |
| **LangGraph checkpoint** | Saved workflow position only; never a factual ledger | [State ownership](../agent-policies/state-ownership-and-reconciliation.md) |
| **QA assertion failure (`qa_failed`)** | QA ran correctly and an assertion reported a real failure; preserved, never auto-repaired | [QA outcomes](../quality-and-testing/qa-outcome-classification.md) |
| **QA code error (`qa_error`)** | QA notebook technical exception or missing/invalid/hash-mismatched evidence; repairable within bound | [QA outcomes](../quality-and-testing/qa-outcome-classification.md) |
| **Evidence** | Observed, recorded facts: job states, exit values, hash-verified QA evidence files, ledger rows | [Platform target](../databricks-operations/platform-target-and-fact-classes.md) |
| **Run-status roll-up** | Ordered rules deriving a terminal run status from object states | [Run states](../agent-policies/run-states-and-roll-up.md) |
| **Partial success** | Run status when at least one object is `qa_passed` and at least one is not | [Run states](../agent-policies/run-states-and-roll-up.md) |
| **Cancellation pending** | Run state after cancel requests are sent and before Databricks confirms termination | [Cancellation](../databricks-operations/cancellation-propagation.md) |
| **Budget exhausted** | Terminal state when any approved model, job-count or elapsed-time cap stops work | [Compute cap policy](../agent-policies/compute-cap-policy.md) |
| **Technical PASS** | `qa_passed` plus successful execution; consistent with the approved contract, not proof of business correctness | [Known limits](../qa-independence/known-independence-limits.md) |
| **Human signoff** | Per-object `pending/accepted/rejected` business decision by a person; never inferred | [Human signoff](../agent-policies/human-signoff.md) |
| **Failure class** | The category that decides the allowed response to a failure | [Failure classes](../agent-policies/failure-classes.md) |

## Decision rules

1. Reports keep three statuses apart: execution, QA, signoff (§10F).
2. "Passed" without qualifier means technical PASS; never write "approved" for it.

## Synthetic examples

*Example (illustrative).* "Run `partial_success`; O-a technical PASS, signoff pending; O-b `qa_failed`, signoff pending." *Non-happy path:* "Run successful and approved" when signoff is pending is false and not allowed.

## Edge cases, failure conditions and escalation

- State-name contradictions are tracked as OQ-01 and OQ-12 in [coverage](../../docs/knowledge-base-coverage.md#open-questions).

## Provenance

IDEA v4.1 §7, §10A, §10E, §10F, §11, §12, changes C5, C6, C12.

## Related pages

- [Data and DOMD terms](data-and-domd-terms.md)
- [Execution, identity and security terms](execution-identity-and-security-terms.md)
