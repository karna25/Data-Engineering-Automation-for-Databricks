---
id: qa-independence.qa-input-manifest
title: QA input manifest and stored rendered request
category: qa-independence
audience: [backend-orchestrator, qa, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§9", "§10C", "§10F", "§15 T13", "§16", "C9"]
tags: [qa-input-manifest, immutable, hash, rendered-request, refusal, audit]
qa_retrievable: true
---

# QA input manifest and stored rendered request

## Purpose and applicability

The stored proof that QA generation was isolated from Development. Built and checked by the backend run manager before every QA generation call; inspected by reviewers (T13, Definition of Done).

## Definitions and authority

*Policy (IDEA §9, C9):* before each QA generation call, the run manager stores:
1. an **immutable QA input manifest**: every included item with its artifact ID and hash, plus the result of an **automated check that no Development artifact ID appears**;
2. the **rendered request** with secrets removed.

The QA call is **refused** if the check fails.

## Proposed manifest fields *(proposal for Phase 5 design)*

| Field | Meaning |
| --- | --- |
| `manifest_id`, `run_id`, `object_id` | Identity |
| `purpose` | `qa_generation` or `qa_repair` |
| `items[]` | `{artifact_id, artifact_type, sha256}` for each envelope item |
| `forbidden_types_checked` | List of artifact types the check rejects (Development source, Development prompt, Development summary, eval assets, prior PASS claims) |
| `check_result` | `passed` / `refused` with reasons |
| `rendered_request_sha256` | Hash of the stored, secret-free rendered request |
| `created_at` | Timestamp |

## Decision rules

1. Every artifact in the system carries an `artifact_type` and its producing role; the check is type- and lineage-based, not text search alone.
2. Also scan the rendered request text for known Development artifact IDs and hashes as a second layer.
3. Store manifest and rendered request **before** the call; never after.
4. Refusal is logged; the object does not get a QA artifact from that call. Repeated refusal is a harness defect → human review, not a retry loop.
5. QA repair calls get their own manifest (`purpose: qa_repair`) covering the QA notebook, its error and the stored envelope ([repair isolation](repair-isolation.md)).

## Synthetic examples

*Example (illustrative).* Manifest `qm-0012` for fictional `O99` lists five items, `check_result: passed`; the rendered request hash matches the stored request. Reviewer confirms T13 from these records.

*Non-happy path.* `items[]` contains `dev-nb-O99-r1` (type `development_notebook`). Check result `refused`, reason "forbidden artifact type". No model call is made; model spend is not consumed.

## Edge cases, failure conditions and escalation

- Secrets removal: the stored request must not contain credentials; if redaction fails, do not store and do not call (fail closed).
- Artifact without a type: treat as forbidden until typed.

## Provenance

IDEA v4.1 §9, §10C, §10F (preserve QA input manifests), §15 T13, §16, change C9. Field list is a proposal.

## Related pages

- [QA design input boundary](qa-design-input-boundary.md)
- [Secrets and artifact integrity](../notebook-security/secrets-and-artifact-integrity.md)
- [State ownership and reconciliation](../agent-policies/state-ownership-and-reconciliation.md)
