---
id: qa-independence.qa-design-input-boundary
title: QA design-time input boundary — allowed and forbidden inputs
category: qa-independence
audience: [qa, backend-orchestrator, planning, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§9", "§10C", "§11", "§15 T13", "C9"]
tags: [qa-independence, allowed-inputs, forbidden-inputs, envelope, development-context]
qa_retrievable: true
---

# QA design-time input boundary — allowed and forbidden inputs

## Purpose and applicability

Defines exactly what the QA generation role may see before its QA artifact is sealed. Enforced by the backend run manager when it builds the QA input envelope; used by QA itself and by reviewers checking T13.

## Definitions and authority

*Policy (IDEA §9 QA role, §10C, §11):*

| **Allowed at QA design time** | **Forbidden at QA design time** |
| --- | --- |
| Approved object-specific DOMD contract | Development notebook source (any revision) |
| Approved business-rule IDs | Development prompts / rendered Development requests |
| Declared target schema and grain | Development reasoning or decision summaries |
| Bronze schemas of the run | Development-generated expected answers or test expectations |
| Permitted source-data characteristics (for example row counts, distinct counts, null counts per column, computed by deterministic tools) | Hidden `eval/` expected outcomes |
| Scoped QA conventions from this KB (QA-retrievable pages) | Mutation answer keys |
| Authorized human clarifications for this object | A previous AI-generated PASS claim |

- **QA input envelope**: the set of allowed items for one QA generation call, each identified by artifact ID and hash.
- After the QA artifact is **sealed**, execution and evidence comparison may observe actual target data and errors.

## Decision rules

1. The backend, not the model, assembles the envelope from allowed artifact types only.
2. "Permitted source-data characteristics" are computed deterministically from Bronze and contain no curated output (Development has not necessarily run; even if it has, its output is excluded before sealing).
3. Shared contract artifacts (the approved contract) may be given to both Development and QA; that is intended, and it is also the main independence limit ([known limits](known-independence-limits.md)).
4. KB retrieval for QA is restricted to pages marked QA-retrievable in the [manifest](../manifest.md).
5. If any forbidden item is detected, the QA call is refused ([QA input manifest](qa-input-manifest.md)).

## Synthetic examples

*Example (illustrative).* Envelope for fictional `O99`: contract `ctr-O99@sha256:a1…`, Bronze schemas `bronze-schema-depots@…`, `bronze-schema-parcels@…`, target schema `tgt-O99@…`, profile `profile-parcels@…`, KB pages from `quality-and-testing/` and `data-contracts/`.

*Non-happy path.* A planner summary that says "Development will round per line" is attached to the envelope because it was cached with the contract. It is Development reasoning: the manifest check flags its artifact type and the call is refused.

## Edge cases, failure conditions and escalation

- A clarification answer that quotes Development code: forbidden; the backend stores clarifications as user text only.
- Contract revised after Development started: QA uses the approved contract revision; both revisions recorded.

## Provenance

IDEA v4.1 §9 (QA role and C9), §10C (separate QA generation node), §11 (independent QA design contract), §15 T13, change C9.

## Related pages

- [QA input manifest](qa-input-manifest.md)
- [Repair isolation](repair-isolation.md)
- [Retrieval procedure](../../docs/knowledge-base-retrieval.md)
