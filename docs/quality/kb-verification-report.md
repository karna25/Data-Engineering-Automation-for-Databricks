# Knowledge base verification report

Documentation-only verification, run on 2026-12-11 in the build environment with **Python 3.13 standard library only** (no packages installed, no network calls). This is a conceptual and structural review of Markdown files. **It is not a live Databricks test, a model call, or an AI-agent test**, and nothing here claims execution success.

## Commands run

```bash
# regenerate the manifest from topic front matter
python3 -I build_manifest.py <repo_root>
# self-test: copy the tree, plant a URL, a fake token, a vendor name, a fake flagship count and a broken link, expect failures
python3 -I verify_kb.py /tmp/kbselftest
# real run
python3 -I verify_kb.py <repo_root>
```

The scripts live in [`tools/kb/`](../../tools/kb/) and are reproduced below. `tests/test_knowledge_base.py` runs the checks with the rest of the test suite.

## What each check does

| Check | What it verifies |
| --- | --- |
| 1 | Enumerates every file; each is non-empty; all nine categories exist with at least three topic files each |
| 2 | Every relative Markdown link resolves to a file, and every `#anchor` matches a heading (GitHub-style slug); external links are flagged |
| 3 | Every topic file has front matter (`id`, `title`, `category`, `audience`, `authority`, `idea_sections`, `tags`, `qa_retrievable`), a valid authority class, the six required sections, an examples section and a non-happy path |
| 4 | The manifest lists exactly the topic files in the tree |
| 5 | Denylist audit: URLs, emails, workspace host names, common access-token shapes (Databricks, Anthropic, cloud access keys, GitHub), private keys, quoted secret assignments, vendor and system names, Scala-style declarations |
| 6 | No `eval/`, `_FIXTURES/` or `app/` folders; no flagship (O01/O02) expected counts, expected outcome values or answer-key assignments in any document |
| 7 | Glossary defines all 40 required terms; crosswalk has at least 60 requirement rows; open questions OQ-01 to OQ-18 and the nine IDEA §17 items are in the register |
| 8 | Counts `UNVERIFIED` markers (informational) |

## Check 3 — Required sections in every topic file

All 57 topic files passed (see output below).

## Check 5 — Proprietary and reference identifier audit

Passed. The self-test confirmed the detectors fire: the planted URL, fake Databricks token, quoted token assignment and vendor name were each reported.

## Check 6 — Hidden expected answers

Passed. The self-test confirmed a planted sentence giving a flagship object a row count was reported.

## Self-test output (planted violations, failures expected)

```text
[2] FAIL _ENGINEERING_KB/glossary/data-and-domd-terms.md -> missing.md: missing target
[2] FAIL all relative links and anchors resolve
[5] FAIL _ENGINEERING_KB/glossary/data-and-domd-terms.md:60 url: 'https://'
[5] FAIL _ENGINEERING_KB/glossary/data-and-domd-terms.md:60 databricks token: 'dapi0123456789abcdef'
[5] FAIL _ENGINEERING_KB/glossary/data-and-domd-terms.md:60 vendor/system names: 'Snowflake'
[5] FAIL denylist scan over 114 markdown files
[6] FAIL _ENGINEERING_KB/glossary/data-and-domd-terms.md:61 possible answer: 'expected_row_count: 5'
[6] FAIL no flagship expected counts, outcomes or answer keys in documentation
check 1: PASS
check 2: FAIL (2)
check 3: PASS
check 4: PASS
check 5: FAIL (4)
check 6: FAIL (2)
check 7: PASS
exit code: 1
```

## Results

```text
== Check 1: enumerate and non-empty
[1] OK   .github/PULL_REQUEST_TEMPLATE.md (424 bytes)
[1] OK   CHANGELOG.md (2412 bytes)
[1] OK   CONTRIBUTING.md (2003 bytes)
[1] OK   README.md (8148 bytes)
[1] OK   SECURITY.md (2079 bytes)
[1] OK   _ENGINEERING_KB/README.md (6179 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/approval-envelope.md (2926 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/compute-cap-policy.md (2992 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/failure-classes.md (3666 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/human-signoff.md (2284 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/independent-object-progress.md (2450 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/model-budget-and-pre-call-check.md (3265 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/object-states.md (4327 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/repair-policy.md (2936 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/run-states-and-roll-up.md (3410 bytes)
[1] OK   _ENGINEERING_KB/agent-policies/state-ownership-and-reconciliation.md (3140 bytes)
[1] OK   _ENGINEERING_KB/data-contracts/keys-grain-and-cardinality.md (3797 bytes)
[1] OK   _ENGINEERING_KB/data-contracts/null-and-blank-semantics.md (3351 bytes)
[1] OK   _ENGINEERING_KB/data-contracts/referential-integrity-and-join-explosion.md (3301 bytes)
[1] OK   _ENGINEERING_KB/data-contracts/soft-delete-freshness-and-deduplication.md (3352 bytes)
[1] OK   _ENGINEERING_KB/data-contracts/source-csv-and-raw-values.md (3918 bytes)
[1] OK   _ENGINEERING_KB/data-contracts/source-grain-vs-target-grain-rules.md (3150 bytes)
[1] OK   _ENGINEERING_KB/data-contracts/types-and-decimal-precision.md (3087 bytes)
[1] OK   _ENGINEERING_KB/databricks-operations/bronze-ingestion-contract.md (3139 bytes)
[1] OK   _ENGINEERING_KB/databricks-operations/cancellation-propagation.md (2953 bytes)
[1] OK   _ENGINEERING_KB/databricks-operations/compute-authorization-and-job-accounting.md (3408 bytes)
[1] OK   _ENGINEERING_KB/databricks-operations/notebook-import-and-job-lifecycle.md (3805 bytes)
[1] OK   _ENGINEERING_KB/databricks-operations/per-run-schema-layout-and-retention.md (3100 bytes)
[1] OK   _ENGINEERING_KB/databricks-operations/platform-target-and-fact-classes.md (3116 bytes)
[1] OK   _ENGINEERING_KB/domd/ambiguity-escalation-and-illustrative-schema.md (4831 bytes)
[1] OK   _ENGINEERING_KB/domd/domd-terminology-and-object-model.md (4603 bytes)
[1] OK   _ENGINEERING_KB/domd/intake-vs-interpretation-and-scope-reconciliation.md (4201 bytes)
[1] OK   _ENGINEERING_KB/domd/layout-variants-and-alias-discovery.md (4323 bytes)
[1] OK   _ENGINEERING_KB/domd/lineage-rule-ids-and-lookups.md (4469 bytes)
[1] OK   _ENGINEERING_KB/domd/mapping-field-semantics.md (4760 bytes)
[1] OK   _ENGINEERING_KB/domd/minimum-supported-structure.md (4540 bytes)
[1] OK   _ENGINEERING_KB/glossary/data-and-domd-terms.md (4254 bytes)
[1] OK   _ENGINEERING_KB/glossary/execution-identity-and-security-terms.md (4959 bytes)
[1] OK   _ENGINEERING_KB/glossary/governance-and-status-terms.md (4106 bytes)
[1] OK   _ENGINEERING_KB/manifest.md (21827 bytes)
[1] OK   _ENGINEERING_KB/notebook-security/containment-model.md (3178 bytes)
[1] OK   _ENGINEERING_KB/notebook-security/permission-readiness-and-verification-timeline.md (3969 bytes)
[1] OK   _ENGINEERING_KB/notebook-security/scan-rejection-handling.md (2613 bytes)
[1] OK   _ENGINEERING_KB/notebook-security/secrets-and-artifact-integrity.md (2887 bytes)
[1] OK   _ENGINEERING_KB/notebook-security/service-principals-and-grants.md (4214 bytes)
[1] OK   _ENGINEERING_KB/notebook-security/static-pre-import-gate.md (4015 bytes)
[1] OK   _ENGINEERING_KB/qa-independence/known-independence-limits.md (3048 bytes)
[1] OK   _ENGINEERING_KB/qa-independence/qa-design-input-boundary.md (3678 bytes)
[1] OK   _ENGINEERING_KB/qa-independence/qa-input-manifest.md (3338 bytes)
[1] OK   _ENGINEERING_KB/qa-independence/repair-isolation.md (2555 bytes)
[1] OK   _ENGINEERING_KB/qa-independence/sealing-and-assertion-immutability.md (3250 bytes)
[1] OK   _ENGINEERING_KB/quality-and-testing/grain-completeness-and-cardinality-checks.md (2943 bytes)
[1] OK   _ENGINEERING_KB/quality-and-testing/injected-input-testing-and-eval-boundary.md (3422 bytes)
[1] OK   _ENGINEERING_KB/quality-and-testing/qa-evidence-format.md (4370 bytes)
[1] OK   _ENGINEERING_KB/quality-and-testing/qa-flow-and-strategy.md (4091 bytes)
[1] OK   _ENGINEERING_KB/quality-and-testing/qa-outcome-classification.md (3641 bytes)
[1] OK   _ENGINEERING_KB/quality-and-testing/reconciliation-and-source-grain-financial-checks.md (3080 bytes)
[1] OK   _ENGINEERING_KB/quality-and-testing/value-rule-and-boundary-assertions.md (3056 bytes)
[1] OK   _ENGINEERING_KB/transformation-rules/aggregation-and-window-patterns.md (3001 bytes)
[1] OK   _ENGINEERING_KB/transformation-rules/anti-patterns-and-clarification-triggers.md (4284 bytes)
[1] OK   _ENGINEERING_KB/transformation-rules/derivations-normalization-and-defaults.md (2962 bytes)
[1] OK   _ENGINEERING_KB/transformation-rules/financial-arithmetic.md (2735 bytes)
[1] OK   _ENGINEERING_KB/transformation-rules/idempotent-curated-writes.md (4739 bytes)
[1] OK   _ENGINEERING_KB/transformation-rules/joins-filters-and-lookups.md (3551 bytes)
[1] OK   _FIXTURES/README.md (3382 bytes)
[1] OK   app/backend/README.md (6373 bytes)
[1] OK   docs/README.md (3824 bytes)
[1] OK   docs/api/agentic-entry-apis.md (7681 bytes)
[1] OK   docs/architecture.md (8841 bytes)
[1] OK   docs/configuration.md (4025 bytes)
[1] OK   docs/design/agent-harness.md (18819 bytes)
[1] OK   docs/design/knowledge-base-retrieval.md (4384 bytes)
[1] OK   docs/design/model-gateway-budget-and-security.md (13085 bytes)
[1] OK   docs/design/reference-patterns.md (4024 bytes)
[1] OK   docs/design/run-ledger-and-watcher.md (9086 bytes)
[1] OK   docs/design/state-and-routing.md (15726 bytes)
[1] OK   docs/design/tools-context-and-qa-isolation.md (11338 bytes)
[1] OK   docs/getting-started.md (3206 bytes)
[1] OK   docs/history/phase-3-frontend-review.md (4605 bytes)
[1] OK   docs/history/phase-4-integration-report.md (11543 bytes)
[1] OK   docs/history/phase-5-approval-checklist.md (8214 bytes)
[1] OK   docs/history/phase-6-implementation-evidence.md (17094 bytes)
[1] OK   docs/history/phase-7-execution-evidence.md (4548 bytes)
[1] OK   docs/history/phase-7-final-review.md (3795 bytes)
[1] OK   docs/operations/live-readiness.md (6333 bytes)
[1] OK   docs/operations/troubleshooting.md (2918 bytes)
[1] OK   docs/platform/README.md (999 bytes)
[1] OK   docs/platform/domd-format.md (2842 bytes)
[1] OK   docs/platform/per-run-schemas.md (1945 bytes)
[1] OK   docs/platform/permission-readiness-checklist.md (1918 bytes)
[1] OK   docs/platform/service-principals.md (2169 bytes)
[1] OK   docs/platform/unity-catalog-permissions.md (2844 bytes)
[1] OK   docs/quality/e2e-test-matrix.md (5848 bytes)
[1] OK   docs/quality/fixture-validation-report.md (2965 bytes)
[1] OK   docs/quality/kb-verification-report.md (29431 bytes)
[1] OK   docs/quality/knowledge-base-coverage.md (29632 bytes)
[1] OK   docs/quality/security-and-recovery-probes.md (5228 bytes)
[1] OK   docs/report/poc-report.md (11463 bytes)
[1] OK   docs/roadmap.md (2211 bytes)
[1] OK   docs/specification/product-specification-v4.1.md (91699 bytes)
[1] OK   docs/tools/tool-inventory.md (8707 bytes)
[1] OK   docs/workflow.md (5379 bytes)
[1] OK   eval/README.md (1471 bytes)
[1] OK   eval/validation-output.md (2247 bytes)
[1] OK   evidence/r202612115npd/README.md (2653 bytes)
[1] OK   paper/README.md (3515 bytes)
[1] OK   presentation/README.md (1481 bytes)
[1] OK   prompts/README.md (3546 bytes)
[1] OK   prompts/development-repair.md (2863 bytes)
[1] OK   prompts/development.md (3324 bytes)
[1] OK   prompts/planning.md (1339 bytes)
[1] OK   prompts/qa-repair.md (2703 bytes)
[1] OK   prompts/qa.md (3523 bytes)
[1] OK   prompts/reporting.md (619 bytes)
markdown files: 114; KB topic files: 57; categories: 9 ['agent-policies', 'data-contracts', 'databricks-operations', 'domd', 'glossary', 'notebook-security', 'qa-independence', 'quality-and-testing', 'transformation-rules']
[1] OK   all nine required categories present
[1] OK   category agent-policies: 10 topic files
[1] OK   category data-contracts: 7 topic files
[1] OK   category databricks-operations: 6 topic files
[1] OK   category domd: 7 topic files
[1] OK   category glossary: 3 topic files
[1] OK   category notebook-security: 6 topic files
[1] OK   category qa-independence: 5 topic files
[1] OK   category quality-and-testing: 7 topic files
[1] OK   category transformation-rules: 6 topic files
== Check 2: relative links and anchors
relative links checked: 679; broken: 0
[2] OK   all relative links and anchors resolve
== Check 3: required sections and front matter in every topic file
[3] OK   agent-policies/approval-envelope.md
[3] OK   agent-policies/compute-cap-policy.md
[3] OK   agent-policies/failure-classes.md
[3] OK   agent-policies/human-signoff.md
[3] OK   agent-policies/independent-object-progress.md
[3] OK   agent-policies/model-budget-and-pre-call-check.md
[3] OK   agent-policies/object-states.md
[3] OK   agent-policies/repair-policy.md
[3] OK   agent-policies/run-states-and-roll-up.md
[3] OK   agent-policies/state-ownership-and-reconciliation.md
[3] OK   data-contracts/keys-grain-and-cardinality.md
[3] OK   data-contracts/null-and-blank-semantics.md
[3] OK   data-contracts/referential-integrity-and-join-explosion.md
[3] OK   data-contracts/soft-delete-freshness-and-deduplication.md
[3] OK   data-contracts/source-csv-and-raw-values.md
[3] OK   data-contracts/source-grain-vs-target-grain-rules.md
[3] OK   data-contracts/types-and-decimal-precision.md
[3] OK   databricks-operations/bronze-ingestion-contract.md
[3] OK   databricks-operations/cancellation-propagation.md
[3] OK   databricks-operations/compute-authorization-and-job-accounting.md
[3] OK   databricks-operations/notebook-import-and-job-lifecycle.md
[3] OK   databricks-operations/per-run-schema-layout-and-retention.md
[3] OK   databricks-operations/platform-target-and-fact-classes.md
[3] OK   domd/ambiguity-escalation-and-illustrative-schema.md
[3] OK   domd/domd-terminology-and-object-model.md
[3] OK   domd/intake-vs-interpretation-and-scope-reconciliation.md
[3] OK   domd/layout-variants-and-alias-discovery.md
[3] OK   domd/lineage-rule-ids-and-lookups.md
[3] OK   domd/mapping-field-semantics.md
[3] OK   domd/minimum-supported-structure.md
[3] OK   glossary/data-and-domd-terms.md
[3] OK   glossary/execution-identity-and-security-terms.md
[3] OK   glossary/governance-and-status-terms.md
[3] OK   notebook-security/containment-model.md
[3] OK   notebook-security/permission-readiness-and-verification-timeline.md
[3] OK   notebook-security/scan-rejection-handling.md
[3] OK   notebook-security/secrets-and-artifact-integrity.md
[3] OK   notebook-security/service-principals-and-grants.md
[3] OK   notebook-security/static-pre-import-gate.md
[3] OK   qa-independence/known-independence-limits.md
[3] OK   qa-independence/qa-design-input-boundary.md
[3] OK   qa-independence/qa-input-manifest.md
[3] OK   qa-independence/repair-isolation.md
[3] OK   qa-independence/sealing-and-assertion-immutability.md
[3] OK   quality-and-testing/grain-completeness-and-cardinality-checks.md
[3] OK   quality-and-testing/injected-input-testing-and-eval-boundary.md
[3] OK   quality-and-testing/qa-evidence-format.md
[3] OK   quality-and-testing/qa-flow-and-strategy.md
[3] OK   quality-and-testing/qa-outcome-classification.md
[3] OK   quality-and-testing/reconciliation-and-source-grain-financial-checks.md
[3] OK   quality-and-testing/value-rule-and-boundary-assertions.md
[3] OK   transformation-rules/aggregation-and-window-patterns.md
[3] OK   transformation-rules/anti-patterns-and-clarification-triggers.md
[3] OK   transformation-rules/derivations-normalization-and-defaults.md
[3] OK   transformation-rules/financial-arithmetic.md
[3] OK   transformation-rules/idempotent-curated-writes.md
[3] OK   transformation-rules/joins-filters-and-lookups.md
== Check 4: manifest versus actual tree
[4] OK   manifest lists 57, tree has 57; only-in-manifest=[] only-in-tree=[]
== Check 5: proprietary names, reference identifiers and secrets
[5] OK   denylist scan over 114 markdown files
== Check 6: hidden expected answers / eval leakage
[6] OK   knowledge base holds Markdown only (no data or answer files)
[6] OK   knowledge base never points at evaluation answer files
[6] OK   no flagship expected counts, outcomes or answer keys in documentation
== Check 7: topic coverage
[7] OK   glossary defines 'DOMD'
[7] OK   glossary defines 'Minimum supported DOMD structure'
[7] OK   glossary defines 'Object inventory'
[7] OK   glossary defines 'Source file / source table'
[7] OK   glossary defines 'Curated object'
[7] OK   glossary defines 'Bronze'
[7] OK   glossary defines 'Run schema'
[7] OK   glossary defines 'Evidence volume'
[7] OK   glossary defines 'Target grain'
[7] OK   glossary defines 'Source-grain validation'
[7] OK   glossary defines 'Idempotency'
[7] OK   glossary defines 'Curated technical columns'
[7] OK   glossary defines 'Development notebook'
[7] OK   glossary defines 'Independently designed QA notebook'
[7] OK   glossary defines 'QA input manifest'
[7] OK   glossary defines 'QA assertion failure'
[7] OK   glossary defines 'QA code error'
[7] OK   glossary defines 'Static scan'
[7] OK   glossary defines 'Scan rejection'
[7] OK   glossary defines 'Sandbox'
[7] OK   glossary defines 'Orchestrator service principal'
[7] OK   glossary defines 'Development service principal'
[7] OK   glossary defines 'QA service principal'
[7] OK   glossary defines 'Tool observation'
[7] OK   glossary defines 'Job run'
[7] OK   glossary defines 'Immutable revision'
[7] OK   glossary defines 'Approval envelope'
[7] OK   glossary defines 'Scope reconciliation'
[7] OK   glossary defines 'Artifact hash'
[7] OK   glossary defines 'SQLite factual ledger'
[7] OK   glossary defines 'LangGraph checkpoint'
[7] OK   glossary defines 'Run-status roll-up'
[7] OK   glossary defines 'Cancellation pending'
[7] OK   glossary defines 'Technical PASS'
[7] OK   glossary defines 'Human signoff'
[7] OK   glossary defines 'Mapping'
[7] OK   glossary defines 'Import'
[7] OK   glossary defines 'Evidence'
[7] OK   glossary defines 'Repair'
[7] OK   glossary defines 'Partial success'
[7] OK   crosswalk rows: 103
[7] OK   open question OQ-01 in register
[7] OK   open question OQ-02 in register
[7] OK   open question OQ-03 in register
[7] OK   open question OQ-04 in register
[7] OK   open question OQ-05 in register
[7] OK   open question OQ-06 in register
[7] OK   open question OQ-07 in register
[7] OK   open question OQ-08 in register
[7] OK   open question OQ-09 in register
[7] OK   open question OQ-10 in register
[7] OK   open question OQ-11 in register
[7] OK   open question OQ-12 in register
[7] OK   open question OQ-13 in register
[7] OK   open question OQ-14 in register
[7] OK   open question OQ-15 in register
[7] OK   open question OQ-16 in register
[7] OK   open question OQ-17 in register
[7] OK   open question OQ-18 in register
[7] OK   IDEA §17 item R17-1 in register
[7] OK   IDEA §17 item R17-2 in register
[7] OK   IDEA §17 item R17-3 in register
[7] OK   IDEA §17 item R17-4 in register
[7] OK   IDEA §17 item R17-5 in register
[7] OK   IDEA §17 item R17-6 in register
[7] OK   IDEA §17 item R17-7 in register
[7] OK   IDEA §17 item R17-8 in register
[7] OK   IDEA §17 item R17-9 in register
== Check 8: UNVERIFIED markers
UNVERIFIED markers: 49
== SUMMARY
check 1: PASS
check 2: PASS
check 3: PASS
check 4: PASS
check 5: PASS
check 6: PASS
check 7: PASS
```

## Limitations

- The proprietary audit is a denylist. The reference material's real names were never given to this work, so the scan cannot look for them specifically; it looks for generic identifier shapes and common vendor/system names. A reviewer who knows the originals should skim the KB once.
- Check 6 matches patterns; it cannot prove that no prose implies an answer. All examples deliberately use fictional objects such as `O99`.
- Link checking uses a GitHub-style anchor slug; other renderers may slug headings differently.
- The fenced code blocks of this report are excluded from checks 5 and 6, because they quote the scanner's own patterns.
- The product specification (`docs/specification/product-specification-v4.1.md`) is the verbatim source document. It is excluded from checks 5 and 6 and was reviewed by hand: it names two platforms only to rule them out (no proprietary wiki material; no single-cloud assumption) and contains no credentials or expected results.
- The byte size shown for this report in check 1 is from before the results were pasted in.
- Databricks permission names, exit-value size limit, volume path syntax and Spark cast behavior were not checked against current documentation; they are marked `UNVERIFIED`.

## Script: verify_kb.py

```python
"""Documentation-only verification for the Phase 0.1 KB. Python standard library only.
Usage: python3 -I verify_kb.py <repo_root>"""
import sys, re, pathlib, collections
root = pathlib.Path(sys.argv[1]).resolve()
kb = root / "_ENGINEERING_KB"
fails = collections.Counter()
def report(check, ok, msg):
    if not ok: fails[check] += 1
    print(f"[{check}] {'OK  ' if ok else 'FAIL'} {msg}")

SKIP = {".git", "node_modules", ".venv", "dist", ".pytest_cache"}
md_files = sorted(p for p in root.rglob("*.md") if not (SKIP & set(p.parts)))
# Project-level pages written for readers outside the system (README, community files, paper, presentation, evidence)
# may cite external sources and name cloud vendors. They are still scanned for credentials and workspace hosts.
PUBLIC_DIRS = {"paper", "presentation", "evidence", ".github"}
def is_public(p):
    rel = p.relative_to(root)
    return len(rel.parts) == 1 or rel.parts[0] in PUBLIC_DIRS
PUBLIC_OK = {"url", "email", "vendor/system names", "sap (case-sensitive)"}
topics = sorted(kb.glob("*/*.md"))
cats = sorted({p.parent.name for p in topics})

# Check 1: enumerate files, non-empty
print("== Check 1: enumerate and non-empty")
for p in md_files:
    report(1, p.stat().st_size > 0, f"{p.relative_to(root)} ({p.stat().st_size} bytes)")
print(f"markdown files: {len(md_files)}; KB topic files: {len(topics)}; categories: {len(cats)} {cats}")
expected_cats = ["agent-policies","data-contracts","databricks-operations","domd","glossary","notebook-security","qa-independence","quality-and-testing","transformation-rules"]
report(1, cats == expected_cats, "all nine required categories present")
for c in expected_cats:
    n = len(list((kb / c).glob("*.md")))
    report(1, n >= 3, f"category {c}: {n} topic files")

# Check 2: relative links and anchors
print("== Check 2: relative links and anchors")
def slug(h):
    h = re.sub(r"[`*_]", lambda m: "_" if m.group(0)=="_" else "", h.strip().lower())
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")
BT, TL = "`" * 3, "~" * 3  # built at runtime so this file holds no literal fence markers
FENCES = (re.escape(TL) + r".*?" + re.escape(TL), re.escape(BT) + r".*?" + re.escape(BT))
def strip_fences(t, keep_lines=False):
    for rx in FENCES:
        t = re.sub(rx, (lambda m: "\n" * m.group(0).count("\n")) if keep_lines else "", t, flags=re.S)
    return t
def anchors(p):
    out=set(); infence=False
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith((BT, TL)): infence = not infence
        if not infence and re.match(r"#{1,6} ", line):
            out.add(slug(line.lstrip("#").strip()))
    return out
link_re = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
total = 0
for p in md_files:
    text = p.read_text(encoding="utf-8")
    text = strip_fences(text)
    for target in link_re.findall(text):
        if re.match(r"[a-z]+:", target):
            if is_public(p): continue
            report(2, False, f"{p.relative_to(root)}: external link {target}"); continue
        total += 1
        path, _, frag = target.partition("#")
        dest = (p.parent / path).resolve() if path else p
        if not dest.exists():
            report(2, False, f"{p.relative_to(root)} -> {target}: missing target"); continue
        if frag and dest.is_file() and frag not in anchors(dest):
            report(2, False, f"{p.relative_to(root)} -> {target}: missing anchor")
print(f"relative links checked: {total}; broken: {fails[2]}")
report(2, fails[2] == 0, "all relative links and anchors resolve")

# Check 3: required sections and front matter
print("== Check 3: required sections and front matter in every topic file")
required = ["Purpose and applicability","Definitions and authority","Decision rules","Edge cases, failure conditions and escalation","Provenance","Related pages"]
fm_keys = ["id","title","category","audience","authority","spec_sections","tags","qa_retrievable"]
authorities = {"spec policy","engineering guidance","illustrative example"}
for p in topics:
    t = p.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", t, re.S)
    fm = dict((l.split(":",1)[0].strip(), l.split(":",1)[1].strip()) for l in m.group(1).splitlines()) if m else {}
    heads = [l[3:].strip() for l in t.splitlines() if l.startswith("## ")]
    missing = [r for r in required if r not in heads]
    has_example = any("example" in h.lower() for h in heads)
    nonhappy = "non-happy" in t.lower()
    ok = m and all(k in fm for k in fm_keys) and fm.get("authority") in authorities and fm.get("category")==p.parent.name and not missing and has_example and nonhappy
    report(3, bool(ok), f"{p.relative_to(kb)}" + (f" missing={missing}" if missing else "") + ("" if has_example else " no-example-section") + ("" if nonhappy else " no-non-happy-path"))

# Check 4: manifest vs tree
print("== Check 4: manifest versus actual tree")
man = (kb / "manifest.md").read_text(encoding="utf-8")
listed = set(re.findall(r"^\| \[([^\]]+\.md)\]", man, re.M))
actual = {p.relative_to(kb).as_posix() for p in topics}
report(4, listed == actual, f"manifest lists {len(listed)}, tree has {len(actual)}; only-in-manifest={sorted(listed-actual)} only-in-tree={sorted(actual-listed)}")

# Check 5: proprietary / secrets audit
print("== Check 5: proprietary names, reference identifiers and secrets")
deny = {
 "url": r"https?://", "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
 "workspace host": r"(cloud\.databricks\.com|azuredatabricks\.net|gcp\.databricks\.com|\.slack\.com)",
 "databricks token": r"\bdapi[0-9a-f]{8,}", "anthropic key": r"sk-ant-", "aws key": r"AKIA[0-9A-Z]{12,}",
 "github token": r"gh[pousr]_[A-Za-z0-9]{20,}", "private key": r"BEGIN [A-Z ]*PRIVATE KEY",
 "assignment secret": r"(?i)(password|passwd|secret|token|api_key)\s*[:=]\s*['\"][^'\"<]{6,}",
 "vendor/system names": r"(?i)\b(salesforce|sfdc|confluence|jira|snowflake|azure|aws|gcp|cerner|epic systems|workday|servicenow|sharepoint|hubspot)\b",
 "sap (case-sensitive)": r"\bSAP\b",
 "scala code": r"(?m)^\s*(val|def|object)\s+\w+.*[:=]",
}
SPEC = "product-specification-v4.1.md"  # verbatim source specification: reviewed by hand, excluded from checks 5 and 6
def scan_text(p):
    if p.name == SPEC:
        return ""
    t = p.read_text(encoding="utf-8")
    if p.name == "kb-verification-report.md":  # its fenced blocks quote this script and its output
        t = strip_fences(t, keep_lines=True)
    return t
for p in md_files:
    t = scan_text(p)
    for name, rx in deny.items():
        if name in PUBLIC_OK and is_public(p): continue
        for m in re.finditer(rx, t):
            line = t[:m.start()].count("\n") + 1
            report(5, False, f"{p.relative_to(root)}:{line} {name}: {m.group(0)!r}")
report(5, fails[5] == 0, f"denylist scan over {len(md_files)} markdown files")

# Check 6: hidden expected answers
print("== Check 6: hidden expected answers / eval leakage")
report(6, all(q.suffix == ".md" for q in kb.rglob("*") if q.is_file()), "knowledge base holds Markdown only (no data or answer files)")
report(6, not any("eval/expected_outcomes/" in q.read_text(encoding="utf-8") for q in kb.rglob("*.md")), "knowledge base never points at evaluation answer files")
ans = [r"(?i)\bO0[12]\b[^\n]{0,80}\b\d[\d,]*\s+(rows|records|claims|encounters|keys)",
       r"(?i)expected[_ ](row[_ ]count|outcome)s?\s*[:=]\s*\d",
       r"(?i)answer[_ ]key\s*[:=]"]
for p in [q for q in md_files if "eval" not in q.relative_to(root).parts]:
    t = scan_text(p)
    for rx in ans:
        for m in re.finditer(rx, t):
            line = t[:m.start()].count("\n") + 1
            report(6, False, f"{p.relative_to(root)}:{line} possible answer: {m.group(0)!r}")
report(6, fails[6] == 0, "no flagship expected counts, outcomes or answer keys in documentation")

# Check 7: coverage
print("== Check 7: topic coverage")
gloss = " ".join(p.read_text(encoding="utf-8").lower() for p in (kb/"glossary").glob("*.md"))
terms = ["DOMD","Minimum supported DOMD structure","Object inventory","Source file / source table","Curated object","Bronze","Run schema","Evidence volume","Target grain","Source-grain validation","Idempotency","Curated technical columns","Development notebook","Independently designed QA notebook","QA input manifest","QA assertion failure","QA code error","Static scan","Scan rejection","Sandbox","Orchestrator service principal","Development service principal","QA service principal","Tool observation","Job run","Immutable revision","Approval envelope","Scope reconciliation","Artifact hash","SQLite factual ledger","LangGraph checkpoint","Run-status roll-up","Cancellation pending","Technical PASS","Human signoff","Mapping","Import","Evidence","Repair","Partial success"]
for term in terms:
    report(7, f"**{term.lower()}" in gloss, f"glossary defines '{term}'")
cov = (root/"docs/quality/knowledge-base-coverage.md").read_text(encoding="utf-8")
ids = re.findall(r"^\| ([A-Z]\d?-\d+|S2-\d|P-\d|Q-\d|R-\d) \|", cov, re.M)
report(7, len(ids) >= 60, f"crosswalk rows: {len(ids)}")
for oq in [f"OQ-{i:02d}" for i in range(1,19)]:
    report(7, f"| {oq} |" in cov, f"open question {oq} in register")
for d in [f"R17-{i}" for i in range(1,10)]:
    report(7, f"| {d} |" in cov, f"IDEA §17 item {d} in register")

# Check 8: UNVERIFIED markers
print("== Check 8: UNVERIFIED markers")
n = sum(p.read_text(encoding="utf-8").count("UNVERIFIED") for p in md_files)
print(f"UNVERIFIED markers: {n}")

print("== SUMMARY")
for c in range(1,8): print(f"check {c}: {'PASS' if fails[c]==0 else f'FAIL ({fails[c]})'}")
sys.exit(1 if sum(fails.values()) else 0)
```

## Script: build_manifest.py

```python
"""Build _ENGINEERING_KB/manifest.md from topic-file front matter (stdlib only)."""
import sys, pathlib, re
root = pathlib.Path(sys.argv[1]) / "_ENGINEERING_KB"
def fm(p):
    t = p.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", t, re.S)
    d = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        d[k.strip()] = v.strip()
    return d
rows = []
for p in sorted(root.glob("*/*.md")):
    d = fm(p)
    rows.append((p.relative_to(root).as_posix(), d))
out = ["# Engineering KB manifest", "",
 "Generated from each topic file's front matter. Every topic file in the KB is listed once. "
 "`QA` = may be retrieved by the QA generation and QA repair roles (see [retrieval procedure](../docs/design/knowledge-base-retrieval.md)). "
 "Authority classes: `spec policy`, `engineering guidance`, `illustrative example` (the class of the page's main content; each page also labels policy, guidance and examples inline).", "",
 f"Topic files: **{len(rows)}** across **{len({r[0].split('/')[0] for r in rows})}** categories.", "",
 "| File | Category | Topic | Intended role audience | Authority class | Spec sections | QA | Scope tags |",
 "| --- | --- | --- | --- | --- | --- | --- | --- |"]
for path, d in rows:
    sec = d["spec_sections"].strip("[]").replace('"', "")
    aud = d["audience"].strip("[]")
    tags = d["tags"].strip("[]")
    qa = "yes" if d["qa_retrievable"] == "true" else "no"
    title = d["title"].strip('"')
    out.append(f"| [{path}]({path}) | {d['category']} | {title} | {aud} | {d['authority']} | {sec} | {qa} | {tags} |")
out += ["", "Non-topic files: [README.md](README.md) (navigation and authority hierarchy) and this manifest."]
(root / "manifest.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print(len(rows), "topic files written to manifest")
```
