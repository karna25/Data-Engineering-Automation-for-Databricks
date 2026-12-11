---
id: agent-policies.approval-envelope
title: Approval envelope — unpaid intake, one bounded approval, re-approval triggers
category: agent-policies
audience: [planning, backend-orchestrator, intake-service, human-reviewer]
authority: spec policy
spec_sections: ["§3", "§10A", "§12D", "§15 T3", "§15 T9", "C6"]
tags: [approval, envelope, unpaid-intake, re-approval, scope-change, paid-calls]
qa_retrievable: false
---

# Approval envelope — unpaid intake, one bounded approval, re-approval triggers

## Purpose and applicability

Operating policy (for future LangGraph roles and typed tools; not built in this phase) on when paid or privileged work may start. For Planning, the backend, the intake service and the user.

## Definitions and authority

*Policy (Spec §10A, §12D):*
- **Before any application paid call:** unpaid Python/OpenPyXL/CSV intake → show object count (or `unresolved` + user confirmation), scope, identities, model and compute caps → **one explicit bounded approval** → only then Claude calls or chargeable Databricks work.
- **Approval envelope:** the approved object scope, `N`, planned `poc_dev` schemas, the three principals, compute profile, job ceiling, per-job and total time caps, and the configured Claude model budget.
- No approval prompt for each normal model call inside the envelope.
- **Re-approval** is required when privileges, caps or **object scope** change.

## Decision rules

1. Zero Claude calls and zero chargeable Databricks actions before approval (T9).
2. Within the envelope: proceed without asking; ordinary retries within limits do not need approval.
3. Any request to exceed a cap, add a privilege or change object scope → `awaiting_approval`; stop the affected chargeable work.
4. A rejected or insufficient budget prevents chargeable steps.
5. Business ambiguity needs human clarification regardless of budget; it is not an approval.

## Synthetic examples

*Example (illustrative).* Intake shows `N = 2`, 4 sources, caps: model budget / 14 jobs / 20 / 90 min, serverless compute. User approves. Planning, generation and jobs proceed with no further prompts.

*Non-happy path.* After approval, Planning finds a third object. Run → `awaiting_approval` with the difference; planning spend so far stays recorded; no schemas are created until the user decides.

## Edge cases, failure conditions and escalation

- User approves with `N = 3`: allowed only as separately authorized expanded scope; it does not count as POC acceptance.
- Approval screen cannot show identity availability (before live integration): label as mocked.

## Provenance

Spec §3 steps 4–5, §10A steps 1–6, §12D, §15 T3 and T9, change C6.

## Related pages

- [Intake versus interpretation](../domd/intake-vs-interpretation-and-scope-reconciliation.md)
- [Model budget and pre-call check](model-budget-and-pre-call-check.md)
- [Compute cap policy](compute-cap-policy.md)
