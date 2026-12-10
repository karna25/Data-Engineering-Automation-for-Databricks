---
id: notebook-security.containment-model
title: Containment model — run-as identity first, static scanning second
category: notebook-security
audience: [backend-orchestrator, development, qa, repair-development, repair-qa, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§4", "§4A", "§7", "§11", "§12C", "§15 T11"]
tags: [security, containment, run-as, least-privilege, defense-in-depth, perimeter]
qa_retrievable: true
---

# Containment model — run-as identity first, static scanning second

## Purpose and applicability

Explains why generated notebooks are treated as untrusted executable code and which control actually contains them. For every role that produces, scans, imports or runs notebooks, and for reviewers.

## Definitions and authority

*Policy (IDEA §4A):*
- Generated PySpark is **executable Python**, not intrinsically safe.
- **Primary containment**: the Databricks **run-as identity** (least-privilege service principal) plus workspace, compute, egress, package and storage restrictions.
- **Defense-in-depth**: the static pre-import gate. A text/regex/AST scan cannot reliably stop dynamic Python.
- **Perimeter rule**: the POC may execute *authorized* generated code inside a least-privilege sandbox. It must never claim generated Python is safe or that a scan proves security.

## Decision rules

1. Generated code never runs as the orchestrator principal (T11).
2. Each job's run-as identity is set by the backend: Development principal for Development notebooks, QA principal for QA notebooks.
3. Grants are per run and per schema ([service principals and grants](service-principals-and-grants.md)).
4. Static scan runs before import; a pass does not lower any runtime restriction.
5. If the approved environment cannot enforce a restriction (for example egress), record the gap in the approval screen and the run report; do not describe it as enforced.

## Synthetic examples

*Example (illustrative).* A Development notebook builds a table name dynamically: `spark.sql(f"DROP TABLE {cat}.{sch}.x")` with values from string concatenation. The scan may miss the final value; the Development principal has no `DROP` right outside its curated schema, so runtime denies it. Containment held because of identity, not scanning.

*Non-happy path.* A misconfigured job runs a QA notebook as the orchestrator. That breaks policy even if nothing harmful happens: the job submission layer must refuse any run-as equal to the orchestrator, and the event is a security incident for human review.

## Edge cases, failure conditions and escalation

- Compute shared with other workloads: record as residual risk; prefer approved serverless or a dedicated small cluster.
- Unknown platform restriction support: mark `UNVERIFIED — confirm during design review`.

## Provenance

IDEA v4.1 §4 (out of scope: arbitrary agent tool execution), §4A items 1–7 and perimeter rule, §7, §11, §12C, §15 T11.

## Related pages

- [Service principals and grants](service-principals-and-grants.md)
- [Static pre-import gate](static-pre-import-gate.md)
- [Permission readiness and verification timeline](permission-readiness-and-verification-timeline.md)
