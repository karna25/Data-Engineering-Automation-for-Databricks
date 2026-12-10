---
id: notebook-security.static-pre-import-gate
title: Static pre-import gate — forbidden patterns and allowlists
category: notebook-security
audience: [backend-orchestrator, development, qa, repair-development, repair-qa]
authority: IDEA v4.1 policy
idea_sections: ["§4A", "§10C", "§11", "§15 T11"]
tags: [static-scan, forbidden-patterns, allowlist, fail-closed, dbutils.secrets, subprocess, %run]
qa_retrievable: true
---

# Static pre-import gate — forbidden patterns and allowlists

## Purpose and applicability

Specifies what the deterministic scanner checks before any notebook is imported. Used by the backend scanner (built in Phase 1) and by generation/repair roles so they do not produce rejected code.

## Definitions and authority

*Policy (IDEA §4A item 5, §10C):* syntax/notebook-structure validation, disallowed operations and destination allowlists; reject unsafe or unparseable artifacts; **fail closed** on ambiguous code; keep the reason and the rejected revision. Prefer a **positive allowlist**: Development may write only the run's curated schema; QA may write only the run's evidence volume.

**Example forbidden patterns** (non-exhaustive):

| Category | Examples |
| --- | --- |
| Secrets | `dbutils.secrets.*`; hard-coded keys, tokens, passwords, connection strings |
| Process/shell | `subprocess`, `os.system`, `%sh`, `!` shell magics, `pty` |
| Network | `requests`, `urllib`, `http.client`, `socket`, raw URLs to external hosts |
| Unsafe dynamic code | `eval`, `exec`, `compile`, `__import__`, `importlib` with non-literal names |
| Notebook chaining | `%run`, `dbutils.notebook.run` to any path outside the allowlist (generated notebooks are self-contained, so the allowlist is expected to be empty) |
| Package installs | `%pip`, `%conda`, `pip install` |
| Destructive SQL | `DROP`, `DELETE`, `TRUNCATE`, `ALTER ... OWNER`, `GRANT`/`REVOKE`, writes to any table outside the role's allowlist |
| Filesystem | `dbutils.fs` writes outside the allowed volume; local file writes |

## Decision rules

1. Parse the notebook (Python AST plus SQL cell parsing). Unparseable → reject.
2. Resolve every write destination statically. A destination that is not a literal (or a parameter whose allowed values are known) → reject as ambiguous.
3. Development: allowed writes = run curated schema tables only. QA: allowed writes = run evidence volume path only; **no DDL/DML at all**; `createOrReplaceTempView` allowed.
4. Imports: allow-list (for example `pyspark.sql`, `pyspark.sql.functions`, `pyspark.sql.types`, `json`, `hashlib`, `datetime`, `decimal`). Others → reject. Final list at design review.
5. Widgets/parameters allowed; their values come from job parameters, never typed secrets.
6. Record: revision hash, rule IDs that fired, line numbers, verdict.

## Synthetic examples

*Example (illustrative).* QA notebook writes `json.dumps(evidence)` via `dbutils.fs.put(evidence_path, ...)` where `evidence_path` is a job parameter constrained to the run's evidence volume. Pass.

*Non-happy path.* Development notebook contains `spark.sql(f"MERGE INTO {target} ...")` where `target` is built from a DOMD string at runtime. The gate cannot resolve it → reject (ambiguous destination), with reason recorded ([scan rejection handling](scan-rejection-handling.md)).

## Edge cases, failure conditions and escalation

- Obfuscation (string building of `"sub"+"process"`): may evade the scan; runtime identity is the real control.
- False positive on a comment containing "DROP": scanner should ignore comments; if not, a scan repair or human review.

## Provenance

IDEA v4.1 §4A items 5–7, §10C (pre-import checks cannot alone make code safe), §11, §15 T11. Pattern table and import allowlist are engineering guidance pending design review.

## Related pages

- [Containment model](containment-model.md)
- [Scan rejection handling](scan-rejection-handling.md)
- [Anti-patterns and clarification triggers](../transformation-rules/anti-patterns-and-clarification-triggers.md)
