---
id: notebook-security.secrets-and-artifact-integrity
title: Secrets hygiene and immutable, hash-checked artifacts
category: notebook-security
audience: [backend-orchestrator, development, qa, repair-development, repair-qa, reporting]
authority: IDEA v4.1 policy
idea_sections: ["§4A", "§8", "§9", "§12C", "§15 T10"]
tags: [secrets, credentials, redaction, hash, immutable-revision, import]
qa_retrievable: true
---

# Secrets hygiene and immutable, hash-checked artifacts

## Purpose and applicability

Keeps credentials out of everything the model or a reviewer can see, and guarantees that what runs is what was approved. For the backend, all generation/repair roles and Reporting.

## Definitions and authority

*Policy (IDEA §4A items 1 and 7, §12C):*
- No secrets in logs, prompts, notebooks, versioned artifacts, screenshots or archives. No personal token substitution. Secrets live in local untracked configuration.
- Import and execute **only approved immutable notebook revisions with matching content hashes**.
- Job parameters supply values (schemas, run ID, revision hash); never secrets.

## Decision rules

1. Every artifact revision gets a SHA-256 over its exact bytes at seal time; the ledger records it.
2. At import, recompute the hash; mismatch → refuse import, record incident.
3. Before any job run, confirm the workspace copy matches the approved hash (method to be designed; `UNVERIFIED` whether the platform exposes a content hash).
4. Redact: rendered prompts, tool observations and logs pass through a redaction step; if redaction cannot be confirmed, do not store or send (fail closed).
5. Example values in docs and fixtures use obvious placeholders (`<redacted>`), never realistic-looking tokens.

## Synthetic examples

*Example (illustrative).* Development r2 sealed with `sha256:5be1…`; import service recomputes `5be1…`; job submitted with parameter `dev_revision_sha=5be1…`.

*Non-happy path.* A stack trace includes a connection string from cluster configuration. The observation redactor replaces it with `<redacted>` before the trace reaches the Repair role; if the redactor fails, the observation is withheld and the failure is classified as infrastructure.

## Edge cases, failure conditions and escalation

- A user uploads a CSV containing something token-like: treat as data; never echo it into prompts beyond what the contract needs; reviewer warned.
- Screenshot of the UI showing environment variables: forbidden by design; UI never displays secrets.

## Provenance

IDEA v4.1 §4A items 1 and 7, §8 (save/version artifacts with hashes), §9 (gateway credentials from secrets), §12C, §15 T10.

## Related pages

- [Static pre-import gate](static-pre-import-gate.md)
- [QA input manifest](../qa-independence/qa-input-manifest.md)
- [Notebook import and job lifecycle](../databricks-operations/notebook-import-and-job-lifecycle.md)
