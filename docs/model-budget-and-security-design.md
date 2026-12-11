# Model gateway, budget, security and data plane

Design only. Sections D, G and H of the Phase 5 prompt.

## D. Model gateway

The gateway is a small module (`dbxauto/model_gateway.py` in Phase 6). It wraps the official Anthropic Python SDK and nothing else, with no multi-provider layer.

| Concern | Design |
| --- | --- |
| Model ID | Configured per role in settings (environment variables, never `.env` edits by the app). One default model for all roles; see the decision register |
| Secret | Read by the SDK from the process environment or a local sign-in profile. Never placed in a prompt, a log, an artifact or the ledger |
| Request IDs | The SDK's request ID is stored on each `model_calls` row with the run, object, role and node |
| Usage | Input, output, cache-read and cache-write tokens from the response's usage block are stored per call |
| Estimated cost | Computed from a versioned price table in settings, with the table version on each row. Labelled *estimated*; the Anthropic bill is the authority |
| Output ceiling | `max_tokens` up to 15,000 per request (the approved cap). Large outputs use streaming to avoid HTTP timeouts |
| Truncation | `stop_reason == "max_tokens"` sets `truncated = true`. A truncated tool call is never executed; the node fails with `truncated_output` |
| Refusal | `stop_reason == "refusal"` is recorded with its category. The node fails with `model_refused`; no silent retry on another model unless the decision register approves a fallback |
| Retries | The SDK's own retries for transient errors (default 2). No retry loop on top. A retry that is billed is recorded |
| Thinking | Not requested or stored. On current Opus and Sonnet models thinking cannot be fully turned off; its tokens are billed as output and count against `max_tokens`, which the worst-case check already covers. Effort is set explicitly per role (see the decision register) |
| Forced tool choice | Not used. Current Opus and Sonnet models reject it; `auto` plus `strict: true` tool schemas instead |

### Prices used for estimates

The figures below come from Anthropic's model reference as cached on 2026-11-03. They are **UNVERIFIED for production use** and must be re-checked against the pricing page and the Models API at the start of Phase 6 (checklist item P-3).

| Model ID | Input per million | Output per million | Cache read per million | Max output |
| --- | --- | --- | --- | --- |
| `claude-opus-5-5` | $4.00 | $20.00 | $0.20 | 128K |
| `claude-sonnet-5-5` | $2.00 | $10.00 | $0.10 | 128K |
| `claude-haiku-5-5` | $0.10 | $0.50 | UNVERIFIED | 128K |

Cache-write pricing (a multiple of input price that depends on time-to-live) is UNVERIFIED and taken as 1.25 × input for a 5-minute cache in estimates until checked.

### Budget: the configured estimate per workflow run

The amount is the configuration value `Caps.model_budget_usd`, shown to the person in each approval.

**The pre-call check.** For every request:

1. **Count.** Count the input tokens of the exact request with the token-counting endpoint (free and not billed; UNVERIFIED for rate limits), or use a conservative local estimate if counting is unavailable.
2. **Worst case.** `worst = input_tokens × input_price + max_tokens × output_price`. The worst case assumes no cache hit and a full-length output, thinking included.
3. **Protect the other objects.** `available = budget − settled_spend − held_reservations − protected_reserve_for_other_objects`.
4. **Hold or refuse.**
   - If `worst > available`, the call is not sent and the node fails with `budget_exhausted`.
   - Otherwise, a reservation of `worst` is held.
5. **Settle.** After the response, the reservation is settled at the actual estimated cost and the difference is released.

**Protected reserve.** Each other object still in progress keeps its *minimum completion reserve*: the worst case of one QA generation call. This keeps one object from consuming the whole budget (T8 and T9).

**Illustrative per-phase guide.** The figures are illustrative and are *not* five separate caps. They steer the defaults for `max_tokens` and turn limits, and they show in the UI how spend is going. The only hard limit is the configured total.

| Phase | Share |
| --- | --- |
| Planning | 10% |
| Development generation | 35% |
| QA generation | 30% |
| Repair | 20% |
| Reporting | 5% |

**What fits.** Each tool-loop turn is one request. With `claude-opus-5-5`:

- A turn with 20,000 input tokens (8,000 of them cached) and 4,000 output tokens is estimated at about **$0.13**.
- The same turn's worst case at a 15,000-token ceiling is about **$0.38**.

A clean two-object run (about 21 turns) estimates at $2.50 to $3, a typical run with one Development and one QA repair (28 to 32 turns) at $3.50 to $4.50, and a run that uses every repair round (about 50 turns, with longer contexts) at $6.50 to $8. The configured budget is set to cover the worst case with room for the pre-call holds. With `claude-sonnet-5-5` the same run is about half that. Choosing the model is a decision for the person and is listed in the decision register. The worst-case check makes either choice safe: the run stops instead of overspending.

**Reporting the estimate.** The approval screen shows the estimate range and the per-call worst case. The run screen shows estimated spend, holds and the remaining budget, already wired in Phase 4 as the model-call ledger.

### Prompt caching: evaluated, not presumed

Stable prefixes are candidates for caching: the tool list, the role prompt, the knowledge pages and the object contract within one node's turns. In Phase 6 the gateway records cache-read and cache-write tokens on every call. Caching is turned on per role only if a Phase 7 measurement on the flagship shows a lower estimated cost per completed object without a quality change. Isolation is unaffected: a cache is per request prefix, and QA requests never share a prefix with Development requests.

## G. Failure taxonomy and bounded remediation

The failure class is set by code from the job result, scan or evidence check (`JobService.classify`, `evidence.evaluate`, scanner). The model may write an explanation for the report, never the class.

| Class | Detected by | Action | AI repair? | Bound |
| --- | --- | --- | --- | --- |
| Infrastructure or permission (`PERMISSION_DENIED`, quota, cluster, network, unavailable) | Job error patterns, SDK exceptions | One automatic resubmission of the same revision only if transient (unavailable or cluster start failure); otherwise `blocked` with the reason | **Never** | 1 retry, counts against the job cap |
| Pre-import scan rejection | Static scanner | One targeted repair of that notebook; a second rejection is terminal (`scan_rejected`) | Yes | 1, inside the 2-round bound |
| Development code exception | Job `FAILED` with code error | `repair_development` with code, excerpt and contract; new revision, diff, hash, scan, rerun | Yes | 2 rounds per notebook |
| QA code exception, or untrustworthy evidence (missing, malformed, hash mismatch, verdict mismatch) | QA job failure or evidence check (`qa_error`) | `repair_qa` with QA code and error only | Yes | 2 rounds per notebook |
| QA assertion failure (`qa_failed`, evidence verified) | Evidence verdict `fail` | Preserve the failure, explain it in the report, ask a person | **No** (only a person can authorize a Development change) | n/a |
| Timeout | Job `TIMEDOUT` | Treated as a code exception once (it may be an unbounded join); a second timeout is `blocked`. Open question OQ-11 | Once | Counts against the time cap |
| Ambiguous DOMD | `request_clarification` | Interrupt and ask | n/a | n/a |
| Approval, scope or privilege change | `authorize`, `reconcile_scope`, fingerprint | Interrupt and re-approve | n/a | n/a |
| Budget, job cap, ingestion cap or run time exhausted | Gateway, job service | Stop the affected objects as `budget_exhausted`; keep partial evidence | n/a | n/a |
| Model refusal or truncation | Gateway | Fail the node; counts as a code-path failure for routing; no automatic model switch | n/a | n/a |

Every repair produces a new immutable revision with `parent_id`, a stored diff, a new hash and a new scan. Revisions are never edited in place.

### Security controls and their real limits

| Control | What it gives | What it does not give |
| --- | --- | --- |
| Static pre-import scan (`scanner.py`) | Rejects known-dangerous patterns before import: shell, `subprocess`, `os.system`, network clients, `dbutils.secrets`, writes outside the run's curated schema or evidence path, `DROP` or `GRANT`, hard-coded schema names, missing widgets | Cannot prove safety. Obfuscation, dynamic strings and new APIs can evade it. It is a first filter, not the boundary |
| Run-as containment (the real boundary) | Development can write only `run_<id>_curated`; QA can only read and write the evidence volume; the orchestrator is never run-as | Depends on correct Unity Catalog grants, verified in Phase 6 against the readiness checklist |
| No personal tokens at runtime | Only the orchestrator's machine-to-machine credential is on the backend host. Notebooks get no secret scope, and the scanner rejects secret access | A workspace admin could still grant broader rights by mistake; the readiness check looks for this |
| `poc_dev` per-run schemas | Run isolation (T17), easy clean-up, no shared tables | Catalog-level privileges must be kept minimal by an admin |
| QA writes evidence only | QA cannot change curated or Bronze data, so it cannot "fix" what it tests | Read access to Bronze and curated is required by design |
| Egress and compute | Jobs run on the approved compute profile; network egress from job compute should be restricted by workspace policy | Egress policy is a workspace setting outside this app. UNVERIFIED for the target workspace |
| `eval/` isolation | The runtime never reads it | Offline evaluation stays a separate, manual step |

## H. Data plane, identity and evidence contract

### Bronze (deterministic, outside model code)

This is the existing `ingestion.py`:

- **Values:** raw strings, with the original headers mapped to safe column names.
- **Audit columns:** `_ingest_run_id`, `_ingested_at`, `_source_file`, `_file_sha256`, `_source_row_number`.
- **Reloads:** a reload within the same run replaces the table instead of appending, with at most 2 attempts.
- **Layers:** there is no Silver layer.
- **Identity:** runs as the orchestrator.

### Development notebooks

- **Inputs:** read the run's Bronze tables.
- **Outputs:** write only to `run_<id>_curated`.
- **Write mode:** the target write is a DOMD-keyed `MERGE`, or an overwrite of the run's own target table. Either way a rerun of the same revision gives the same rows at the same grain (T14).
- **Audit columns:** each target row carries `_run_id` and `_dev_revision_sha`.

### QA notebooks

- **Reads:** Bronze and curated, through session temporary views.
- **Isolation:** they never call or import Development code.
- **Evidence file:** they write one JSON evidence file to `/Volumes/<catalog>/run_<id>_evidence/qa_evidence/<object>/<qa_revision_sha>.json`.
- **Exit summary:** they return a bounded exit summary (at most 4,096 bytes) with the counts, the verdict, the evidence path and the evidence SHA-256.

**Evidence file schema** (as implemented in `evidence.py`):

```json
{
  "schema_version": "1.0",
  "run_id": "...",
  "object_id": "O02",
  "qa_revision_hash": "...",
  "assertions": [
    {
      "assertion_id": "O02-A01",
      "description": "one row per claim_id",
      "rule_ref": "O02-R01",
      "expected": 0,
      "observed": 0,
      "status": "pass | fail | error | skipped",
      "offending_keys_sample": [],
      "offending_count": 0
    }
  ]
}
```

**Backend verification.** The backend checks:

- the summary fields;
- the run, object and revision identity;
- the expected path;
- the file hash;
- the file schema;
- the verdict.

The verdict follows the provisional precedence: fail beats error beats pass, and all-skipped counts as error. Anything missing or inconsistent is `qa_error`.

### Notebook artifact format

- **Format:** Databricks source format, Python.
  - The first line is `# Databricks notebook source`.
  - Cells are separated by `# COMMAND ----------`.
  - SQL cells use `# MAGIC %sql` lines.
- **Scanning:** the scanner already parses exactly this format cell by cell.
- **Import:** the notebook is imported with language Python and format SOURCE. The exact SDK enum names are UNVERIFIED (checklist item P-5).
- **Hash:** the artifact hash is SHA-256 over the **exact UTF-8 bytes** saved by `save_notebook`. Import sends those bytes unchanged. After import, the job service reads the notebook source back and re-hashes it, as `JobService.import_notebook` does today. A mismatch refuses submission.
- **Parameters:** these reach the notebook as job parameters read with `dbutils.widgets.get(...)`:
  - `run_id`, `object_id`;
  - `bronze_schema`, `curated_schema`;
  - `dev_revision_sha`;
  - for QA, `qa_revision_sha` and `evidence_path`.

  The scanner rejects hard-coded `run_` schema names and requires the widgets. The model never writes these values into code.
