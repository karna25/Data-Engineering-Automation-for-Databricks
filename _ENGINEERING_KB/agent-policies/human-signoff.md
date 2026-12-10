---
id: agent-policies.human-signoff
title: Per-object human business signoff
category: agent-policies
audience: [reporting, backend-orchestrator, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§3", "§7", "§10E", "§11", "§16", "C12"]
tags: [signoff, accepted, rejected, pending, human-review, business-correctness]
qa_retrievable: false
---

# Per-object human business signoff

## Purpose and applicability

Keeps business acceptance separate from technical status. For Reporting, the backend and the human reviewer.

## Definitions and authority

*Policy (IDEA §10E, C12):*
- Signoff is recorded **per object**: `pending | accepted | rejected`, with approver, time and notes.
- Run summary: `accepted` only when every object is accepted; `rejected` if any object is rejected; otherwise `pending`.
- Signoff **cannot be inferred** from Databricks task success or QA completion. Technical PASS is not signoff (§11, §16).

## Decision rules

1. New objects start `pending`.
2. Only a human action changes signoff; no agent role can set it.
3. Signoff may be given on any technical state (a reviewer may accept a `qa_failed` object whose failure is a known, accepted data issue, or reject a `qa_passed` object), and the report shows both dimensions side by side.
4. Notes should reference what was checked (contract, evidence, lineage); see [known independence limits](../qa-independence/known-independence-limits.md).

## Synthetic examples

*Example (illustrative).* O-a `qa_passed` / `accepted`; O-b `qa_passed` / `pending`. Run technical status `success`; run signoff `pending`.

*Non-happy path.* Reporting writes "approved by QA" in the signoff column. Not allowed: signoff stays `pending` until a human acts.

## Edge cases, failure conditions and escalation

- A reviewer changes a decision: keep history; latest decision is current.
- Object `skipped`: still has a signoff field; reviewer may reject or leave pending.

## Provenance

IDEA v4.1 §3 step 8, §7 (Human responsibility), §10E (C12), §11, §16.

## Related pages

- [Run states and roll-up](run-states-and-roll-up.md)
- [Sealing and assertion immutability](../qa-independence/sealing-and-assertion-immutability.md)
- [Glossary: governance and status terms](../glossary/governance-and-status-terms.md)
