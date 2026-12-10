# Proposed KB retrieval procedure (Phase 0.1 proposal)

Status: **proposal for design review** (IDEA v4.1 §5 retrieval approach; §13 knowledge/contract retrieval row). Nothing here is implemented in Phase 0.1.

## Procedure

1. **Structured DOMD contract first.** After approval, retrieve the approved per-object contract by key (`run_id`, `object_id`, contract revision hash): fields, lineage, rules with rule IDs, joins, grain, clarifications. This is the highest-authority runtime context below the raw DOMD itself.
2. **Topic-filtered Markdown KB second.** Retrieve KB pages by **category + tag + role**, using the front matter of each topic file (see [manifest](../_ENGINEERING_KB/manifest.md)). Simple Markdown/keyword search over the filtered set is enough for a KB of this size (57 topic files).
3. **Cite.** When a decision relies on a KB page, cite the page `id` and section in the decision log (IDEA §5).
4. **RAG/vector DB is optional.** Add local embeddings (for example Chroma) only if a later phase shows large or unstructured supplemental documents that keyword retrieval cannot serve, and record that evidence in the register first (IDEA §5, §13).
5. **Always exclude `eval/`.** No runtime tool, index or prompt may read `eval/` (answer keys, mutation scripts, evaluator). Indexers should take an allowlist of folders (`_ENGINEERING_KB/` and the run's contract store), not a denylist, so a new folder is excluded by default.
6. **Bound the context.** Retrieve whole small pages rather than fragments, so decision rules and their escalation sections stay together; drop pages outside the role's scope before ranking.

## Per-role retrieval scope

| Role | May retrieve | Must not retrieve |
| --- | --- | --- |
| Deterministic intake service | Not a model role; implements rules from `domd/minimum-supported-structure` and `domd/layout-variants-and-alias-discovery` | — |
| Planning | All KB categories; the DOMD and intake report | `eval/` |
| Development | `domd/`, `data-contracts/`, `transformation-rules/`, `notebook-security/`, `databricks-operations/` (Bronze, per-run layout, platform), `agent-policies/failure-classes`, `glossary/`; its object's approved contract | `eval/`; QA artifacts, QA evidence values, QA manifests' rendered requests |
| **QA generation** | **Only pages with `qa_retrievable: true`** in the manifest (currently 44 of 57): `domd/` (except intake-vs-interpretation), `data-contracts/`, `transformation-rules/` (except idempotent-curated-writes), `quality-and-testing/`, `qa-independence/`, `notebook-security/` (except the permission timeline), `databricks-operations/` (platform, per-run layout, Bronze), `agent-policies/` (failure classes, repair policy, object states), `glossary/`; plus the QA input envelope | `eval/`; any Development notebook, prompt, reasoning, decision summary or expectation; previous AI PASS claims |
| Development repair | Development scope above + `agent-policies/repair-policy`, `qa-independence/repair-isolation` | QA code, QA expectations, QA evidence values, `eval/` |
| QA repair | QA scope above; the stored QA input envelope | Development code, prompts, reasoning; `eval/` |
| Reporting | All KB categories; ledger facts | `eval/` |
| Human reviewer | Everything, including `eval/` in offline evaluation | — |

Why QA can read generic `transformation-rules/` pages: they are general engineering semantics (decimal arithmetic, join pitfalls), written before any Development artifact exists, and contain no Development output. `idempotent-curated-writes` is excluded because it describes Development's write mechanics, which QA does not need. This is a judgment call for design review.

## Synthetic example

The QA role for fictional object `O99` asks for "source-grain financial checks". The retriever filters to `qa_retrievable: true`, matches tags `source-grain` and `financial`, and returns `data-contracts/source-grain-vs-target-grain-rules`, `transformation-rules/financial-arithmetic` and `quality-and-testing/reconciliation-and-source-grain-financial-checks`. The manifest for the call lists these three page IDs and hashes.

*Non-happy path:* a misconfigured index includes `eval/expected_outcomes/`. Because the indexer uses a folder allowlist, `eval/` is never indexed; if it were, the QA input manifest check would find an artifact type outside the allowed list and refuse the call.
